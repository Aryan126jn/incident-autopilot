"""Read-only Kubernetes tools for the triage agent, limited to one namespace."""
import json
import re
import subprocess
from datetime import UTC, datetime, timedelta

import yaml

NAMESPACE = "shop"
SERVICE_LABEL = "app.kubernetes.io/name"
REVISION_KEY = "deployment.kubernetes.io/revision"

# Secret is deliberately absent, so it can never be read.
ALLOWED_KINDS = ["deployment", "replicaset", "pod", "service", "configmap"]
NAME_PATTERN = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")

MAX_CHARS = 2400
MAX_LINE = 200
MAX_EVENTS = 8
EVENT_MINUTES = 30
MAX_REVISIONS = 4
MAX_CHANGES = 8
LOG_HEAD = 8
LOG_TAIL = 12

DESCRIBE_SKIP_SECTIONS = {
    "Namespace", "Labels", "Annotations", "Volumes", "Tolerations",
    "Node-Selectors", "QoS Class", "Priority", "Service Account", "IPs",
    "IP Family Policy", "IP Families", "Session Affinity",
    "Internal Traffic Policy", "CreationTimestamp",
    "Events",  # get_events already returns these, without the repetition
}
DESCRIBE_SKIP_LINES = ("Container ID:", "Image ID:", "Mounts:", "/var/run/secrets")
YAML_SKIP_KEYS = {
    "creationTimestamp", "terminationMessagePath", "terminationMessagePolicy",
    "dnsPolicy", "schedulerName", "terminationGracePeriodSeconds",
    "progressDeadlineSeconds", "tolerations", "pod-template-hash",
}


class ToolError(Exception):
    """A problem the model should be told about in one short message."""


# --- Safety helpers -------------------------------------------------------


def check_name(name: str) -> str:
    if not isinstance(name, str) or not NAME_PATTERN.fullmatch(name):
        raise ToolError("invalid name: use lowercase letters, digits and '-' only")
    return name


def check_kind(kind: str) -> str:
    if kind not in ALLOWED_KINDS:
        raise ToolError(f"kind not allowed; use one of: {', '.join(ALLOWED_KINDS)}")
    return kind


def kubectl(*args: str) -> str:
    """Run one kubectl command in the pinned namespace and return its output."""
    command = ["kubectl", f"--namespace={NAMESPACE}", "--request-timeout=10s", *args]
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, timeout=15, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ToolError(f"kubectl did not run: {type(exc).__name__}") from exc
    if done.returncode != 0:
        raise ToolError(done.stderr.strip()[:300] or "kubectl failed")
    return done.stdout


def get_items(resource: str, service: str | None = None) -> list:
    args = ["get", resource, "-o", "json"]
    if service:
        args.append(f"--selector={SERVICE_LABEL}={check_name(service)}")
    return json.loads(kubectl(*args))["items"]


# --- Output helpers -------------------------------------------------------


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def age(timestamp: str | None) -> str:
    """Say how long ago something happened, so the model need not calculate it."""
    if not timestamp:
        return "unknown"
    passed = datetime.now(UTC) - datetime.fromisoformat(timestamp)
    minutes = int(passed.total_seconds() // 60)
    return f"{minutes}m ago" if minutes < 120 else f"{minutes // 60}h ago"


def join_resources(values: dict | None) -> str:
    return ", ".join(f"{key} {value}" for key, value in (values or {}).items()) or "none"


def shorten(text: str | None, limit: int = MAX_LINE) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit] + "[truncated]"


def cap_text(text: str) -> str:
    """Cut the middle out of long text, because both ends are usually useful."""
    if len(text) <= MAX_CHARS:
        return text
    half = MAX_CHARS // 2
    return f"{text[:half]}\n[truncated]\n{text[-half:]}"


def tidy(value):
    """Remove empty values and noisy default fields from a Kubernetes object."""
    if isinstance(value, dict):
        return {
            key: tidy(child)
            for key, child in value.items()
            if key not in YAML_SKIP_KEYS and child not in ({}, None)
        }
    if isinstance(value, list):
        return [tidy(child) for child in value]
    return value


def flatten(value, path: str = "") -> dict:
    """Turn nested data into {'path.to.field': value} so it is easy to compare."""
    if isinstance(value, dict):
        children = value.items()
    elif isinstance(value, list):
        children = enumerate(value)
    else:
        return {path: value}
    flat = {}
    for key, child in children:
        flat.update(flatten(child, f"{path}.{key}" if path else str(key)))
    return flat


# --- Tools ----------------------------------------------------------------


def summarise_pod(pod: dict) -> dict:
    status = pod["status"]
    containers = status.get("containerStatuses", [])
    ready = sum(1 for item in containers if item["ready"])
    summary = {
        "pod": pod["metadata"]["name"],
        "phase": status.get("phase"),
        "ready": f"{ready}/{len(pod['spec']['containers'])}",
        "restarts": sum(item["restartCount"] for item in containers),
        "created": age(pod["metadata"]["creationTimestamp"]),
    }
    if pod["metadata"].get("deletionTimestamp"):
        summary["terminating"] = True
    for item in containers:
        state, last_state = item.get("state", {}), item.get("lastState", {})
        waiting = state.get("waiting")
        if waiting:
            summary["waiting"] = {
                "reason": waiting.get("reason"),
                "message": shorten(waiting.get("message")),
            }
        ended = state.get("terminated") or last_state.get("terminated")
        if ended:
            summary["last_exit"] = {
                "reason": ended.get("reason"),
                "exit_code": ended.get("exitCode"),
                "when": age(ended.get("finishedAt")),
            }
    for condition in status.get("conditions", []):
        if condition["type"] == "PodScheduled" and condition["status"] == "False":
            summary["not_scheduled"] = shorten(condition.get("message"))
    return summary


def list_pods(service: str | None = None) -> dict:
    deployments = {}
    for item in get_items("deployments", service):
        ready = item["status"].get("readyReplicas", 0)
        deployments[item["metadata"]["name"]] = (
            f"{ready}/{item['spec']['replicas']} ready"
        )
    endpoints = {item["metadata"]["name"]: 0 for item in get_items("services", service)}
    for item in get_items("endpointslices"):
        name = item["metadata"].get("labels", {}).get("kubernetes.io/service-name")
        if name in endpoints:
            endpoints[name] += sum(
                1
                for endpoint in item.get("endpoints") or []
                if endpoint.get("conditions", {}).get("ready") is not False
            )
    pods = [summarise_pod(pod) for pod in get_items("pods", service)]
    return {
        "deployments": deployments,
        "service_ready_endpoints": endpoints,
        "pods": pods,
    }


def get_events(service: str | None = None) -> dict:
    if service:
        check_name(service)
    grouped, old = {}, 0
    live_pods = {pod["metadata"]["name"] for pod in get_items("pods")}
    cutoff = datetime.now(UTC) - timedelta(minutes=EVENT_MINUTES)
    for event in get_items("events"):
        name = event["involvedObject"].get("name", "")
        if event.get("type") == "Normal":
            continue
        if service and name != service and not name.startswith(f"{service}-"):
            continue
        series = event.get("series") or {}
        seen = (
            event.get("lastTimestamp")
            or series.get("lastObservedTime")
            or event.get("eventTime")
            or event["metadata"]["creationTimestamp"]
        )
        if datetime.fromisoformat(seen) < cutoff:
            old += 1
            continue
        count = event.get("count") or series.get("count") or 1
        message = shorten(event.get("message"))
        key = (name, event.get("reason"), message[:40])
        previous = grouped.get(key)
        if previous:
            count += previous["count"]
            if previous["last_seen"] > seen:
                seen, message = previous["last_seen"], previous["message"]
        grouped[key] = {
            "object": name,
            "reason": event.get("reason"),
            "count": count,
            "last_seen": seen,
            "message": message,
        }
        if event["involvedObject"].get("kind") == "Pod" and name not in live_pods:
            grouped[key]["note"] = "this pod no longer exists"
    warnings = sorted(grouped.values(), key=lambda e: e["last_seen"], reverse=True)
    for item in warnings:
        item["last_seen"] = age(item["last_seen"])
    result = {"warnings": warnings[:MAX_EVENTS], "older_warnings_hidden": old}
    if len(warnings) > MAX_EVENTS:
        result["note"] = f"[truncated] {len(warnings) - MAX_EVENTS} older not shown"
    return result


def get_logs(pod: str, previous: bool = False) -> dict:
    args = ["logs", check_name(pod), "--limit-bytes=1000000"]
    if previous:
        args.append("--previous")
    lines = [line[:MAX_LINE] for line in kubectl(*args).splitlines()]
    hidden = len(lines) - LOG_HEAD - LOG_TAIL
    if hidden > 0:
        marker = f"[truncated] {hidden} lines hidden"
        lines = [*lines[:LOG_HEAD], marker, *lines[-LOG_TAIL:]]
    return {
        "pod": pod,
        "now": now(),
        "previous_container": bool(previous),
        "logs": cap_text("\n".join(lines)) or "(no log lines)",
    }


def describe_resource(kind: str, name: str) -> dict:
    output = kubectl("describe", check_kind(kind), check_name(name))
    kept, skipping = [], False
    for line in output.splitlines():
        text = line.strip()
        if not text:
            continue
        indent = len(line) - len(line.lstrip())
        if indent == 0:
            skipping = text.split(":")[0] in DESCRIBE_SKIP_SECTIONS
        if skipping or text.startswith(DESCRIBE_SKIP_LINES):
            continue
        kept.append(" " * indent + re.sub(r"\s{2,}", "  ", text))
    return {"kind": kind, "name": name, "describe": cap_text("\n".join(kept))}


def get_metrics(service: str | None = None) -> dict:
    usage = {}
    for line in kubectl("top", "pods", "--no-headers").splitlines():
        name, cpu, memory = line.split()[:3]
        usage[name] = (cpu, memory)
    pods = []
    for pod in get_items("pods", service):
        name = pod["metadata"]["name"]
        cpu, memory = usage.get(name, ("no data", "no data"))
        resources = pod["spec"]["containers"][0].get("resources", {})
        pods.append(
            {
                "pod": name,
                "cpu_used": cpu,
                "memory_used": memory,
                "requests": join_resources(resources.get("requests")),
                "limits": join_resources(resources.get("limits")),
            }
        )
    return {"pods": pods}


def get_resource_yaml(kind: str, name: str) -> dict:
    output = kubectl("get", check_kind(kind), check_name(name), "-o", "json")
    resource = json.loads(output)
    trimmed = {
        "kind": resource["kind"],
        "name": resource["metadata"]["name"],
        "labels": resource["metadata"].get("labels"),
        "spec": resource.get("spec"),
        "data": resource.get("data"),
    }
    text = yaml.safe_dump(tidy(trimmed), sort_keys=False)
    return {"yaml": cap_text(text)}


def get_rollout_history(deployment: str) -> dict:
    check_name(deployment)
    owned = [
        item
        for item in get_items("replicasets")
        if any(
            owner["name"] == deployment
            for owner in item["metadata"].get("ownerReferences", [])
        )
    ]
    if not owned:
        raise ToolError(f"no rollout history for deployment '{deployment}'")
    owned.sort(key=lambda item: int(item["metadata"]["annotations"][REVISION_KEY]))

    revisions, before = [], None
    for item in owned:
        after = flatten(tidy(item["spec"]["template"]))
        entry = {
            "revision": int(item["metadata"]["annotations"][REVISION_KEY]),
            "created": age(item["metadata"]["creationTimestamp"]),
            "ready": f"{item['status'].get('readyReplicas', 0)}"
            f"/{item['spec']['replicas']}",
        }
        if before is not None:
            changed = [
                f"{path}: {shorten(str(before.get(path)), 80)}"
                f" -> {shorten(str(after.get(path)), 80)}"
                for path in sorted(before.keys() | after.keys())
                if before.get(path) != after.get(path)
            ]
            entry["changed_from_previous"] = changed[:MAX_CHANGES]
            if len(changed) > MAX_CHANGES:
                entry["note"] = f"[truncated] {len(changed) - MAX_CHANGES} more"
        revisions.append(entry)
        before = after
    return {
        "deployment": deployment,
        "current_revision": revisions[-1]["revision"],
        "revisions": revisions[-MAX_REVISIONS:],
    }