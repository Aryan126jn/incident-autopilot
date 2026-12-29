"""Check that a service really recovered after a change. Plain code, no LLM."""
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from core.audit import AuditLog
from core.live_state import (
    CannotSize,
    current_revision,
    get_containers,
    get_deployment,
    get_value,
    healthy_usage,
)
from core.quantities import memory_bytes
from tools.access import planner_get_items as get_items
from tools.kube import REVISION_KEY, ToolError, list_pods

HASH_LABEL = "pod-template-hash"


@dataclass(frozen=True)
class Verification:
    passed: bool
    reasons: tuple
    seconds_to_healthy: float | None  # used later for time to recovery
    seconds_total: float


def rollout_problems(deployment: dict) -> list:
    status, desired = deployment["status"], deployment["spec"]["replicas"]
    if status.get("observedGeneration", 0) < deployment["metadata"]["generation"]:
        return ["Kubernetes has not processed the change yet"]
    problems = []
    updated = status.get("updatedReplicas", 0)
    if updated != desired or status.get("replicas", 0) != desired:
        problems.append(f"rollout not finished: {updated} of {desired} pods updated")
    ready = status.get("readyReplicas", 0)
    if desired < 1 or ready != desired:
        problems.append(f"{ready} of {desired} replicas ready")
    return problems


def current_pods(deployment: dict) -> list:
    """Pods made from the newest template, without the ones being replaced."""
    uid, revision = deployment["metadata"]["uid"], str(current_revision(deployment))
    hashes = {
        item["metadata"]["labels"][HASH_LABEL]
        for item in get_items("replicasets")
        if item["metadata"]["annotations"].get(REVISION_KEY) == revision
        and any(
            owner["uid"] == uid
            for owner in item["metadata"].get("ownerReferences", [])
        )
    }
    return [
        pod
        for pod in get_items("pods", deployment["metadata"]["name"])
        if pod["metadata"]["labels"].get(HASH_LABEL) in hashes
        and not pod["metadata"].get("deletionTimestamp")
    ]


def restarted_since(pods: list, since: datetime) -> list:
    names = []
    for pod in pods:
        for item in pod["status"].get("containerStatuses", []):
            if item["restartCount"] == 0:
                continue
            ended = item.get("lastState", {}).get("terminated") or {}
            finished = ended.get("finishedAt")
            if not finished or datetime.fromisoformat(finished) >= since:
                names.append(pod["metadata"]["name"])
    return names


def memory_problems(deployment: dict, container: str) -> list:
    name, desired = deployment["metadata"]["name"], deployment["spec"]["replicas"]
    try:
        usage = healthy_usage(name, container)
    except CannotSize:
        usage = []
    if len(usage) < desired:
        return [f"waiting for memory data: {len(usage)} of {desired} pods"]
    limit = next(
        get_value(item, "limits", "memory")
        for item in get_containers(deployment)
        if item["name"] == container
    )
    used = max(memory for _, memory, _ in usage)
    if limit and used >= memory_bytes(limit):
        return [f"memory use is not below the limit {limit}"]
    return []


def check_health(name: str, since: datetime, memory_container: str) -> tuple:
    """Return (problems, final). Final means that waiting cannot help."""
    deployment = get_deployment(name)
    problems = rollout_problems(deployment)
    restarted = restarted_since(current_pods(deployment), since)
    if restarted:
        return [f"pod restarted after the change: {item}" for item in restarted], True
    if problems:
        return problems, False
    desired = deployment["spec"]["replicas"]
    endpoints = list_pods(name)["service_ready_endpoints"].get(name, 0)
    if endpoints != desired:
        problems.append(f"{endpoints} of {desired} endpoints ready")
    if memory_container:
        problems += memory_problems(deployment, memory_container)
    return problems, False


def verify(
    name: str,
    since: datetime,
    policy: dict,
    audit: AuditLog,
    memory_container: str = "",
    report: Callable = print,
) -> Verification:
    """Watch until the service stays healthy, a pod restarts, or time runs out."""
    rules = policy["verifier"]
    started = time.monotonic()
    healthy_since, last_shown = None, None
    while True:
        try:
            problems, final = check_health(name, since, memory_container)
        except ToolError as exc:  # a short API hiccup should not end the check
            problems, final = [f"could not read the cluster: {exc}"], False
        now = time.monotonic()
        if problems:
            healthy_since = None
        elif healthy_since is None:
            healthy_since = now

        shown = "; ".join(problems) or (
            f"healthy, watching {rules['stable_seconds']}s to be sure"
        )
        if shown != last_shown:
            report(f"  [{now - started:4.0f}s] {shown}")
            last_shown = shown

        stable = (
            healthy_since is not None
            and now - healthy_since >= rules["stable_seconds"]
        )
        if stable or final or now - started >= rules["timeout_seconds"]:
            break
        time.sleep(rules["poll_seconds"])

    if stable:
        reasons = ("rollout finished, replicas and endpoints ready, no restarts",)
    else:
        reasons = tuple(problems) or ("time ran out before it was stable",)
    to_healthy = round(healthy_since - started, 1) if stable else None
    result = Verification(stable, reasons, to_healthy, round(now - started, 1))
    audit.record(
        "verification",
        "code",
        service=name,
        result="passed" if stable else "failed",
        reasons=result.reasons,
        seconds_to_healthy=result.seconds_to_healthy,
        seconds_total=result.seconds_total,
        change_started=since.astimezone(UTC).isoformat(timespec="milliseconds"),
    )
    return result
