"""The full flow in the terminal: diagnose, propose, approve, fix, verify."""
import argparse
import logging
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from core.agent import trace
from core.approval import (
    Approval,
    ApprovalError,
    action_hash,
    approve_in_terminal,
    describe_action,
    read_answer,
    utc_now,
)
from core.audit import AuditLog, new_incident_id
from core.config import load_config
from core.diagnosis import parse_diagnosis
from core.policy import PolicyError, load_policy
from core.recommend import CustomValueError, Recommendation, recommend
from core.triage import investigate
from core.verifier import verify
from tools.registry import TRIAGE_TOOLS
from tools.write import COMMANDS, execute

MENU = "[a]pply  [d]etails  [r]eject"
MENU_CUSTOM = "[a]pply  [c]ustom value  [d]etails  [r]eject"


def one_line(text: str) -> str:
    """Remove line breaks and control codes, so LLM text cannot fake our output."""
    return "".join(char for char in " ".join(text.split()) if char.isprintable())


def show_list(title: str, items: tuple) -> None:
    trace(title, "bold")
    for item in items:
        trace(f"  - {one_line(item)}", "default")


def show_proposal(proposal: Recommendation) -> None:
    trace(f"\nINCIDENT  {proposal.severity}  {one_line(proposal.service)}", "bold red")
    trace(f"Symptom:     {one_line(proposal.symptom)}", "default")
    trace(f"Impact:      {proposal.impact}", "default")
    trace(f"Root cause:  {one_line(proposal.root_cause)}", "default")
    trace(f"Confidence:  {proposal.confidence}", "default")
    show_list("Evidence", proposal.evidence)
    if not proposal.action:
        trace("\nNO FIX OFFERED", "bold yellow")
        trace(f"  {one_line(proposal.no_fix_reason)}", "default")
        return

    trace("\nPROPOSED CHANGE", "bold green")
    trace(f"  {describe_action(proposal.action)}", "bold")
    trace(f"  Current:      {proposal.current}", "default")
    trace(f"  Recommended:  {proposal.recommended}", "default")
    if proposal.minimum_safe:
        trace(
            f"  Allowed:      {proposal.minimum_safe} (minimum safe) to "
            f"{proposal.maximum_safe} (maximum)",
            "default",
        )
    trace(f"  How:          {proposal.formula}", "default")
    if proposal.changes:
        show_list("What the rollback changes", proposal.changes)
    show_list("If approved", proposal.if_approved)
    show_list("If rejected or ignored", proposal.if_ignored)
    trace(f"Blast radius:  {proposal.blast_radius}", "default")
    trace(f"To go back:    {proposal.rollback_plan}", "default")


def show_details(proposal: Recommendation) -> None:
    action = proposal.action
    trace("\nDETAILS", "bold")
    for key, value in asdict(action).items():
        trace(f"  {key}: {value}", "default")
    trace(f"  fingerprint: {action_hash(action)}", "default")
    command = " ".join(COMMANDS[action.type](action))
    trace(f"  command: kubectl -n {action.namespace} {command}", "default")


def log_proposal(proposal: Recommendation, audit: AuditLog) -> None:
    audit.record(
        "proposal",
        "code",
        service=proposal.service,
        severity=proposal.severity,
        impact=proposal.impact,
        action=asdict(proposal.action) if proposal.action else None,
        no_fix_reason=proposal.no_fix_reason,
        current=proposal.current,
        recommended=proposal.recommended,
        minimum_safe=proposal.minimum_safe,
        maximum_safe=proposal.maximum_safe,
        formula=proposal.formula,
        # Names only: the values of changed settings could be private.
        changed_settings=[item.split(":")[0] for item in proposal.changes],
    )


def decide(
    proposal: Recommendation, diagnosis: dict, policy: dict, audit: AuditLog
) -> tuple:
    """Ask the human. Returns (proposal, approval, outcome)."""
    ttl = policy["approval"]["ttl_seconds"]
    deadline = utc_now() + timedelta(seconds=ttl)
    while True:
        left = (deadline - utc_now()).total_seconds()
        minutes = max(left, 0) / 60
        has_custom = bool(proposal.action.field)  # a rollback has no custom value
        menu = MENU_CUSTOM if has_custom else MENU
        choice = read_answer(f"\n{menu}  (expires in {minutes:.0f} min): ", left)
        if choice is None:
            audit.record("approval", "code", result="expired")
            return proposal, None, "expired"
        choice = choice.lower()
        if choice in ("d", "details"):
            show_details(proposal)
        elif choice in ("r", "reject"):
            audit.record("approval", "human", result="rejected")
            return proposal, None, "rejected"
        elif choice in ("c", "custom") and has_custom:
            typed = read_answer(
                f"New value ({proposal.minimum_safe} to {proposal.maximum_safe}): ",
                (deadline - utc_now()).total_seconds(),
            )
            if typed is None:
                continue
            try:
                changed = recommend(diagnosis, policy, custom=typed or "empty")
            except CustomValueError as exc:
                audit.record("blocked", "code", reason=str(exc), typed=typed)
                trace(f"  REFUSED  {exc}", "bold red")
                continue
            log_proposal(changed, audit)
            show_proposal(changed)
            if not changed.action:
                return changed, None, "escalated"
            proposal = changed
        elif choice in ("a", "apply"):
            approval = approve_in_terminal(proposal.action, deadline, audit)
            return proposal, approval, "approved" if approval else "not approved"
        else:
            trace("  Type one of the letters shown in brackets.", "yellow")


def apply_fix(
    proposal: Recommendation,
    approval: Approval,
    diagnosis: dict,
    policy: dict,
    audit: AuditLog,
) -> str:
    action = proposal.action
    since = datetime.now(UTC)
    result = execute(action, approval, diagnosis, audit)
    if not result.done:
        trace(f"\nNOT APPLIED  {result.message}", "bold red")
        return "failed" if result.before else "blocked"
    trace(f"\nAPPLIED  {result.message}", "bold green")

    trace("\nVERIFYING", "bold cyan")
    check = verify(
        action.name,
        since,
        policy,
        audit,
        memory_container=action.container if action.field == "memory_limit" else "",
        report=lambda text: trace(text, "default"),
    )
    if check.passed:
        trace(f"RECOVERED  after {check.seconds_to_healthy:.0f}s", "bold green")
        return "resolved"
    show_list("NOT RECOVERED", check.reasons)
    trace(f"Nothing else is tried. To go back: {proposal.rollback_plan}", "bold red")
    return "not recovered"


def remediate(diagnosis: dict, policy: dict, audit: AuditLog) -> str:
    """Take a validated diagnosis to a final outcome."""
    proposal = recommend(diagnosis, policy)
    log_proposal(proposal, audit)
    show_proposal(proposal)
    if not proposal.action:
        nothing_wrong = diagnosis["recommended_action_type"] == "none"
        return "no fault" if nothing_wrong else "escalated"
    proposal, approval, outcome = decide(proposal, diagnosis, policy, audit)
    if approval is None:
        return outcome
    return apply_fix(proposal, approval, diagnosis, policy, audit)


def load_diagnosis(path: str, audit: AuditLog) -> dict:
    """Load a saved diagnosis with the same checks as a fresh one."""
    diagnosis, problems = parse_diagnosis(Path(path).read_text(), set(TRIAGE_TOOLS))
    if problems:
        raise SystemExit(f"{path} is not a valid diagnosis: {'; '.join(problems)}")
    audit.record("incident_opened", "code", source="file", file=path)
    audit.record("diagnosis", "agent", status="replayed", diagnosis=diagnosis)
    return diagnosis


def main() -> None:
    parser = argparse.ArgumentParser(description="Diagnose and fix with approval.")
    parser.add_argument("--service", default="")
    parser.add_argument("--symptom", default="")
    parser.add_argument("--provider", help="Try this LLM provider first.")
    parser.add_argument("--from-file", help="Replay a saved diagnosis without the LLM.")
    args = parser.parse_args()
    logging.basicConfig(format="%(levelname)s %(message)s")

    try:
        policy = load_policy()
    except PolicyError as exc:
        raise SystemExit(f"Nothing can be changed: {exc}") from exc
    audit = AuditLog(new_incident_id())
    outcome = "stopped"
    try:
        if args.from_file:
            diagnosis = load_diagnosis(args.from_file, audit)
        else:
            config = load_config()
            if args.provider:
                config["llm"]["providers"].sort(
                    key=lambda item: item["name"] != args.provider
                )
            diagnosis = investigate(config, audit, args.service, args.symptom)
        outcome = remediate(diagnosis, policy, audit)
    except ApprovalError as exc:
        audit.record("blocked", "code", reason=str(exc))
        trace(f"\nBLOCKED  {exc}", "bold red")
        outcome = "blocked"
    except KeyboardInterrupt:
        outcome = "interrupted"
    finally:
        audit.record("incident_closed", "code", outcome=outcome)
        trace(f"\nOUTCOME  {outcome} | incident {audit.incident_id}", "bold")


if __name__ == "__main__":
    main()
