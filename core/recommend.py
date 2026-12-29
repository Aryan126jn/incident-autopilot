"""Turn a diagnosis into a sized proposal. Plain code: the LLM is not used here."""
import copy
import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from core.live_state import (
    MI,
    SIZERS,
    CannotSize,
    current_revision,
    get_deployment,
    get_revisions,
    get_value,
    is_healthy,
    node_cpu,
    only_container,
    pod_cpu_request,
)
from core.policy import Action
from core.quantities import cpu_millis, memory_bytes
from tools.access import planner_get_items as get_items
from tools.kube import NAMESPACE, ToolError, flatten, list_pods, shorten

RECENT_MINUTES = 30
CUSTOM_MEMORY = re.compile(r"[0-9]{1,6}(Mi|Gi)")
FIELD_GROUPS = {
    "memory_limit": ("limits", "memory"),
    "cpu_request": ("requests", "cpu"),
}


class CustomValueError(Exception):
    """The typed value was refused. The message explains why."""


@dataclass(frozen=True)
class Recommendation:
    """Everything a person needs to decide. With no action there is no fix."""

    service: str
    severity: str
    impact: str
    symptom: str
    root_cause: str
    confidence: str
    evidence: tuple
    action: Action | None = None
    no_fix_reason: str = ""
    current: str = ""
    recommended: str = ""
    minimum_safe: str = ""
    maximum_safe: str = ""
    formula: str = ""
    changes: tuple = ()  # for a rollback: what differs between the revisions
    if_approved: tuple = ()
    if_ignored: tuple = ()
    rollback_plan: str = ""
    blast_radius: str = ""


# --- Severity and impact --------------------------------------------------


def classify(ready: int, desired: int) -> str:
    """Severity by user impact, as defined in policy.yaml."""
    if ready == 0:
        return "SEV1"
    down = desired - ready
    if down * 2 >= desired:
        return "SEV2"
    return "SEV3" if down > 0 else "SEV4"


def ready_count(deployment: dict) -> tuple:
    """Return (replicas that can serve users, replicas wanted).

    A ready pod that its Service cannot reach serves nobody, so it does not count.
    """
    name = deployment["metadata"]["name"]
    ready = deployment["status"].get("readyReplicas", 0)
    endpoints = list_pods(name)["service_ready_endpoints"].get(name, ready)
    return min(ready, endpoints), deployment["spec"]["replicas"]


def describe_impact(ready: int, desired: int) -> str:
    if ready == 0:
        return f"0 of {desired} replicas can serve users: the service is down"
    if ready < desired:
        return f"{ready} of {desired} replicas can serve users: less capacity"
    return f"all {desired} replicas can serve users: no visible impact"


# --- What to change -------------------------------------------------------


def pick_field(name: str) -> str:
    """Decide what to resize from live pods, because the diagnosis cannot say."""
    cutoff = datetime.now(UTC) - timedelta(minutes=RECENT_MINUTES)
    found = set()
    for pod in get_items("pods", name):
        for item in pod["status"].get("containerStatuses", []):
            for state in (item.get("state", {}), item.get("lastState", {})):
                ended = state.get("terminated") or {}
                if ended.get("reason") != "OOMKilled":
                    continue
                if datetime.fromisoformat(ended["finishedAt"]) >= cutoff:
                    found.add("memory_limit")
        for condition in pod["status"].get("conditions", []):
            unscheduled = (
                condition["type"] == "PodScheduled" and condition["status"] == "False"
            )
            if unscheduled and "Insufficient cpu" in condition.get("message", ""):
                found.add("cpu_request")
    if len(found) != 1:
        raise CannotSize(
            "live pods do not clearly show one memory or CPU problem to fix"
        )
    return found.pop()


def check_custom_value(text: str, field: str, low: str, high: str) -> str:
    """Return a typed value in its standard form, or explain the refusal."""
    text = text.strip()
    if field == "memory_limit":
        if not CUSTOM_MEMORY.fullmatch(text):
            raise CustomValueError("type a whole number with Mi or Gi, such as 128Mi")
        value, parse = memory_bytes(text), memory_bytes
        standard = f"{value // MI}Mi"
    elif field == "cpu_request":
        try:
            value, parse = cpu_millis(text), cpu_millis
        except ValueError as exc:
            raise CustomValueError("type CPU like 50m or 0.05") from exc
        standard = f"{value}m"
    else:
        raise CustomValueError("this kind of fix has no custom value")
    if value < parse(low):
        raise CustomValueError(f"{standard} is below the minimum safe value {low}")
    if value > parse(high):
        raise CustomValueError(f"{standard} is above the maximum allowed value {high}")
    return standard


def template_changes(before: dict, after: dict) -> tuple:
    old, new = flatten(before), flatten(after)
    return tuple(
        f"{path}: {shorten(str(old.get(path)), 80)} -> {shorten(str(new.get(path)), 80)}"
        for path in sorted(old.keys() | new.keys())
        if old.get(path) != new.get(path) and not path.endswith("pod-template-hash")
    )


# --- Side effects ---------------------------------------------------------


def pod_count(value: int | str, desired: int) -> int:
    """maxUnavailable is a number or a percentage, which is rounded down."""
    if isinstance(value, str) and value.endswith("%"):
        return math.floor(desired * int(value[:-1]) / 100)
    return int(value)


def describe_restart(deployment: dict, replaced: int) -> str:
    desired = deployment["spec"]["replicas"]
    if replaced == 0:
        return "Restart: none, the healthy pods already run this version."
    strategy = deployment["spec"]["strategy"]
    if strategy["type"] == "Recreate":
        return "Restart: all pods stop before new ones start, so expect downtime."
    rolling = strategy.get("rollingUpdate", {})
    down = pod_count(rolling.get("maxUnavailable", "25%"), desired)
    kept = max(desired - down, 0)
    if kept == 0:
        return f"Restart: all {desired} pods can be down together, brief downtime."
    return (
        f"Restart: {replaced} of {desired} pods replaced, at most {down} at a time, so "
        f"capacity can drop to {kept} of {desired} for a short time."
    )


def total_memory_limit(template: dict, replicas: int) -> int:
    return replicas * sum(
        memory_bytes(get_value(item, "limits", "memory") or "0")
        for item in template["spec"]["containers"]
    )


def describe_capacity(deployment: dict, after: dict, policy: dict) -> list:
    before = deployment["spec"]["template"]
    replicas = deployment["spec"]["replicas"]
    try:
        allocatable, others = node_cpu(deployment["metadata"]["name"])
    except CannotSize as exc:
        return [f"Node capacity: unknown ({exc})."]
    old_cpu = others + replicas * pod_cpu_request(before)
    new_cpu = others + replicas * pod_cpu_request(after)
    old_percent = 100 * old_cpu / allocatable
    percent = 100 * new_cpu / allocatable
    fits = percent <= 100 - policy["sizing"]["cpu_node_headroom_percent"]

    node = get_items("nodes")[0]["status"]["allocatable"]
    node_memory = memory_bytes(node["memory"])
    old_memory = total_memory_limit(before, replicas)
    new_memory = total_memory_limit(after, replicas)
    return [
        (
            f"Node CPU reserved: {old_cpu}m -> {new_cpu}m of {allocatable}m "
            f"({old_percent:.0f}% -> {percent:.0f}%)."
        ),
        (
            f"Memory this service may use at most: {old_memory // MI}Mi -> "
            f"{new_memory // MI}Mi "
            f"({100 * new_memory / node_memory:.1f}% of the node)."
        ),
        "Scheduling risk: "
        + ("low, the new pods fit on the node." if fits else "HIGH, pods may not fit."),
        "Cost: no extra bill, the node size does not change.",
    ]


def recheck_text(policy: dict) -> str:
    """What really happens next. The time has one source: policy.yaml."""
    minutes = policy["approval"]["recheck_interval_seconds"] // 60
    return (
        "If the alert still fires, the receiver opens a new incident in "
        f"{minutes} to {2 * minutes} min."
    )


def describe_ignored(deployment: dict, consequence: str, policy: dict) -> tuple:
    ready, desired = ready_count(deployment)
    if ready == 0:
        risk = "Risk: the outage continues."
    elif ready < desired:
        risk = f"Risk: {ready} healthy replica(s) left; losing them is a full outage."
    else:
        risk = "Risk: the problem can come back and affect users."
    return (consequence, risk, f"No change is made. {recheck_text(policy)}")


# --- Building the recommendation ------------------------------------------


def plan_resources(deployment: dict, policy: dict, custom: str) -> dict:
    name = deployment["metadata"]["name"]
    container = only_container(deployment)
    field = pick_field(name)
    sizing = SIZERS[field](deployment, policy)
    group, resource = FIELD_GROUPS[field]
    parse = memory_bytes if field == "memory_limit" else cpu_millis
    if sizing.current != "not set":
        now, best = parse(sizing.current), parse(sizing.recommended)
        helps = best > now if field == "memory_limit" else best < now
        if not helps:
            raise CannotSize(
                f"current value {sizing.current} and suggested value "
                f"{sizing.recommended} do not explain the problem"
            )
    value = sizing.recommended
    if custom:
        value = check_custom_value(
            custom, field, sizing.minimum_safe, sizing.maximum_safe
        )
    after = copy.deepcopy(deployment["spec"]["template"])
    for item in after["spec"]["containers"]:
        if item["name"] == container["name"]:
            item.setdefault("resources", {}).setdefault(group, {})[resource] = value

    if field == "memory_limit":
        consequence = f"Pods keep being killed when they reach {sizing.current}."
    else:
        consequence = "The unscheduled pod stays Pending and serves no traffic."
    return {
        "after": after,
        "consequence": consequence,
        "action_values": {
            "container": container["name"], "field": field, "value": value,
        },
        "shown": {
            "current": sizing.current,
            "recommended": sizing.recommended,
            "minimum_safe": sizing.minimum_safe,
            "maximum_safe": sizing.maximum_safe,
            "formula": sizing.formula,
        },
        "extra": "The files in k8s/ are not updated: the next 'make shop-up' "
        "reverts this fix until the file is changed too.",
    }


def check_target(template: dict, target: int, policy: dict) -> None:
    """An old revision must respect the same bounds as a new value."""
    for field, (group, resource) in FIELD_GROUPS.items():
        parse = memory_bytes if field == "memory_limit" else cpu_millis
        low, high = (policy["bounds"][field][key] for key in ("min", "max"))
        for item in template["spec"]["containers"]:
            value = get_value(item, group, resource)
            if value and not parse(low) <= parse(value) <= parse(high):
                raise CannotSize(
                    f"revision {target} has {field.replace('_', ' ')} {value}, "
                    f"outside the policy bounds {low} to {high}"
                )


def plan_undo(deployment: dict, policy: dict, custom: str) -> dict:
    if custom:
        raise CustomValueError("a rollback has no custom value")
    current = current_revision(deployment)
    revisions = get_revisions(deployment)
    older = [number for number in revisions if number < current]
    if not older:
        raise CannotSize("there is no earlier revision to roll back to")
    target = max(older)
    after = revisions[target]
    check_target(after, target, policy)
    # Healthy pods that already run the target revision are kept as they are.
    label = "pod-template-hash"
    keep = sum(
        1
        for pod in get_items("pods", deployment["metadata"]["name"])
        if is_healthy(pod)
        and pod["metadata"]["labels"].get(label) == after["metadata"]["labels"][label]
    )
    return {
        "after": after,
        "keep": keep,
        "consequence": f"Revision {current} stays live with the reported problem.",
        "action_values": {"value": str(target)},
        "shown": {
            "current": f"revision {current}",
            "recommended": f"revision {target}",
            "formula": "the newest revision before the current one",
            "changes": template_changes(deployment["spec"]["template"], after),
        },
        "extra": f"Everything changed in revision {current} is reverted, wanted "
        f"changes too. Kubernetes does not record if revision {target} was healthy.",
    }


PLANNERS = {"set_resources": plan_resources, "rollout_undo": plan_undo}


def recommend(diagnosis: dict, policy: dict, custom: str = "") -> Recommendation:
    """Build a proposal from live data, or findings only when no fix is safe."""
    service, kind = diagnosis["service"], diagnosis["recommended_action_type"]
    findings = {
        "service": service,
        "severity": "unknown",
        "impact": "unknown",
        "symptom": diagnosis["symptom"],
        "root_cause": diagnosis["root_cause"],
        "confidence": diagnosis["confidence"],
        "evidence": tuple(
            f"[{item['tool']}] {item['fact']}" for item in diagnosis["evidence"]
        ),
    }

    def no_fix(reason: str) -> Recommendation:
        return Recommendation(**findings, no_fix_reason=reason)

    if kind == "none":
        return no_fix("No fault was found, so there is nothing to change.")
    try:
        # The service name came from the LLM, so it must exist in the cluster.
        deployment = get_deployment(service)
    except ToolError as exc:
        reason = diagnosis["escalation_reason"] or f"Service not usable: {exc}"
        return no_fix(reason)
    ready, desired = ready_count(deployment)
    findings["severity"] = classify(ready, desired)
    findings["impact"] = describe_impact(ready, desired)

    if kind == "escalate":
        return no_fix(diagnosis["escalation_reason"])
    if diagnosis["confidence"] not in policy["approval"]["executable_confidence"]:
        return no_fix("Confidence is too low to offer a fix.")
    if kind not in policy["allowed_actions"] or kind not in PLANNERS:
        return no_fix(f"The policy does not allow the action '{kind}'.")
    try:
        plan = PLANNERS[kind](deployment, policy, custom)
        capacity = describe_capacity(deployment, plan["after"], policy)
    except (CannotSize, ToolError) as exc:
        return no_fix(f"No safe fix could be calculated: {exc}")

    replaced = max(desired - plan.get("keep", 0), 0)
    action = Action(
        type=kind,
        namespace=NAMESPACE,
        kind="deployment",
        name=service,
        base_generation=deployment["metadata"]["generation"],
        **plan["action_values"],
    )
    return Recommendation(
        **findings,
        **plan["shown"],
        action=action,
        if_approved=(
            describe_restart(deployment, replaced),
            *capacity,
            plan["extra"],
        ),
        if_ignored=describe_ignored(deployment, plan["consequence"], policy),
        rollback_plan=(
            f"kubectl -n {NAMESPACE} rollout undo deployment/{service} "
            f"--to-revision={current_revision(deployment)}"
        ),
        blast_radius=(
            f"{replaced} of {desired} replicas of {NAMESPACE}/{service} replaced. "
            "No other service is changed."
        ),
    )
