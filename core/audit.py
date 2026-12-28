"""Append-only audit log: one JSON line per event, never any secret values."""
import json
import os
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path

AUDIT_FILE = Path(".state/audit.jsonl")
MAX_TEXT = 500

EVENTS = {
    "alert_received",
    "alert_resolved",
    "alert_ignored",
    "incident_opened",
    "tool_call",
    "diagnosis",
    "proposal",
    "approval",
    "policy_decision",
    "execution",
    "verification",
    "blocked",
    "incident_closed",
    "postmortem_written",
    "postmortem_failed",
}
ACTORS = {"agent", "human", "code"}
SECRET_NAME = re.compile(r"secret|token|password|credential|_key|apikey", re.IGNORECASE)


def new_incident_id() -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return f"inc-{stamp}-{secrets.token_hex(2)}"


def known_secrets() -> list:
    """Values of environment variables whose name looks like a secret."""
    return [
        value
        for name, value in os.environ.items()
        if SECRET_NAME.search(name) and len(value) >= 8
    ]


def clean(value, hidden: list, name: str = ""):
    """Remove secrets and shorten long text, at any depth."""
    if isinstance(value, dict):
        return {str(key): clean(item, hidden, str(key)) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [clean(item, hidden, name) for item in value]
    if not isinstance(value, str):
        return value
    if SECRET_NAME.search(name):
        return "[redacted]"
    for secret in hidden:
        value = value.replace(secret, "[redacted]")
    return value if len(value) <= MAX_TEXT else value[:MAX_TEXT] + "[truncated]"


class AuditLog:
    """Writes the events of one incident.

    A failed write raises an error on purpose: no record means no change.
    """

    def __init__(self, incident_id: str, path: Path = AUDIT_FILE):
        self.incident_id = incident_id
        self.path = path

    def record(self, event: str, actor: str, **details) -> None:
        if event not in EVENTS or actor not in ACTORS:
            raise ValueError(f"unknown audit event or actor: {event}, {actor}")
        entry = {
            "time": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "incident_id": self.incident_id,
            "event": event,
            "actor": actor,
            "details": clean(details, known_secrets()),
        }
        line = json.dumps(entry, default=str)
        self.path.parent.mkdir(exist_ok=True)
        with self.path.open("a") as file:
            file.write(line + "\n")
