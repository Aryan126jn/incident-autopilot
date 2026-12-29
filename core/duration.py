"""Say how long a problem has been happening, and how we know."""
from datetime import UTC, datetime

from core.live_state import is_healthy
from tools.access import planner_get_items as get_items
from tools.kube import ToolError


def failing_since(name: str) -> datetime | None:
    """Creation time of the oldest failing pod, or None if there is none."""
    try:
        pods = get_items("pods", name)
    except ToolError:
        return None
    created = [
        datetime.fromisoformat(pod["metadata"]["creationTimestamp"])
        for pod in pods
        if not is_healthy(pod) and not pod["metadata"].get("deletionTimestamp")
    ]
    return min(created, default=None)


def format_age(since: datetime, now: datetime) -> str:
    minutes = max(int((now - since).total_seconds() // 60), 0)
    if minutes < 1:
        return "less than 1 min"
    return f"{minutes} min" if minutes < 120 else f"{minutes // 60} h"


def how_long(name: str, alert_started: datetime | None = None) -> str:
    """Prefer the alert's start time. Without one, use the failing pod's age."""
    now = datetime.now(UTC)
    if alert_started:
        return f"{format_age(alert_started, now)} (since the alert started)"
    since = failing_since(name)
    if since is None:
        return "unknown (no failing pod to measure from)"
    age = format_age(since, now)
    prefix = "" if age.startswith("less") else "up to "
    return f"{prefix}{age} (age of the oldest failing pod)"
