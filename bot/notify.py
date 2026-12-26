"""One-shot command: diagnose, send to Telegram, wait for the end."""
import argparse
import asyncio
import logging

from telegram.error import TelegramError

from bot.message import build_details, build_message, buttons, size, to_plain
from bot.telegram_bot import IncidentBot, make_app, start, stop
from core.agent import trace
from core.audit import AuditLog, new_incident_id
from core.config import load_config
from core.duration import how_long
from core.identity import allowed_id
from core.policy import PolicyError, load_policy
from core.recommend import Recommendation, recommend
from core.remediate import load_diagnosis
from core.triage import investigate
from tools.kube import ToolError

CONFLICT = (
    "Another program is polling with the same bot token. Telegram allows only one. "
    "Stop the other one (look in your other terminals) and try again."
)


def get_diagnosis(args: argparse.Namespace, config: dict, audit: AuditLog) -> dict:
    if args.from_file:
        return load_diagnosis(args.from_file, audit)
    if args.provider:
        config["llm"]["providers"].sort(key=lambda item: item["name"] != args.provider)
    return investigate(config, audit, args.service, args.symptom)


def show_preview(proposal: Recommendation, text: str) -> None:
    """Print what the phone would show. Nothing is sent."""
    plain = to_plain(text)
    print(f"\n----- MESSAGE ({size(plain)} of 4096) -----\n{plain}")
    for row in buttons(proposal):
        print("  ".join(f"[{label}]" for label, _ in row))
    if proposal.action:
        plain = to_plain(build_details(proposal))
        print(f"\n----- DETAILS ({size(plain)} of 4096) -----\n{plain}")


def dry_run(diagnosis: dict, policy: dict, audit: AuditLog) -> str:
    proposal = recommend(diagnosis, policy)
    footer = f"Incident {audit.incident_id}. Dry run, nothing was sent."
    duration = how_long(proposal.service)
    text = build_message(proposal, duration, footer, diagnosis["fault_found"])
    show_preview(proposal, text)
    audit.record("incident_closed", "code", outcome="dry run")
    return "dry run"


async def deliver(
    diagnosis: dict, policy: dict, audit: AuditLog, settings: dict
) -> str:
    """Send the incident and wait until it is decided, expired or stopped."""
    app = make_app(settings)
    incidents = IncidentBot(app.bot, audit)
    item = None
    try:
        await start(app, incidents, settings)
        item = await incidents.open(diagnosis, policy, audit)
        if item.state == "open":
            trace("\nSENT  Decide on your phone. Ctrl+C stops the bot.", "bold green")
            waits = [
                asyncio.create_task(item.done.wait()),
                asyncio.create_task(incidents.broken.wait()),
            ]
            await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
            if incidents.broken.is_set():
                trace(f"\nCONFLICT  {CONFLICT}", "bold red")
    finally:
        await stop(app, incidents)
        if item is None:
            audit.record("incident_closed", "code", outcome="not sent")
    return item.outcome


def main() -> None:
    parser = argparse.ArgumentParser(description="Send an incident to Telegram.")
    parser.add_argument("--service", default="")
    parser.add_argument("--symptom", default="")
    parser.add_argument("--provider", help="Try this LLM provider first.")
    parser.add_argument("--from-file", help="Replay a saved diagnosis without the LLM.")
    parser.add_argument("--dry-run", action="store_true", help="Print, do not send.")
    args = parser.parse_args()
    logging.basicConfig(format="%(levelname)s %(message)s")

    try:
        policy = load_policy()
        allowed_id()  # stop early if the setting is wrong
    except (PolicyError, ValueError) as exc:
        raise SystemExit(f"Nothing can be changed: {exc}") from exc
    config = load_config()
    audit = AuditLog(new_incident_id())
    outcome = "stopped"
    try:
        diagnosis = get_diagnosis(args, config, audit)
        if args.dry_run:
            outcome = dry_run(diagnosis, policy, audit)
        else:
            outcome = asyncio.run(
                deliver(diagnosis, policy, audit, config["telegram"])
            )
    except ToolError as exc:
        trace(f"\nThe cluster could not be read: {exc}", "bold red")
    except TelegramError as exc:
        # The type only: a full error text could contain the token.
        trace(f"\nTelegram failed: {type(exc).__name__}", "bold red")
    except KeyboardInterrupt:
        pass
    trace(f"\nOUTCOME  {outcome} | incident {audit.incident_id}", "bold")


if __name__ == "__main__":
    main()
