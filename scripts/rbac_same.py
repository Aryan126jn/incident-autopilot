"""Check that the 7 read-only tools answer the same as admin and as READER."""
import json
import os
import re
import sys
from pathlib import Path

from tools import kube

READER = Path(".state/kube/reader.yaml").resolve()
SERVICES = ("payments", "cart", "auth")
ATTEMPTS = 3  # the cluster can really change between two reads
CHANGING = (
    r"\d+[mh] ago",
    r"\d{4}-\d\d-\d\dT[\d:.]+Z?",
    r"\w{3}, \d\d \w{3} \d{4} [\d:]+ [+-]\d{4}",
    r'(?<="cpu_used": ")[^"]*',
    r'(?<="memory_used": ")[^"]*',
)


def answer(call: tuple, login: str | None) -> tuple:
    """Return (normalized text, failed)."""
    if login:
        os.environ["KUBECONFIG"] = login
    else:
        os.environ.pop("KUBECONFIG", None)
    function, *args = call
    try:
        result, failed = function(*args), False
    except kube.ToolError as exc:
        result, failed = {"error": str(exc)}, True
    text = json.dumps(result, sort_keys=True)
    for pattern in CHANGING:
        text = re.sub(pattern, "<changing>", text)
    return text, failed


def build_calls() -> list:
    calls = [(kube.list_pods,), (kube.get_events,), (kube.get_metrics,)]
    for name in SERVICES:
        calls += [
            (kube.list_pods, name),
            (kube.get_events, name),
            (kube.get_metrics, name),
            (kube.get_rollout_history, name),
        ]
        for kind in ("deployment", "service"):
            calls.append((kube.describe_resource, kind, name))
            calls.append((kube.get_resource_yaml, kind, name))
        pod = kube.get_items("pods", name)[0]["metadata"]["name"]
        calls += [
            (kube.get_logs, pod),
            (kube.get_logs, pod, True),
            (kube.describe_resource, "pod", pod),
            (kube.get_resource_yaml, "pod", pod),
        ]
    return calls


def main() -> None:
    if not READER.is_file():
        raise SystemExit("no reader login: run make rbac-up")
    os.environ.pop("KUBECONFIG", None)
    different = failures = 0
    calls = build_calls()
    for call in calls:
        for _ in range(ATTEMPTS):
            admin, failed = answer(call, None)
            reader, _ = answer(call, str(READER))
            if admin == reader:
                break
        failures += failed
        if admin != reader:
            different += 1
            print("DIFFERENT", call[0].__name__, *call[1:])
            print("  admin: ", admin[:300])
            print("  reader:", reader[:300])
    tools = {call[0].__name__ for call in calls}
    print(
        f"{len(tools)} tools, {len(calls)} calls, {different} different, "
        f"{failures} failed the same way for both"
    )
    sys.exit(1 if different else 0)


if __name__ == "__main__":
    main()
