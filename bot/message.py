"""Build the Telegram texts for an incident. Pure functions, no network."""
import html
import re
from dataclasses import asdict

from core.approval import action_hash, describe_action
from core.recommend import Recommendation
from core.remediate import one_line
from tools.write import COMMANDS

MAX_MESSAGE = 4096  # Telegram's limit for one message
OWN_TEXT = 300  # longest line written by our own code
ICONS = {"SEV1": "🔴", "SEV2": "🟠", "SEV3": "🟡", "SEV4": "🔵"}

# Telegram turns such words into links or commands, even without any HTML.
LINK_LIKE = re.compile(r"://|\w\.[^\W\d]{2,}|[@/][^\W\d]")
TAGS = re.compile(r"</?(?:b|code)>")


# --- Making text safe -----------------------------------------------------


def code(text: str) -> str:
    """Fixed-width text. Telegram makes no links inside it."""
    return f"<code>{html.escape(one_line(text), quote=False)}</code>"


def safe(text: str, limit: int = OWN_TEXT) -> str:
    """One line, shortened, HTML escaped, and with no clickable words."""
    text = one_line(text)
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return " ".join(
        code(word) if LINK_LIKE.search(word) else html.escape(word, quote=False)
        for word in text.split()
    )


def to_plain(text: str) -> str:
    """What the reader sees: our tags removed and escapes undone."""
    return html.unescape(TAGS.sub("", text))


def size(text: str) -> int:
    """Length in UTF-16 units, where most emoji count as two."""
    return len(text.encode("utf-16-le")) // 2


def bullets(items: tuple, limit: int = OWN_TEXT) -> list:
    return [f"• {safe(item, limit)}" for item in items]


# --- The incident message -------------------------------------------------


def change_lines(proposal: Recommendation) -> list:
    action = proposal.action
    lines = [
        "",
        "<b>Proposed change</b>",
        safe(describe_action(action)),
        f"• Now: {safe(proposal.current)}",
        f"• Recommended: <b>{safe(proposal.recommended)}</b>",
    ]
    if action.field and action.value != proposal.recommended:
        lines.append(f"• Your value: <b>{safe(action.value)}</b>")
    if proposal.minimum_safe:
        lines.append(
            f"• Allowed: {safe(proposal.minimum_safe)} (minimum safe) to "
            f"{safe(proposal.maximum_safe)} (maximum)"
        )
    lines.append(f"• How: {safe(proposal.formula)}")
    if proposal.changes:
        lines.append(f"• Settings that change: {len(proposal.changes)}, see Details")
    return [
        *lines,
        "",
        "<b>If approved</b>",
        *bullets(proposal.if_approved),
        "",
        "<b>If rejected or ignored</b>",
        *bullets(proposal.if_ignored),
        "• There is no automatic re-check yet, so please check it yourself.",
        "",
        f"<b>Blast radius:</b> {safe(proposal.blast_radius)}",
        f"<b>To go back:</b> {code(proposal.rollback_plan)}",
    ]


def build_message(
    proposal: Recommendation, duration: str, footer: str, fault_found: bool = True
) -> str:
    """The standard incident message. Without an action it is findings only."""
    service = safe(proposal.service, 63)
    if fault_found:
        icon = ICONS.get(proposal.severity, "⚪")
        severity = proposal.severity if proposal.severity in ICONS else "SEV unknown"
        lines = [
            f"{icon} <b>{severity} | {service}</b>",
            safe(proposal.symptom, 160),
            f"<b>How long:</b> {safe(duration)}",
            f"<b>Impact:</b> {safe(proposal.impact)}",
            "",
            f"<b>Root cause</b> (confidence: {safe(proposal.confidence)})",
            safe(proposal.root_cause, 300),
        ]
    else:
        lines = ["✅ <b>No fault found</b>", safe(proposal.symptom, 160)]
    lines += ["", "<b>Evidence</b>", *bullets(proposal.evidence, 140)]
    if proposal.action:
        lines += change_lines(proposal)
    else:
        title = "No fix offered: a person must look at this"
        lines += [
            "",
            f"<b>{title if fault_found else 'Nothing to do'}</b>",
            safe(proposal.no_fix_reason, 400),
            "Nothing was changed.",
        ]
    return "\n".join([*lines, "", safe(footer)])


def buttons(proposal: Recommendation) -> tuple:
    """Rows of (label, action code). No action means no buttons at all."""
    if not proposal.action:
        return ()
    first = [("✅ Apply recommended", "apply")]
    if proposal.action.field:  # a rollback has no custom value
        first.append(("✏️ Custom value", "custom"))
    return (tuple(first), (("🔍 Details", "details"), ("❌ Reject", "reject")))


# --- The Details message --------------------------------------------------


def hide_private(change: str) -> str:
    """Environment values can be private, so they never leave for Telegram."""
    path = change.split(":")[0]
    return f"{path}: changed (value hidden)" if "env" in path.split(".") else change


def fit(lines: list) -> str:
    """Keep whole lines up to the limit, so no HTML tag is ever cut in half."""
    kept, used = [], 0
    for line in lines:
        used += size(line) + 1
        if used > MAX_MESSAGE - 60:
            kept.append("Shortened. The rest is in the audit log.")
            break
        kept.append(line)
    return "\n".join(kept)


def build_details(proposal: Recommendation) -> str:
    """The exact action first, because the end is what gets shortened."""
    action = proposal.action
    command = " ".join(COMMANDS[action.type](action))
    lines = [
        f"🔍 <b>Details | {safe(proposal.service, 63)}</b>",
        "",
        "<b>Exact action</b>",
        *(
            f"• {key}: {code(str(value))}"
            for key, value in asdict(action).items()
            if value
        ),
        f"• fingerprint: {code(action_hash(action))}",
        "",
        "<b>Command</b>",
        code(f"kubectl -n {action.namespace} {command}"),
        "",
        "<b>How the value was chosen</b>",
        safe(proposal.formula),
        "",
        "<b>Root cause</b>",
        safe(proposal.root_cause, 500),
        "",
        "<b>Evidence</b>",
        *bullets(proposal.evidence, 400),
    ]
    if proposal.changes:
        changes = tuple(hide_private(item) for item in proposal.changes)
        lines += ["", "<b>What the rollback changes</b>", *bullets(changes)]
    return fit(lines)
