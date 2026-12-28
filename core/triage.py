"""Triage entry point: investigate the shop and print a validated diagnosis."""
import argparse
import json
import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from rich.table import Table
from rich.text import Text

from core.agent import AgentResult, FinalTool, console, run_agent, trace
from core.audit import AuditLog, new_incident_id
from core.config import load_config
from core.diagnosis import SUBMIT_SCHEMA, parse_diagnosis, safe_escalation
from core.llm import LLMClient
from core.prompts import TRIAGE_PROMPT
from tools.kube import NAMESPACE
from tools.registry import TRIAGE_TOOLS

RUN_LOG = Path(".state/triage-log.jsonl")


def build_task(service: str, symptom: str) -> str:
    parts = [f"Alert: something may be wrong in namespace {NAMESPACE}."]
    if service:
        parts.append(f"Possibly affected service: {service}.")
    if symptom:
        parts.append(f"Reported symptom: {symptom}.")
    return " ".join(parts)


def print_summary(diagnosis: dict) -> None:
    table = Table(title="Diagnosis", show_header=False, show_lines=True)
    for field, value in diagnosis.items():
        if field == "evidence":
            value = "\n".join(f"[{item['tool']}] {item['fact']}" for item in value)
        # Text() prints model output literally, without treating it as styling.
        table.add_row(field, Text(str(value)))
    console.print(table)
    console.print_json(json.dumps(diagnosis))


def log_run(result: AgentResult, diagnosis: dict, seconds: float) -> None:
    entry = {
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "status": result.status,
        "requests": result.steps,
        "tokens": result.total_tokens,
        "seconds": round(seconds, 1),
        "providers": result.providers,
        "diagnosis": diagnosis,
    }
    RUN_LOG.parent.mkdir(exist_ok=True)
    with RUN_LOG.open("a") as file:
        file.write(json.dumps(entry) + "\n")


def audit_tool_call(audit: AuditLog, name: str, arguments: str, result: str) -> None:
    """Log what was asked, not the output, which can hold private settings."""
    audit.record(
        "tool_call" if name in TRIAGE_TOOLS else "blocked",
        "agent",
        tool=name,
        arguments=arguments,
        failed=result.startswith(f'{{"tool":"{name}","error":'),
    )


def investigate(
    config: dict,
    audit: AuditLog,
    service: str = "",
    symptom: str = "",
    client: LLMClient | None = None,
    on_result: Callable | None = None,
) -> dict:
    """Run one triage, print and log it, and return a safe-to-use diagnosis.

    The evaluation passes its own client and reads the full result.
    """
    audit.record("incident_opened", "code", service=service, symptom=symptom)
    started = time.monotonic()
    result = run_agent(
        build_task(service, symptom),
        client or LLMClient(config),
        config["agent"]["max_steps"],
        TRIAGE_PROMPT,
        TRIAGE_TOOLS,
        FinalTool("submit_diagnosis", SUBMIT_SCHEMA, parse_diagnosis),
        on_tool_call=partial(audit_tool_call, audit),
    )
    seconds = time.monotonic() - started
    if on_result:
        on_result(result)

    completed = result.status == "completed"
    diagnosis = result.answer if completed else safe_escalation(result.status)
    audit.record(
        "diagnosis",
        "agent" if completed else "code",
        status=result.status,
        seconds=round(seconds, 1),
        diagnosis=diagnosis,
    )
    print_summary(diagnosis)
    log_run(result, diagnosis, seconds)
    trace(
        f"RESULT  {result.status} | requests: {result.steps} | "
        f"tokens: {result.total_tokens} | {seconds:.0f}s | "
        f"providers: {', '.join(result.providers) or 'none'}",
        "bold",
    )
    return diagnosis


def main() -> None:
    config = load_config()
    providers = config["llm"]["providers"]
    parser = argparse.ArgumentParser(description="Investigate the shop namespace.")
    parser.add_argument("--service", default="")
    parser.add_argument("--symptom", default="")
    parser.add_argument(
        "--provider",
        choices=[item["name"] for item in providers],
        help="Try this provider first; the others stay as fallbacks.",
    )
    args = parser.parse_args()
    if args.provider:
        providers.sort(key=lambda item: item["name"] != args.provider)

    logging.basicConfig(format="%(levelname)s %(message)s")
    audit = AuditLog(new_incident_id())
    investigate(config, audit, args.service, args.symptom)


if __name__ == "__main__":
    main()