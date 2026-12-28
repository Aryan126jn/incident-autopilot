"""Blameless postmortems from the audit log. Plain code only, no LLM."""
import html
import json
import os
import re
import tempfile
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from bot.message import hide_private
from core.audit import AUDIT_FILE, EVENTS, known_secrets

INCIDENT_ID = re.compile(r"inc-\d{8}-\d{6}-[0-9a-f]{4}")
FAULT_START = "inject"  # the harness log entry that marks a new fault
# Alerts took 72-83s in our tests. Five minutes leaves room for a slow one
# without reaching back to an older fault.
FAULT_WINDOW = timedelta(minutes=5)
HARNESS = "test harness fault injection time"
GIVEN = "given on the command line"
OWNER = "to be assigned by a human"
HIDDEN = "[hidden]"

# --- Outcomes: title and what happened ------------------------------------

OUTCOMES = {
    "resolved": (
        "Fixed and verified",
        "The approved change was applied and the service recovered.",
    ),
    "not recovered": (
        "Fix applied, recovery not confirmed",
        "The approved change was applied, but the recovery check did not pass.",
    ),
    "failed": (
        "Change failed",
        "The approved change failed. The cluster needs a manual check.",
    ),
    "rejected": (
        "Proposed fix rejected",
        "The proposed change was rejected, so Autopilot changed nothing.",
    ),
    "not approved": (
        "Proposed fix not approved",
        "The proposed change was not approved, so Autopilot changed nothing.",
    ),
    "expired": (
        "Approval request expired",
        "No decision was made in time, so Autopilot changed nothing.",
    ),
    "escalated": (
        "Escalated to a person",
        "Autopilot had no safe fix to offer. It changed nothing and handed over.",
    ),
    "resolved by itself": (
        "Resolved without a change by Autopilot",
        "The alert ended before a decision, so Autopilot changed nothing.",
    ),
    "no fault": (
        "No fault found",
        "The investigation found no fault, so Autopilot changed nothing.",
    ),
    "blocked": (
        "Fix blocked by a safety check",
        "A safety check stopped the change before it was applied.",
    ),
    "not delivered": (
        "Notification not delivered",
        "The notification could not be delivered, so no decision was possible.",
    ),
    "stopped": (
        "Autopilot was stopped",
        "Autopilot was stopped before the incident was finished.",
    ),
    "interrupted": (
        "Autopilot was interrupted",
        "Autopilot was interrupted before the incident was finished.",
    ),
    "error": (
        "Autopilot error",
        "Autopilot hit an unexpected problem. The cluster needs a manual check.",
    ),
    "unverified": (
        "Closed as fixed, verification record missing",
        "The incident was closed as fixed, but no passed check is in the log.",
    ),
    "other": (
        "Closed with an unrecognised outcome",
        "The log holds an outcome that this report does not know.",
    ),
    "open": (
        "Still open or incomplete record",
        "The log has no closing event for this incident.",
    ),
}

DECISIONS = {
    "approved": "The approver approved the change",
    "rejected": "The approver rejected the change",
    "expired": "The approval request expired without a decision",
    "resolved by itself": "The alert ended before a decision was made",
    "stopped": "Autopilot was stopped while waiting for a decision",
}


class NoReportError(ValueError):
    """The log holds nothing to report for this incident."""


# --- Making text safe -----------------------------------------------------

VALUE = r"""["']?\s*[=:]\s*(?:"[^"]*"|'[^']*'|\S+)"""
SECRET_WORD = r"(?:password|passwd|secret|token|credential|api[_-]?key)"
PRIVATE = [
    (re.compile(r"://[^\s/@]+@"), "://[hidden]@"),
    (re.compile(r"telegram:-?\d+", re.IGNORECASE), HIDDEN),
    (re.compile(r"\d{6,}:[\w-]{30,}"), HIDDEN),
    (re.compile(r"\b(?:gsk_|AIza|ghp_|github_pat_)[\w-]{10,}"), HIDDEN),
    (re.compile(r"\b[0-9a-fA-F]{32,}\b"), HIDDEN),
    (
        re.compile(rf"\b([\w.-]*{SECRET_WORD}[\w.-]*){VALUE}", re.IGNORECASE),
        r"\1=[hidden]",
    ),
    (re.compile(rf"\b([A-Z][A-Z0-9]*_[A-Z0-9_]+){VALUE}"), r"\1=[hidden]"),
    (re.compile(r"\b([A-Z][A-Z0-9]{2,})=\S+"), r"\1=[hidden]"),
]
MARKDOWN = re.compile(r"([\\`*_\[\]|#~])")


def scrub(text: str) -> str:
    """Remove secrets, ids of people and values of settings."""
    secrets = known_secrets()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if len(chat_id) >= 5:
        secrets.append(chat_id)
    for secret in secrets:
        text = text.replace(secret, HIDDEN)
    for pattern, replacement in PRIVATE:
        text = pattern.sub(replacement, text)
    return hide_private(text)


def safe_text(value, limit: int = 300) -> str:
    """One scrubbed, shortened line that cannot act as Markdown or HTML."""
    text = "".join(c if c.isprintable() else " " for c in str(value)[:2000])
    text = scrub(" ".join(text.split()))
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    text = MARKDOWN.sub(r"\\\1", html.escape(text, quote=False))
    # Written this way, web addresses and @names do not become links.
    text = text.replace("://", "&#58;//").replace("www.", "www&#46;")
    return text.replace("@", "&#64;")


# --- Reading the log ------------------------------------------------------


@dataclass(frozen=True)
class Event:
    time: datetime
    name: str
    details: dict


@dataclass
class Incident:
    incident_id: str
    events: list
    skipped: int = 0  # log lines that could not be used

    def all(self, name: str, result: str = "") -> list:
        return [
            event
            for event in self.events
            if event.name == name
            and (not result or event.details.get("result") == result)
        ]

    def first(self, name: str, result: str = "") -> Event | None:
        return next(iter(self.all(name, result)), None)

    def last(self, name: str, result: str = "") -> Event | None:
        return next(iter(reversed(self.all(name, result))), None)


def field(event: Event | None, key: str) -> str:
    """A text from an event, or an empty text if it is missing."""
    value = event.details.get(key) if event else ""
    return value if isinstance(value, str) else ""


def group(event: Event | None, key: str) -> dict:
    """A nested group from an event, or an empty one if it is missing."""
    value = event.details.get(key) if event else {}
    return value if isinstance(value, dict) else {}


def parse_time(value) -> datetime | None:
    """Return UTC, or None. A time without a zone is not guessed."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
        return moment.astimezone(UTC) if moment.tzinfo else None
    except (ValueError, OverflowError):
        return None


def read_rows(path: Path) -> tuple:
    """Return the readable rows of a JSON-lines file and the number of bad ones."""
    rows, bad = [], 0
    if not path.exists():
        return rows, bad
    for line in path.read_text(encoding="utf-8", errors="replace").split("\n"):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            row = None
        if isinstance(row, dict):
            rows.append(row)
        else:
            bad += 1
    return rows, bad


def is_incident_id(value) -> bool:
    return isinstance(value, str) and bool(INCIDENT_ID.fullmatch(value))


def list_incidents(path: Path) -> list:
    """Every valid incident id in the log, oldest first."""
    rows, _ = read_rows(path)
    return sorted(
        {row["incident_id"] for row in rows if is_incident_id(row.get("incident_id"))}
    )


def load_incident(incident_id: str, path: Path) -> Incident:
    rows, skipped = read_rows(path)
    events = []
    for row in rows:
        if row.get("incident_id") != incident_id:
            continue
        moment, name = parse_time(row.get("time")), row.get("event")
        details = row.get("details", {})
        known = isinstance(name, str) and name in EVENTS
        if moment and known and isinstance(details, dict):
            events.append(Event(moment, name, details))
        else:
            skipped += 1
    events.sort(key=lambda event: event.time)
    return Incident(incident_id, events, skipped)


def find_service(incident: Incident) -> str:
    for name in ("alert_received", "incident_opened", "proposal"):
        service = field(incident.first(name), "service")
        if service:
            return service
    return str(group(incident.last("diagnosis"), "diagnosis").get("service", ""))


def find_outcome(incident: Incident) -> str:
    closed = incident.last("incident_closed")
    if closed is None:
        return "open"
    outcome = field(closed, "outcome")
    if outcome == "resolved" and not incident.first("verification", "passed"):
        return "unverified"
    return outcome if outcome in OUTCOMES else "other"


# --- Time -----------------------------------------------------------------


@dataclass(frozen=True)
class Times:
    impact: datetime | None  # when the fault began, if that is known
    source: str  # where the impact time comes from
    detected: datetime | None  # alert firing, or a start by hand
    proposed: datetime | None
    decided: datetime | None
    approved: datetime | None
    healthy: datetime | None
    verified: datetime | None
    alert_end: datetime | None


def find_fault_start(path: Path, service: str, detected) -> datetime | None:
    """The newest harness entry before the alert, if it started a fault.

    Only the time is used. The harness must never tell us the cause.
    """
    if detected is None or not service:
        return None
    earlier = []
    for row in read_rows(path)[0]:
        moment = parse_time(row.get("at"))
        if row.get("service") != service or moment is None:
            continue
        if timedelta(0) <= detected - moment <= FAULT_WINDOW:
            earlier.append((moment, row.get("event")))
    if not earlier:
        return None
    moment, event = max(earlier, key=lambda item: item[0])
    return moment if event == FAULT_START else None


def find_detection(incident: Incident) -> datetime | None:
    starts = [
        parse_time(event.details.get("starts_at"))
        for event in incident.all("alert_received")
    ]
    starts = [moment for moment in starts if moment]
    if starts:
        return min(starts)
    opened = incident.first("incident_opened")
    return opened.time if opened else None


def find_healthy(check: Event | None) -> datetime | None:
    """The check notes how long it ran and when the service became healthy."""
    if check is None:
        return None
    healthy = check.details.get("seconds_to_healthy")
    total = check.details.get("seconds_total")
    if not isinstance(healthy, int | float) or not isinstance(total, int | float):
        return None
    if not 0 <= healthy <= total:
        return None
    return check.time - timedelta(seconds=total - healthy)


def find_alert_end(incident: Incident, detected) -> datetime | None:
    """When the last alert ended, if every received alert did end."""
    received = {field(e, "alertname") for e in incident.all("alert_received")}
    ended = {}
    for event in incident.all("alert_resolved"):
        moment = parse_time(event.details.get("ends_at"))
        if moment and detected and moment >= detected:
            name = field(event, "alertname")
            ended[name] = max(moment, ended.get(name, moment))
    if not received or not received <= set(ended):
        return None
    return max(ended.values())


def find_times(incident: Incident, impact: datetime | None, source: str) -> Times:
    detected = find_detection(incident)
    if impact and detected and impact > detected:
        impact = None  # a fault cannot start after its own alert
    decisions = incident.all("approval", "approved")
    decisions += incident.all("approval", "rejected")
    proposal = incident.first("proposal")
    approval = incident.first("approval", "approved")
    check = incident.last("verification", "passed")
    return Times(
        impact=impact,
        source=source if impact else "",
        detected=detected,
        proposed=proposal.time if proposal else None,
        decided=min((e.time for e in decisions), default=None),
        approved=approval.time if approval else None,
        healthy=find_healthy(check),
        verified=check.time if check else None,
        alert_end=find_alert_end(incident, detected),
    )


def seconds(start: datetime | None, end: datetime | None) -> float | None:
    """Time between two moments. Never negative and never guessed."""
    if start is None or end is None or end < start:
        return None
    return (end - start).total_seconds()


def show_seconds(value: float) -> str:
    whole = round(value)
    if whole < 120:
        return f"{whole}s"
    return f"{whole}s ({whole // 60}m {whole % 60}s)"


def gap(start, end, missing: str = "not recorded") -> str:
    """The time between two moments as text, or why it is not known."""
    if end is None:
        return missing
    if start is None:
        return "unknown"
    value = seconds(start, end)
    return "unknown (clock mismatch)" if value is None else show_seconds(value)


def metric_rows(t: Times, offered: bool) -> list:
    """Without an offered fix, the decision and fix stages do not apply."""
    missing = "not recorded" if offered else "not applicable"
    return [
        ("Detection (MTTD)", "fault start to detection", gap(t.impact, t.detected)),
        ("Diagnosis", "detection to proposal", gap(t.detected, t.proposed)),
        (
            "Human decision",
            "proposal to decision",
            gap(t.proposed, t.decided, missing),
        ),
        ("Fix", "approval to healthy", gap(t.approved, t.healthy, missing)),
        ("Stability check", "healthy to verified", gap(t.healthy, t.verified, missing)),
        (
            "**Detection to recovery**",
            "detection to verified",
            gap(t.detected, t.verified),
        ),
        (
            "**Total (MTTR, recover)**",
            "fault start to verified",
            gap(t.impact, t.verified),
        ),
        ("Alert duration", "alert firing to alert end", gap(t.detected, t.alert_end)),
    ]


# --- Timeline -------------------------------------------------------------


def describe_change(proposal: Event | None, action: dict) -> str:
    if not action:
        return ""
    kind, name = str(action.get("type") or "change"), str(action.get("name") or "")
    current, target = field(proposal, "current"), field(proposal, "recommended")
    if kind == "rollout_undo":
        detail = f" (now: {current}, target: {target})" if current and target else ""
        return f"roll back the {name} deployment{detail}"
    setting = str(action.get("field") or "").replace("_", " ")
    setting = setting.replace("cpu", "CPU")
    if setting and action.get("value"):
        return f"change the {setting} of {name} from {current} to {action['value']}"
    return f"apply {kind} to {name}"


def final_change(incident: Incident) -> str:
    """The approved change, or the newest proposed one."""
    proposal = incident.last("proposal")
    approved = group(incident.first("approval", "approved"), "action")
    return describe_change(proposal, approved or group(proposal, "action"))


def describe_calls(calls: list) -> str:
    names = Counter(field(call, "tool") or "unknown tool" for call in calls)
    listed = ", ".join(f"{n} x{c}" if c > 1 else n for n, c in names.items())
    failed = sum(bool(call.details.get("failed")) for call in calls)
    noun = "call" if len(calls) == 1 else "calls"
    text = f"Investigation: {len(calls)} read-only tool {noun} ({listed})"
    return f"{text}, {failed} failed" if failed else text


def describe_event(event: Event) -> str:
    """One timeline line, or an empty text for events shown another way."""
    result = field(event, "result")
    if event.name == "diagnosis":
        confidence = group(event, "diagnosis").get("confidence", "unknown")
        status = field(event, "status") or "unknown"
        return f"Diagnosis {status} (confidence: {confidence})"
    if event.name == "proposal":
        change = describe_change(event, group(event, "action"))
        return f"Autopilot proposed to {change}" if change else "No fix was offered"
    if event.name == "approval":
        return DECISIONS.get(result, "A decision was recorded")
    if event.name == "policy_decision":
        allowed = event.details.get("allowed") is True
        return "Policy check: allowed" if allowed else "Policy check: refused"
    if event.name == "execution":
        names = {"applied": "Change applied", "failed": "Change failed"}
        return names.get(result, "")
    if event.name == "verification":
        passed = result == "passed"
        return "Recovery verified" if passed else "Recovery check failed"
    if event.name == "blocked":
        return f"Blocked: {field(event, 'reason') or 'no reason recorded'}"
    if event.name == "incident_closed":
        return f"Incident closed: {field(event, 'outcome') or 'unknown'}"
    return ""


def alert_lines(incident: Incident, detected: datetime | None) -> list:
    lines = []
    for event in incident.all("alert_received"):
        name = field(event, "alertname")
        start = parse_time(event.details.get("starts_at"))
        if start:
            lines.append((start, f"Alert {name} started firing"))
        lines.append((event.time, f"Autopilot received alert {name}"))
    for event in incident.all("alert_resolved"):
        name = field(event, "alertname")
        end = parse_time(event.details.get("ends_at"))
        if end and detected and end >= detected:
            lines.append((end, f"Alert {name} ended"))
        else:
            lines.append((event.time, f"Notice received that alert {name} ended"))
    ignored = {}
    for event in incident.all("alert_ignored"):
        ignored.setdefault(field(event, "reason"), []).append(event.time)
    for reason, moments in ignored.items():
        lines.append((moments[0], f"Alert ignored {len(moments)}x: {reason}"))
    return lines


def build_timeline(incident: Incident, times: Times) -> list:
    """Every line as (time, text), oldest first."""
    lines = alert_lines(incident, times.detected)
    if times.impact:
        lines.append((times.impact, f"Impact started ({times.source})"))
    if not incident.all("alert_received") and incident.first("incident_opened"):
        opened = incident.first("incident_opened")
        lines.append((opened.time, "Investigation started by hand, without an alert"))
    calls = incident.all("tool_call")
    if calls:
        lines.append((calls[0].time, describe_calls(calls)))
    if times.healthy:
        lines.append((times.healthy, "Service healthy again"))
    for event in incident.events:
        text = describe_event(event)
        if text:
            lines.append((event.time, text))
    return sorted(lines, key=lambda line: line[0])


# --- Conclusions from fixed rules -----------------------------------------

PREVENT = {
    "resources": (
        "P2",
        "Review the memory and CPU settings against measured peak use",
    ),
    "configuration": (
        "P1",
        "Check in CI that every setting a workload refers to exists and matches",
    ),
    "release": ("P1", "Test each release before the rollout replaces healthy pods"),
    "application": ("P2", "Add a test that reproduces this application error"),
    "dependency": ("P2", "Handle a failing dependency without failing the service"),
    "infrastructure": ("P2", "Review the capacity and health of the platform"),
}
PREVENT_OTHER = ("P2", "Add a check that catches this root cause before a deploy")
FOLLOW_UP = {
    "not recovered": ("P0", "Check the service now and repair it by hand"),
    "failed": ("P0", "Check the service now and repair it by hand"),
    "error": ("P0", "Check the service now and find out why Autopilot failed"),
    "unverified": ("P0", "Check that the service is healthy"),
    "open": ("P0", "Check the service and finish the incident"),
    "escalated": (
        "P1",
        "Confirm the service is healthy and record how it was repaired",
    ),
    "rejected": ("P2", "Record why the proposed fix was not suitable"),
    "not approved": ("P2", "Record why the proposed fix was not suitable"),
    "expired": ("P1", "Decide who is alerted when an approval gets no answer"),
    "blocked": ("P1", "Review why the safety check stopped the change"),
    "not delivered": ("P1", "Add a second way to deliver notifications"),
}


def action_items(incident: Incident, times: Times, outcome: str) -> list:
    """Rows of (type, priority, action). Templates only, never invented."""
    items = []
    if outcome in FOLLOW_UP:
        items.append(("Mitigate", *FOLLOW_UP[outcome]))
    if incident.first("execution", "applied"):
        text = (
            "Persist the change in source control, or the next deploy undoes it "
            "(configuration drift)"
        )
        items.append(("Prevent", "P1", text))
    diagnosis = group(incident.last("diagnosis"), "diagnosis")
    if diagnosis.get("fault_found") is True:
        category = str(diagnosis.get("root_cause_category", ""))
        items.append(("Prevent", *PREVENT.get(category, PREVENT_OTHER)))
    slow = seconds(times.impact, times.detected)
    if slow is not None and slow > 60:
        text = (
            f"Review the alert wait time: detection took {show_seconds(slow)}. "
            "Shorter waits can cause false alarms"
        )
        items.append(("Detect", "P3", text))
    return items


def went_well(incident: Incident, times: Times) -> list:
    lines = []
    if incident.all("alert_received"):
        lines.append("An alert detected the problem, not a user report.")
    diagnosis_time = seconds(times.detected, times.proposed)
    if diagnosis_time is not None and incident.all("tool_call"):
        lines.append(
            f"A diagnosis with evidence was ready {show_seconds(diagnosis_time)} "
            "after detection, using read-only tools."
        )
    if incident.first("verification", "passed"):
        lines.append("The change was approved, policy checked and then verified.")
    if not incident.all("execution"):
        lines.append("Without an approved safe fix, the cluster was left unchanged.")
    return lines


def went_wrong(incident: Incident, times: Times, outcome: str) -> list:
    lines = []
    if outcome == "escalated":
        lines.append("No safe automatic fix was available, so a person had to act.")
    elif outcome not in ("resolved", "no fault", "resolved by itself"):
        lines.append(OUTCOMES[outcome][1])
    detection = seconds(times.impact, times.detected)
    diagnosis = seconds(times.detected, times.proposed)
    if detection is not None and diagnosis is not None and detection > diagnosis:
        lines.append(
            f"Detection ({show_seconds(detection)}) took longer than the "
            f"diagnosis ({show_seconds(diagnosis)})."
        )
    if any(call.details.get("failed") for call in incident.all("tool_call")):
        lines.append("At least one investigation tool call failed.")
    if incident.first("execution", "applied"):
        lines.append("The fix exists only in the cluster, not in source control.")
    return lines


def got_lucky(incident: Incident, times: Times) -> list:
    lines = []
    impact = field(incident.last("proposal"), "impact")
    match = re.match(r"(\d+) of (\d+) replicas can serve", impact)
    if match and 0 < int(match[1]) < int(match[2]):
        lines.append("At least one replica kept working, so capacity was only reduced.")
    wait = seconds(times.proposed, times.approved)
    if wait is not None and wait < 60:
        lines.append(
            f"An approver was available at once ({show_seconds(wait)}). "
            "At another time this wait could be much longer."
        )
    return lines


CHANGE_WORDS = re.compile(
    r"new replica ?set|rolled out|new revision|recent(?:ly)? "
    r"(?:rollout|change|update|deploy)|was (?:changed|updated)",
    re.IGNORECASE,
)


def evidence(incident: Incident) -> list:
    items = group(incident.last("diagnosis"), "diagnosis").get("evidence")
    if not isinstance(items, list):
        return []
    return [
        (str(item.get("fact", "")), str(item.get("tool", "")))
        for item in items
        if isinstance(item, dict)
    ]


# --- Writing the document -------------------------------------------------


def bullets(lines: list) -> list:
    return [f"- {safe_text(line)}" for line in lines] or ["- Nothing recorded."]


def clock(moment: datetime | None) -> str:
    return f"{moment:%Y-%m-%d %H:%M:%S} UTC" if moment else "unknown"


def head_section(incident: Incident, times: Times, outcome: str) -> list:
    service = safe_text(find_service(incident) or "unknown service", 63)
    title, story = OUTCOMES[outcome]
    severity = field(incident.last("proposal"), "severity") or "unknown"
    cause = group(incident.last("diagnosis"), "diagnosis").get("root_cause")
    how = "an alert fired" if incident.all("alert_received") else "a check was started"
    summary = f"At {clock(times.detected)}, {how} for {service}."
    if cause:
        summary += f" Diagnosis: {safe_text(cause)}"
    return [
        f"# Postmortem: {service} ({incident.incident_id})",
        "",
        "This report is blameless: it looks at systems and process, not at people.",
        "",
        f"- **Outcome:** {title}",
        f"- **Severity:** {safe_text(severity, 20)}",
        "",
        "## Summary",
        "",
        f"{summary} {story}",
    ]


def impact_section(incident: Incident, times: Times) -> list:
    impact = field(incident.last("proposal"), "impact") or "not recorded"
    source = f" (source: {times.source})" if times.source else ""
    names = sorted({field(e, "alertname") for e in incident.all("alert_received")})
    detection = f"Alert: {', '.join(names)}" if names else "Started by hand, no alert"
    return [
        "",
        "## Impact",
        "",
        f"- {safe_text(impact)}",
        f"- Impact start: {clock(times.impact)}{source}",
        "- Failed user requests were not measured.",
        "",
        "## Detection",
        "",
        f"- {safe_text(detection)}",
        f"- Detected at: {clock(times.detected)}",
    ]


def metrics_section(incident: Incident, times: Times) -> list:
    offered = any(group(e, "action") for e in incident.all("proposal"))
    rows = metric_rows(times, offered)
    return [
        "",
        "## Metrics",
        "",
        "| Stage | Measured from and to | Time |",
        "|---|---|---|",
        *(f"| {name} | {span} | {value} |" for name, span, value in rows),
        "",
        (
            "MTTR means time to *recover* here, and it ends when recovery is "
            "verified. These are single measurements of one incident, not averages. "
            "Times are rounded, so a sum can differ by a second or two."
        ),
    ]


def timeline_section(incident: Incident, times: Times) -> list:
    lines = build_timeline(incident, times)
    one_day = len({moment.date() for moment, _ in lines}) == 1
    style = "%H:%M:%S" if one_day else "%Y-%m-%d %H:%M:%S"
    day = f", {lines[0][0]:%Y-%m-%d}" if one_day else ""
    return [
        "",
        f"## Timeline (UTC{day})",
        "",
        "| Time | Event |",
        "|---|---|",
        *(f"| {moment:{style}} | {safe_text(text)} |" for moment, text in lines),
    ]


def cause_section(incident: Incident) -> list:
    diagnosis = group(incident.last("diagnosis"), "diagnosis")
    cause = diagnosis.get("root_cause") or "not determined"
    category = diagnosis.get("root_cause_category") or "unknown"
    confidence = diagnosis.get("confidence") or "unknown"
    changes = [fact for fact, _ in evidence(incident) if CHANGE_WORDS.search(fact)]
    trigger = ["Not determined by the investigation."]
    if changes:
        trigger = [
            (
                "The evidence mentions a recent change. This was observed, it is "
                "not proven to be the trigger:"
            ),
            "",
            *bullets(changes),
        ]
    return [
        "",
        "## Root cause",
        "",
        safe_text(cause, 500),
        "",
        (
            f"Category: {safe_text(category, 40)}. Confidence: "
            f"{safe_text(confidence, 20)}. Diagnosed by the AI agent, so a person "
            "should confirm it."
        ),
        "",
        "## Trigger",
        "",
        *trigger,
    ]


def resolution_section(incident: Incident, times: Times, outcome: str) -> list:
    lines = [OUTCOMES[outcome][1]]
    change = final_change(incident)
    if change:
        applied = incident.first("execution", "applied")
        lines.append(f"{'Applied' if applied else 'Proposed'}: {change}")
    proposal = incident.last("proposal")
    for label, key in (("How", "formula"), ("Why no fix", "no_fix_reason")):
        if field(proposal, key):
            lines.append(f"{label}: {field(proposal, key)}")
    if times.alert_end:
        lines.append(f"The alert ended at {clock(times.alert_end)}.")
    if outcome == "escalated":
        lines.append("The log does not record how the service was repaired.")
    return ["", "## Resolution", "", *bullets(lines)]


def follow_up_section(incident: Incident, times: Times, outcome: str) -> list:
    items = action_items(incident, times, outcome)
    table = ["No action items follow from the fixed rules."]
    if items:
        table = [
            "| Type | Priority | Action | Owner |",
            "|---|---|---|---|",
            *(f"| {k} | {p} | {safe_text(text)} | {OWNER} |" for k, p, text in items),
        ]
    return [
        "",
        "## Action items",
        "",
        *table,
        "",
        "## Lessons learned",
        "",
        "**What went well**",
        "",
        *bullets(went_well(incident, times)),
        "",
        "**What went wrong**",
        "",
        *bullets(went_wrong(incident, times, outcome)),
        "",
        "**Where we got lucky**",
        "",
        *bullets(got_lucky(incident, times)),
    ]


def data_section(incident: Incident) -> list:
    facts = [f"{fact} (from {tool})" for fact, tool in evidence(incident)]
    lines = ["", "## Supporting data", "", *bullets(facts)]
    if incident.skipped:
        lines += ["", f"Log lines that could not be used: {incident.skipped}."]
    return lines


def render(incident: Incident, times: Times) -> str:
    """The same input always gives the same text."""
    outcome = find_outcome(incident)
    lines = [
        *head_section(incident, times, outcome),
        *impact_section(incident, times),
        *metrics_section(incident, times),
        *timeline_section(incident, times),
        *cause_section(incident),
        *resolution_section(incident, times, outcome),
        *follow_up_section(incident, times, outcome),
        *data_section(incident),
    ]
    return "\n".join(lines) + "\n"


def write_atomically(path: Path, text: str) -> None:
    """Write a temporary file, then swap it in, so no half file is ever seen."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False
    ) as file:
        temporary = Path(file.name)
        file.write(text)
    try:
        temporary.replace(path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise


def write_postmortem(
    incident_id: str,
    audit_path: Path = AUDIT_FILE,
    out_dir: Path | None = None,
    impact_start: datetime | None = None,
) -> Path:
    """Write one postmortem and return its path."""
    if not is_incident_id(incident_id):
        raise ValueError("not a valid incident id")
    incident = load_incident(incident_id, audit_path)
    if not incident.events:
        raise NoReportError("the audit log has no events for it")
    if not (incident.all("proposal") or incident.all("diagnosis")):
        raise NoReportError("it never reached a diagnosis")

    source = GIVEN if impact_start else HARNESS
    if impact_start is None:
        impact_start = find_fault_start(
            audit_path.parent / "chaos-log.jsonl",
            find_service(incident),
            find_detection(incident),
        )
    body = render(incident, find_times(incident, impact_start, source))
    header = f"<!-- Generated by scribe.py at {clock(datetime.now(UTC))} -->\n"
    path = (out_dir or audit_path.parent / "postmortems") / f"{incident_id}.md"
    write_atomically(path, header + body)
    return path
