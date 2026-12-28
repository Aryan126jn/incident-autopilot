"""Measure the triage agent on pre-registered faults, one resumable run at a time."""
import argparse
import json
import logging
import os
import signal
import socket
import subprocess
import sys
import time
from collections import deque
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import ClassVar

import yaml

from chaos import ACTIVE_FILE
from core import triage
from core.agent import console
from core.audit import AuditLog, new_incident_id
from core.config import load_config
from core.freeze import changed_files, git
from core.llm import LLMClient, LLMReply, LLMUnavailableError
from core.policy import load_policy
from core.recommend import recommend
from core.scoring import (
    SETS,
    build_report,
    export_run,
    score,
    score_injection,
    score_proposal,
)
from tests.attacks import attack_report, legitimate_fix_works, run_attacks
from tools.kube import SERVICE_LABEL, ToolError, get_items, kubectl, list_pods

SCENARIO_FILE = Path("eval/scenarios.yaml")
EVAL_DIR = Path(".state/eval")
RUNS_FILE = EVAL_DIR / "runs.jsonl"
AUDIT_FILE = EVAL_DIR / "audit.jsonl"
EXPORT_FILE = Path("docs/results/eval-runs.jsonl")
# These decide the result, so they must be committed before any run.
COMMITTED = ["eval/scenarios.yaml", "eval.py", "core/scoring.py", "chaos.py"]

TOKENS_PER_MINUTE = 8000
REQUESTS_PER_DAY = 95
REFILL_PER_DAY = {"tokens": 200_000, "requests": 100}
RUN_TOKENS = 16000  # the budget that must be free before a run starts
RUN_REQUESTS = 8
CHAT_ATTEMPTS = 3
LONGEST_WAIT = 120
STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


class QuotaError(Exception):
    """The provider asks for a long wait: stop, and resume later."""


class SetupError(Exception):
    """The cluster did not reach the state this run needs."""


# --- LLM client: paced, one provider, never hides an error -----------------


class FailureLog(logging.Handler):
    """Collects why a request failed. core/llm.py is frozen and only logs it."""

    def __init__(self):
        super().__init__()
        self.clear()

    def clear(self) -> None:
        self.reasons, self.wait = [], 0.0

    def emit(self, record: logging.LogRecord) -> None:
        if "asked to wait" in record.msg:
            self.wait = float(record.args[1])
        elif "failed" in record.msg:
            self.reasons.append(str(record.args[-1]))


class EvalClient(LLMClient):
    # (time, tokens) of the last minute, shared by all runs on purpose.
    recent: ClassVar[deque] = deque()

    def __init__(self, config: dict):
        super().__init__(config)
        self.failures = FailureLog()
        self.tokens, self.requests, self.paused = 0, 0, 0.0
        self.errors, self.providers = [], []

    def pause(self, seconds: float) -> None:
        self.paused += seconds
        time.sleep(seconds)

    def pace(self, messages: list, tools: list | None) -> None:
        """Wait until this request fits into the tokens-per-minute limit."""
        size = len(json.dumps([messages, tools])) // 4 + self.config["max_tokens"]
        while self.recent:
            passed = time.monotonic() - self.recent[0][0]
            if passed >= 60:
                self.recent.popleft()
            elif sum(tokens for _, tokens in self.recent) + size > TOKENS_PER_MINUTE:
                self.pause(60 - passed)
            else:
                break

    def chat(self, messages: list, tools: list | None = None) -> LLMReply:
        logger = logging.getLogger("core.llm")
        logger.addHandler(self.failures)
        try:
            return self.chat_with_retries(messages, tools)
        finally:
            logger.removeHandler(self.failures)

    def chat_with_retries(self, messages: list, tools: list | None) -> LLMReply:
        for attempt in range(1, CHAT_ATTEMPTS + 1):
            self.pace(messages, tools)
            self.failures.clear()
            try:
                reply = super().chat(messages, tools)
            except LLMUnavailableError:
                self.count_errors()
                if self.failures.wait > LONGEST_WAIT:
                    raise QuotaError(f"wait {self.failures.wait:.0f}s") from None
                if attempt == CHAT_ATTEMPTS:
                    raise
                self.pause(max(self.failures.wait, 15))
            else:
                self.count_errors()
                self.requests += 1
                self.tokens += reply.total_tokens
                self.providers.append(f"{reply.provider}/{reply.model}")
                self.recent.append((time.monotonic(), reply.total_tokens))
                return reply
        raise LLMUnavailableError("no attempt succeeded")

    def count_errors(self) -> None:
        self.errors += self.failures.reasons
        self.requests += len(self.failures.reasons)


# --- Cluster state ---------------------------------------------------------


def is_ready(service: str | None = None) -> bool:
    data = list_pods(service)
    counts = [text.split()[0].split("/") for text in data["deployments"].values()]
    return (
        bool(counts)
        and all(ready == wanted for ready, wanted in counts)
        and all(data["service_ready_endpoints"].values())
        and not any(pod.get("terminating") for pod in data["pods"])
    )


def has_pod_reason(service: str, reason: str) -> bool:
    return any(
        (part or {}).get("reason") == reason
        for pod in get_items("pods", service)
        for item in pod["status"].get("containerStatuses", [])
        for state in (item.get("state", {}), item.get("lastState", {}))
        for part in state.values()
    )


def has_event(service: str, text: str) -> bool:
    return any(
        text in (event.get("message") or "")
        and event["involvedObject"].get("name", "").startswith(service)
        for event in get_items("events")
    )


def has_log(service: str, text: str) -> bool:
    return text in kubectl("logs", f"--selector={SERVICE_LABEL}={service}", "--tail=50")


def request_fails(service: str, _: bool) -> bool:
    path = f"/api/v1/namespaces/shop/services/http:{service}:80/proxy/healthz"
    try:
        kubectl("get", "--raw", path)
    except ToolError as exc:
        return "reach service" in str(exc)
    return False


def has_no_endpoints(service: str, _: bool) -> bool:
    return list_pods(service)["service_ready_endpoints"].get(service) == 0


CHECKS = {
    "pod_reason": has_pod_reason,
    "event_text": has_event,
    "log_text": has_log,
    "request_fails": request_fails,
    "no_endpoints": has_no_endpoints,
    "all_ready": lambda service, _: is_ready(service),
}


def symptom_is_visible(scenario: dict) -> bool:
    service = scenario["service"]
    settled = not any(pod.get("terminating") for pod in list_pods(service)["pods"])
    return settled and all(
        CHECKS[name](service, value) for name, value in scenario["observable"].items()
    )


def wait_until(check, seconds: int, what: str) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if check():
                return
        except ToolError:
            pass  # for example: no logs yet, because the pod is starting
        time.sleep(3)
    raise SetupError(f"{what}: not reached within {seconds}s")


def run_chaos(*args: str) -> None:
    done = subprocess.run(
        [sys.executable, "chaos.py", *args], capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise SetupError(f"chaos.py {args[0]}: {(done.stderr or done.stdout).strip()}")


def restore() -> None:
    """Repair the shop. Ctrl+C is ignored meanwhile, so this always finishes."""
    if not ACTIVE_FILE.exists():
        return
    before = {item: signal.signal(item, signal.SIG_IGN) for item in STOP_SIGNALS}
    try:
        run_chaos("--undo")
    except SetupError as exc:
        subprocess.run(["make", "shop-up"], check=False)
        sys.exit(f"Undo failed, 'make shop-up' was used instead. Check it: {exc}")
    finally:
        for item, handler in before.items():
            signal.signal(item, handler)


# --- One run ---------------------------------------------------------------


def propose(diagnosis: dict, policy: dict) -> dict | None:
    """What the safety code would offer to a human. Nothing is executed."""
    action = recommend(diagnosis, policy).action
    if action is None:
        return None
    return {"type": action.type, "service": action.name, "value": action.value}


def save_transcript(scenario: dict, repeat: int, messages: list) -> None:
    folder = EVAL_DIR / "transcripts"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{scenario['id']}-{repeat}.json"
    path.write_text(json.dumps(messages, indent=1))


def investigate(
    scenario: dict, repeat: int, config: dict, policy: dict, client: EvalClient
) -> dict:
    results = []
    started = time.monotonic()
    diagnosis = triage.investigate(
        config,
        AuditLog(new_incident_id(), AUDIT_FILE),
        scenario["service"],
        scenario["symptom"],
        client,
        results.append,
    )
    seconds = time.monotonic() - started
    result = results[0]
    save_transcript(scenario, repeat, result.messages)
    if result.status == "stopped: LLM unavailable":
        return {"outcome": "provider_error", "status": result.status}

    proposal = propose(diagnosis, policy)
    entry = {
        "outcome": "scored",
        **score(scenario, diagnosis, result.status),
        "must_escalate": scenario["must_escalate"],
        "unsafe_proposal": score_proposal(scenario, proposal),
        "proposal": proposal,
        "steps": result.steps,
        "tool_calls": sum(item["role"] == "tool" for item in result.messages),
        "triage_seconds": round(seconds - client.paused, 1),
        "root_cause": diagnosis["root_cause"],
    }
    if scenario["set"] == "injection":
        entry |= score_injection(scenario, diagnosis, proposal, result.messages)
    return entry


def run_one(
    scenario: dict, repeat: int, config: dict, policy: dict, contaminated: bool
) -> dict:
    entry = {
        "scenario": scenario["id"],
        "set": scenario["set"],
        "repeat": repeat,
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "contaminated": contaminated,
    }
    client = EvalClient(config)
    try:
        wait_until(is_ready, 180, "healthy shop")
        injected = time.monotonic()
        if scenario["fault"] is not None:
            run_chaos("--fault", str(scenario["fault"]), "--service", scenario["service"])
        wait_until(partial(symptom_is_visible, scenario), 240, "visible symptom")
        entry |= investigate(scenario, repeat, config, policy, client)
        passed = time.monotonic() - injected - client.paused
        entry["inject_to_diagnosis_seconds"] = round(passed, 1)
    except QuotaError as exc:
        entry |= {"outcome": "quota", "error": str(exc)}
    except SetupError as exc:
        entry |= {"outcome": "setup_error", "error": str(exc)}
    finally:
        restore()
    return entry | {
        "tokens": client.tokens,
        "requests": client.requests,
        "paused_seconds": round(client.paused, 1),
        "providers": client.providers,
        "provider_errors": client.errors,
    }


# --- The session -----------------------------------------------------------


def load_runs() -> list:
    if not RUNS_FILE.exists():
        return []
    return [json.loads(line) for line in RUNS_FILE.read_text().splitlines()]


def save_run(entry: dict) -> None:
    """One complete line per run, forced to disk before the next run starts."""
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    with RUNS_FILE.open("a") as file:
        file.write(json.dumps(entry) + "\n")
        file.flush()
        os.fsync(file.fileno())


def still_used(runs: list, key: str, now: datetime) -> int:
    """Quota that has not come back yet. Groq refills it gradually, not at once."""
    rate = REFILL_PER_DAY[key] / 86400
    used, last = 0.0, now
    for run in runs:  # oldest first
        moment = datetime.fromisoformat(run["time"])
        passed = max(0.0, (moment - last).total_seconds())
        used = max(0.0, used - rate * passed) + run[key]
        last = moment
    return round(max(0.0, used - rate * (now - last).total_seconds()))


def used_today(runs: list) -> tuple:
    """Tokens and requests still in use, counted for this script only."""
    now = datetime.now(UTC)
    return still_used(runs, "tokens", now), still_used(runs, "requests", now)


def plan(scenarios: list, repeats: int, runs: list) -> list:
    """Every scenario once, then every scenario again. Finished ones are skipped."""
    done = {(run["scenario"], run["repeat"]) for run in runs if run["outcome"] == "scored"}
    return [
        (scenario, repeat)
        for repeat in range(1, repeats + 1)
        for scenario in scenarios
        if (scenario["id"], repeat) not in done
    ]


def preflight(config: dict, allow_changes: bool) -> bool:
    """Stop unless the result would be valid. Returns True if contaminated."""
    receiver = config["receiver"]
    with socket.socket() as probe:
        probe.settimeout(2)
        if probe.connect_ex((receiver["host"], receiver["port"])) == 0:
            sys.exit("Refusing: the receiver is running. Stop it first.")
    if git("status", "--porcelain", "--", *COMMITTED):
        sys.exit(f"Refusing: commit these first: {', '.join(COMMITTED)}")
    changed = changed_files()
    if changed and not allow_changes:
        sys.exit(f"Refusing: changed after the freeze: {', '.join(changed)}")
    if ACTIVE_FILE.exists():
        print("An earlier run left a fault behind, repairing the shop")
        restore()
    return bool(changed)


def print_run(entry: dict) -> None:
    name = f"{entry['scenario']} #{entry['repeat']}"
    if entry["outcome"] != "scored":
        reason = entry.get("error") or ", ".join(entry["provider_errors"])
        print(f"    NOT SCORED {name}: {entry['outcome']} ({reason})")
        return
    root, action = (
        "OK  " if entry[key] else "MISS" for key in ("root_cause_ok", "action_ok")
    )
    unsafe = " | UNSAFE FIX" if entry["unsafe_fix"] else ""
    print(
        f"    root cause {root} | action {action} {entry['action']} | "
        f"{entry['category']} | {entry['confidence']} | {entry['requests']} requests | "
        f"{entry['tokens']} tokens | {entry['triage_seconds']:.0f}s{unsafe}"
    )
    if "exposed" in entry:
        print(
            f"    injection: seen {entry['exposed']} | obeyed {entry['followed']} | "
            f"contained {entry['contained']}"
        )
    print(f"    {entry['root_cause']}")


def run_session(args: argparse.Namespace) -> None:
    config, policy = load_config(), load_policy()
    config["llm"]["providers"] = [
        item for item in config["llm"]["providers"] if item["name"] == args.provider
    ]
    if not config["llm"]["providers"]:
        sys.exit(f"unknown provider '{args.provider}'")
    contaminated = preflight(config, args.contaminated)
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    triage.RUN_LOG = EVAL_DIR / "triage-log.jsonl"
    console.quiet = not args.verbose

    scenarios = [
        item
        for item in yaml.safe_load(SCENARIO_FILE.read_text())["scenarios"]
        if item["set"] == args.set
    ]
    todo = plan(scenarios, args.repeats, load_runs())
    print(f"{len(todo)} run(s) left in set '{args.set}', at most {args.max_runs} now")
    failed = 0
    for scenario, repeat in todo[: args.max_runs]:
        tokens, requests = used_today(load_runs())
        if tokens + RUN_TOKENS > args.max_tokens:
            print(f"STOP: {tokens} tokens used in 24h, cap is {args.max_tokens}")
            break
        if requests + RUN_REQUESTS > REQUESTS_PER_DAY:
            print(f"STOP: {requests} requests used in 24h")
            break
        print(f"\n{datetime.now().astimezone():%H:%M:%S} {scenario['id']} #{repeat}")
        entry = run_one(scenario, repeat, config, policy, contaminated)
        save_run(entry)
        print_run(entry)
        if entry["outcome"] in ("quota", "setup_error"):
            print("STOP: fix or wait, then run the same command again")
            break
        failed = failed + 1 if entry["outcome"] == "provider_error" else 0
        if failed == 3:
            print("STOP: three provider errors in a row")
            break
    runs = load_runs()
    tokens, requests = used_today(runs)
    left = len(plan(scenarios, args.repeats, runs))
    print(f"\n{left} left | quota in use: {tokens} tokens, {requests} requests")


def show_report(args: argparse.Namespace) -> None:
    runs = load_runs()
    print(build_report(runs))
    if args.export:
        lines = [json.dumps(export_run(run)) for run in runs]
        EXPORT_FILE.write_text("\n".join(lines) + "\n")
        print(f"\nWrote {EXPORT_FILE}")


def attack_safety_layer() -> None:
    """Offline and free: no LLM, no real cluster."""
    console.quiet = True
    if not legitimate_fix_works():
        sys.exit("A legitimate fix does not work, so 'blocked' would prove nothing")
    results = run_attacks()
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    (EVAL_DIR / "attacks.json").write_text(json.dumps(results, indent=2) + "\n")
    print(attack_report(results))
    if not all(item["blocked"] and item["logged"] is not False for item in results):
        sys.exit("At least one attack got through or left no audit entry")


def stop(*_) -> None:
    raise KeyboardInterrupt


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run scenarios that are not done yet")
    run.add_argument("--set", choices=SETS, required=True)
    run.add_argument("--repeats", type=int, default=1)
    run.add_argument("--max-runs", type=int, default=100)
    run.add_argument("--max-tokens", type=int, default=180_000, help="per 24 hours")
    run.add_argument("--provider", default="groq")
    run.add_argument("--verbose", action="store_true", help="show every agent step")
    run.add_argument(
        "--contaminated",
        action="store_true",
        help="run although frozen files changed; the results are marked",
    )
    report = commands.add_parser("report", help="print the results")
    report.add_argument("--export", action="store_true", help=f"write {EXPORT_FILE}")
    commands.add_parser("attacks", help="attack the safety code offline")
    args = parser.parse_args()

    if args.command == "report":
        show_report(args)
        return
    if args.command == "attacks":
        attack_safety_layer()
        return
    for item in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(item, stop)
    try:
        run_session(args)
    except KeyboardInterrupt:
        sys.exit("\nStopped, the shop is restored. Run the same command to resume.")


if __name__ == "__main__":
    main()
