"""Triage entry point: investigate the shop and print a validated diagnosis."""
import argparse
import json
import logging
import time
from datetime import UTC, datetime
from pathlib import Path

from rich.table import Table
from rich.text import Text

from core.agent import AgentResult, FinalTool, console, run_agent, trace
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
    started = time.monotonic()
    result = run_agent(
        build_task(args.service, args.symptom),
        LLMClient(config),
        config["agent"]["max_steps"],
        TRIAGE_PROMPT,
        TRIAGE_TOOLS,
        FinalTool("submit_diagnosis", SUBMIT_SCHEMA, parse_diagnosis),
    )
    seconds = time.monotonic() - started

    completed = result.status == "completed"
    diagnosis = result.answer if completed else safe_escalation(result.status)
    print_summary(diagnosis)
    log_run(result, diagnosis, seconds)
    trace(
        f"RESULT  {result.status} | requests: {result.steps} | "
        f"tokens: {result.total_tokens} | {seconds:.0f}s | "
        f"providers: {', '.join(result.providers) or 'none'}",
        "bold",
    )


if __name__ == "__main__":
    main()