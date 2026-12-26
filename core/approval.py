"""Human approval, tied to one exact action, time-limited and single-use."""
import getpass
import hashlib
import json
import os
import secrets
import select
import sys
import termios
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from core.audit import AuditLog
from core.identity import TelegramUser, is_allowed
from core.policy import Action


class ApprovalError(Exception):
    """The approval is missing or not valid for this action."""


@dataclass(frozen=True)
class Approval:
    approval_id: str
    action_hash: str
    approved_by: str
    approved_at: datetime
    expires_at: datetime


# Approvals given by a human and not used yet. Kept in memory only, so a
# restart cancels them, which is the safe direction.
_issued = {}


def utc_now() -> datetime:
    return datetime.now(UTC)


def action_hash(action: Action) -> str:
    """Fingerprint of the action: any change to any field gives another hash."""
    text = json.dumps(asdict(action), sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def describe_action(action: Action) -> str:
    target = f"{action.namespace}/{action.name}"
    if action.type == "set_resources":
        field = action.field.replace("_", " ")
        return f"set {field} of {target} ({action.container}) to {action.value}"
    if action.type == "rollout_undo":
        return f"roll back {target} to revision {action.value}"
    return f"{action.type} {target} {action.value}".strip()


def read_answer(prompt: str, seconds: float) -> str | None:
    """Ask a person in the terminal. Returns None if the time runs out."""
    if not sys.stdin.isatty():
        raise ApprovalError("approval needs a person at an interactive terminal")
    # Drop anything typed or pasted before the question was shown.
    termios.tcflush(sys.stdin, termios.TCIFLUSH)
    print(prompt, end="", flush=True)
    ready, _, _ = select.select([sys.stdin], [], [], max(0, seconds))
    if not ready:
        print()
        return None
    return sys.stdin.readline().strip()


def _issue(
    action: Action, deadline: datetime, audit: AuditLog, person: str, channel: str
) -> Approval:
    """The only code that creates an approval. Both doors below end here."""
    approval = Approval(
        approval_id=secrets.token_hex(8),
        action_hash=action_hash(action),
        approved_by=person,
        approved_at=utc_now(),
        expires_at=deadline,
    )
    audit.record(
        "approval",
        "human",
        result="approved",
        by=person,
        channel=channel,
        approval_id=approval.approval_id,
        expires_at=deadline.isoformat(timespec="seconds"),
        action=asdict(action),
        action_hash=action_hash(action),
    )
    _issued[approval.approval_id] = approval
    return approval


def approve_in_terminal(
    action: Action, deadline: datetime, audit: AuditLog
) -> Approval | None:
    """Door 1: a person types yes for this exact action."""
    seconds = (deadline - utc_now()).total_seconds()
    question = f"Approve: {describe_action(action)}? Type yes to confirm: "
    answer = read_answer(question, seconds)
    details = {"action": asdict(action), "action_hash": action_hash(action)}

    if answer is None or utc_now() >= deadline:
        audit.record("approval", "code", result="expired", **details)
        return None
    person = os.environ.get("GITHUB_USER") or getpass.getuser()
    if answer.lower() != "yes":
        audit.record("approval", "human", result="rejected", by=person, **details)
        return None

    return _issue(action, deadline, audit, person, "terminal")


def approve_in_telegram(
    action: Action, deadline: datetime, audit: AuditLog, user: TelegramUser | None
) -> Approval | None:
    """Door 2: the one allowed person taps a button for this exact action."""
    details = {"action": asdict(action), "action_hash": action_hash(action)}
    if not is_allowed(user):
        reason = "only the authorised Telegram user can approve"
        audit.record("blocked", "code", reason=reason, **details)
        raise ApprovalError(reason)
    if utc_now() >= deadline:
        audit.record("approval", "code", result="expired", **details)
        return None
    return _issue(action, deadline, audit, f"telegram:{user.user_id}", "telegram")


def use_approval(approval: Approval | None, action: Action) -> None:
    """Use up an approval, or raise ApprovalError. Any attempt uses it up."""
    if not isinstance(approval, Approval):
        raise ApprovalError("no approval was given")
    issued = _issued.pop(approval.approval_id, None)
    if issued is None:
        raise ApprovalError("the approval was already used or never issued")
    if issued != approval:
        raise ApprovalError("the approval was altered")
    if utc_now() >= issued.expires_at:
        raise ApprovalError("the approval has expired")
    if issued.action_hash != action_hash(action):
        raise ApprovalError("the approval is for a different action")
