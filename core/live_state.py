"""Live facts and safe value ranges, read only from the cluster."""
import json
import math
from dataclasses import dataclass
from urllib.parse import quote

from core.policy import State
from core.quantities import cpu_millis, memory_bytes
from tools.access import planner_get_items as get_items
from tools.access import planner_kubectl as kubectl
from tools.kube import (
    NAMESPACE,
    REVISION_KEY,
    SERVICE_LABEL,
    ToolError,
    check_name,
)

MI = 1024**2


class CannotSize(Exception):
    """There is not enough live data to choose a value safely."""


@dataclass(frozen=True)
class Sizing:
    current: str
    recommended: str
    minimum_safe: str
    maximum_safe: str
    formula: str


# --- Reading the cluster --------------------------------------------------


def get_deployment(name: str) -> dict:
    return json.loads(kubectl("get", "deployment", check_name(name), "-o", "json"))


def get_containers(deployment: dict) -> list:
    return deployment["spec"]["template"]["spec"]["containers"]


def only_container(deployment: dict) -> dict:
    """The diagnosis names no container, so more than one is ambiguous."""
    containers = get_containers(deployment)
    if len(containers) != 1:
        raise CannotSize("the deployment has several containers; a human must choose")
    return containers[0]


def get_value(container: dict, group: str, resource: str) -> str:
    """Read one setting, for example group 'limits' and resource 'memory'."""
    return str(container.get("resources", {}).get(group, {}).get(resource, ""))


def current_revision(deployment: dict) -> int:
    return int(deployment["metadata"]["annotations"][REVISION_KEY])


def get_revisions(deployment: dict) -> dict:
    """Map each kept revision number to its pod template."""
    uid = deployment["metadata"]["uid"]
    return {
        int(item["metadata"]["annotations"][REVISION_KEY]): item["spec"]["template"]
        for item in get_items("replicasets")
        if any(
            owner["uid"] == uid
            for owner in item["metadata"].get("ownerReferences", [])
        )
    }


def is_healthy(pod: dict) -> bool:
    if pod["metadata"].get("deletionTimestamp"):
        return False
    status = pod["status"]
    for item in status.get("containerStatuses", []):
        ended = item.get("lastState", {}).get("terminated") or {}
        if ended.get("reason") == "OOMKilled":
            return False
    return any(
        item["type"] == "Ready" and item["status"] == "True"
        for item in status.get("conditions", [])
    )


def healthy_usage(name: str, container: str) -> list:
    """Current use of each healthy replica as (cpu millis, memory bytes, pod)."""
    healthy = {
        pod["metadata"]["name"]: pod
        for pod in get_items("pods", name)
        if is_healthy(pod)
    }
    try:
        output = kubectl("top", "pods", "--containers", "--no-headers")
    except ToolError as exc:
        raise CannotSize(f"no usage data: {exc}") from exc
    usage = []
    for line in output.splitlines():
        pod, item, cpu, memory = line.split()[:4]
        if pod in healthy and item == container:
            usage.append((cpu_millis(cpu), memory_bytes(memory), healthy[pod]))
    if not usage:
        raise CannotSize("no healthy replica has usage data to size from")
    return usage


def query_prometheus(query: str, source: dict) -> dict:
    """Run one read-only query through the Kubernetes API: {pod: value}."""
    path = (
        f"/api/v1/namespaces/{source['namespace']}/services/"
        f"http:{source['service']}:{source['port']}/proxy/api/v1/query"
        f"?query={quote(query, safe='')}"
    )
    answer = json.loads(kubectl("get", "--raw", path))
    if answer["status"] != "success":
        raise ValueError("Prometheus could not answer the query")
    return {
        item["metric"]["pod"]: int(float(item["value"][1]))
        for item in answer["data"]["result"]
    }


def memory_peak(container: str, pods: list, source: dict) -> int | None:
    """Highest memory use of these pods in the window, or None if unknown."""
    series = (
        f'container_memory_working_set_bytes{{namespace="{NAMESPACE}",'
        f'container="{container}",pod=~"{"|".join(pods)}"}}'
        f"[{source['window_minutes']}m]"
    )
    try:
        samples = query_prometheus(
            f"sum by (pod) (count_over_time({series}))", source
        )
        peaks = query_prometheus(f"max by (pod) (max_over_time({series}))", source)
    except (ToolError, ValueError, KeyError, TypeError, OverflowError):
        return None  # the caller falls back to current use
    known = [
        peaks[pod]
        for pod in pods
        if pod in peaks and samples.get(pod, 0) >= source["minimum_samples"]
    ]
    return max(known, default=None)


def pod_cpu_request(pod: dict) -> int:
    return sum(
        cpu_millis(get_value(item, "requests", "cpu") or "0")
        for item in pod["spec"]["containers"]
    )


def node_cpu(name: str) -> tuple:
    """Return (allocatable, requested by everything except this deployment)."""
    nodes = get_items("nodes")
    if len(nodes) != 1:
        raise CannotSize("CPU sizing supports a single-node cluster only")
    allocatable = cpu_millis(nodes[0]["status"]["allocatable"]["cpu"])
    pods = json.loads(kubectl("get", "pods", "--all-namespaces", "-o", "json"))
    others = 0
    for pod in pods["items"]:
        own = (
            pod["metadata"]["namespace"] == NAMESPACE
            and pod["metadata"].get("labels", {}).get(SERVICE_LABEL) == name
        )
        if not own and pod["status"].get("phase") not in ("Succeeded", "Failed"):
            others += pod_cpu_request(pod)
    return allocatable, others


# --- Sizing: observed use plus a margin, rounded up -----------------------


def with_margin(value: int, percent: int, step: int) -> int:
    return math.ceil(value * (100 + percent) / (100 * step)) * step


def size_memory(deployment: dict, policy: dict) -> Sizing:
    container = only_container(deployment)
    rules, bounds = policy["sizing"], policy["bounds"]["memory_limit"]
    usage = healthy_usage(deployment["metadata"]["name"], container["name"])
    used = max(memory for _, memory, _ in usage)
    basis = "current use of a healthy replica, peak history unavailable"
    history = rules["memory_peak"]
    pods = [pod["metadata"]["name"] for _, _, pod in usage]
    peak = memory_peak(container["name"], pods, history)
    if peak is not None:
        used = max(used, peak)
        minutes = history["window_minutes"]
        basis = f"observed peak of a healthy replica in the last {minutes} min"
    step = rules["memory_round_to_mi"] * MI
    request = memory_bytes(get_value(container, "requests", "memory") or "0")

    low = max(
        with_margin(used, rules["memory_minimum_margin_percent"], step),
        memory_bytes(bounds["min"]),
        request,
    )
    high = memory_bytes(bounds["max"])
    if low > high:
        raise CannotSize("the service needs more memory than the policy maximum")
    percent = rules["memory_recommended_margin_percent"]
    best = min(max(with_margin(used, percent, step), low), high)
    return Sizing(
        current=get_value(container, "limits", "memory") or "not set",
        recommended=f"{math.ceil(best / MI)}Mi",
        minimum_safe=f"{math.ceil(low / MI)}Mi",
        maximum_safe=f"{high // MI}Mi",
        formula=(
            f"{basis} ({used // MI}Mi) "
            f"+ {percent}% margin, rounded up to {step // MI}Mi steps"
        ),
    )


def size_cpu(deployment: dict, policy: dict) -> Sizing:
    container = only_container(deployment)
    name = deployment["metadata"]["name"]
    replicas = deployment["spec"]["replicas"]
    if replicas < 1:
        raise CannotSize("the deployment is scaled to zero")
    rules, bounds = policy["sizing"], policy["bounds"]["cpu_request"]
    usage = healthy_usage(name, container["name"])
    used = max(cpu for cpu, _, _ in usage)
    # Idle use says little about load, so never go below what already works.
    working = max(pod_cpu_request(pod) for _, _, pod in usage)

    allocatable, others = node_cpu(name)
    usable = allocatable * (100 - rules["cpu_node_headroom_percent"]) // 100
    limit = get_value(container, "limits", "cpu") or bounds["max"]
    high = min(
        cpu_millis(bounds["max"]), cpu_millis(limit), (usable - others) // replicas
    )
    step = rules["cpu_round_to_millis"]
    low = max(
        with_margin(used, rules["cpu_minimum_margin_percent"], step),
        cpu_millis(bounds["min"]),
    )
    if low > high:
        raise CannotSize("no safe CPU request fits on the node")
    percent = rules["cpu_recommended_margin_percent"]
    best = min(max(with_margin(used, percent, step), working, low), high)
    return Sizing(
        current=get_value(container, "requests", "cpu") or "not set",
        recommended=f"{best}m",
        minimum_safe=f"{low}m",
        maximum_safe=f"{high}m",
        formula=(
            f"the larger of current use ({used}m) + {percent}% margin and the "
            f"request of a healthy replica ({working}m), capped to fit the node"
        ),
    )


SIZERS = {"memory_limit": size_memory, "cpu_request": size_cpu}


def read_state(deployment: dict, diagnosis: dict, field: str, policy: dict) -> State:
    """Collect the facts the policy checks. Unknown ranges stay empty."""
    low = high = ""
    if field in SIZERS:
        try:
            sizing = SIZERS[field](deployment, policy)
            low, high = sizing.minimum_safe, sizing.maximum_safe
        except CannotSize:
            pass  # the policy refuses an action without a safe range
    current = current_revision(deployment)
    return State(
        name=deployment["metadata"]["name"],
        generation=deployment["metadata"]["generation"],
        confidence=diagnosis["confidence"],
        diagnosed_action=diagnosis["recommended_action_type"],
        containers=tuple(item["name"] for item in get_containers(deployment)),
        minimum_safe=low,
        maximum_safe=high,
        revisions=tuple(sorted(set(get_revisions(deployment)) - {current})),
    )
