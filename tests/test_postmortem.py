"""The Scribe against real, odd and hostile logs. No cluster, LLM or network."""
import copy
import json
import re
import sys

import pytest

import scribe
from core.postmortem import (
    FAULT_START,
    OUTCOMES,
    NoReportError,
    parse_time,
    write_postmortem,
)

ID = "inc-20261228-072109-f698"
FAULT = "2026-12-28T07:19:42+00:00"
ACTION = {
    "type": "set_resources",
    "namespace": "shop",
    "kind": "deployment",
    "name": "cart",
    "container": "cart",
    "field": "memory_limit",
    "value": "112Mi",
}
DIAGNOSIS = {
    "confidence": "high",
    "evidence": [
        {"fact": "Pod cart-1 was OOMKilled", "tool": "list_pods"},
        {"fact": "A new replica set has 1/1 pods", "tool": "describe_resource"},
    ],
    "fault_found": True,
    "root_cause": "The memory limit (40Mi) is too low.",
    "root_cause_category": "resources",
    "service": "cart",
}


def row(clock: str, event: str, **details) -> dict:
    return {
        "time": f"2026-12-28T{clock}+00:00",
        "incident_id": ID,
        "event": event,
        "actor": "code",
        "details": details,
    }


# Real audit lines of Phase 6, shortened. The approver id is made up.
START = [
    row(
        "07:21:09.142",
        "alert_received",
        alertname="ShopServiceDegraded",
        service="cart",
        starts_at="2026-12-28T07:20:59.136000+00:00",
    ),
    row("07:21:09.216", "incident_opened", service="cart", symptom="fewer replicas"),
    row("07:21:09.969", "tool_call", tool="list_pods", failed=False),
    row("07:21:10.693", "tool_call", tool="get_metrics", failed=False),
    row("07:21:11.601", "tool_call", tool="describe_resource", failed=False),
    row("07:21:12.369", "tool_call", tool="get_events", failed=False),
    row("07:21:18.538", "diagnosis", status="completed", diagnosis=DIAGNOSIS),
]
PROPOSAL = {
    "service": "cart",
    "severity": "SEV2",
    "impact": "1 of 2 replicas can serve users: less capacity",
    "action": ACTION,
    "no_fix_reason": "",
    "current": "40Mi",
    "recommended": "112Mi",
    "formula": "highest use (69Mi) + 50% margin",
}
FIXED = [
    *START,
    row("07:21:19.789", "proposal", **PROPOSAL),
    row(
        "07:21:29.020",
        "approval",
        result="approved",
        by="telegram:111222333",
        action=ACTION,
    ),
    row("07:21:30.138", "policy_decision", allowed=True, reasons=[]),
    row("07:21:30.293", "execution", result="started"),
    row("07:21:30.398", "execution", result="applied"),
    row("07:21:39.143", "alert_ignored", reason="an incident is already open"),
    row(
        "07:22:09.143",
        "alert_resolved",
        alertname="ShopServiceDegraded",
        ends_at="2026-12-28T07:21:59.136000+00:00",
    ),
    row(
        "07:22:27.010",
        "verification",
        result="passed",
        seconds_to_healthy=22.2,
        seconds_total=56.2,
    ),
    row("07:22:28.235", "incident_closed", outcome="resolved"),
]
NO_FIX = PROPOSAL | {"action": None, "no_fix_reason": "A person must edit it."}
ESCALATED = [
    *START,
    row("07:21:19.789", "proposal", **NO_FIX),
    row("07:21:20.000", "incident_closed", outcome="escalated"),
    row(
        "07:24:00.000",
        "alert_resolved",
        alertname="ShopServiceDegraded",
        ends_at="2026-12-28T07:23:14.136000+00:00",
    ),
]


@pytest.fixture
def make(tmp_path):
    """Write a log, run the Scribe, and return the text below the header line."""

    def run(rows, impact=None, extra="", harness=()) -> str:
        path = tmp_path / "audit.jsonl"
        path.write_text("\n".join(json.dumps(item) for item in rows) + "\n" + extra)
        lines = "\n".join(json.dumps(item) for item in harness)
        (tmp_path / "chaos-log.jsonl").write_text(lines)
        written = write_postmortem(ID, path, impact_start=parse_time(impact))
        assert written == tmp_path / "postmortems" / f"{ID}.md"
        assert list(written.parent.iterdir()) == [written]
        header, body = written.read_text().split("\n", 1)
        assert header.startswith("<!-- Generated")
        return body

    return run


def metric(body: str, label: str) -> str:
    [line] = [x for x in body.splitlines() if x.startswith(f"| {label}")]
    return line.split("|")[-2].strip()


def with_cause(text: str) -> list:
    rows = copy.deepcopy(FIXED)
    for item in rows:
        if item["event"] == "diagnosis":
            item["details"]["diagnosis"]["root_cause"] = text
            item["details"]["diagnosis"]["evidence"][0]["fact"] = text
    return rows


# --- Numbers --------------------------------------------------------------


def test_real_fixed_incident(make):
    body = make(FIXED, FAULT)
    assert "**Outcome:** Fixed and verified" in body
    assert metric(body, "Detection (MTTD)") == "77s"
    assert metric(body, "Diagnosis") == "21s"
    assert metric(body, "Human decision") == "9s"
    assert metric(body, "Fix") == "24s"
    assert metric(body, "Stability check") == "34s"
    assert metric(body, "**Total") == "165s (2m 45s)"
    assert "memory limit of cart from 40Mi to 112Mi" in body
    assert "Persist the change in source control" in body


def test_unknown_fault_start_is_never_guessed(make):
    body = make(FIXED)
    assert "Impact start: unknown" in body
    assert metric(body, "Detection (MTTD)") == "unknown"
    assert metric(body, "**Total") == "unknown"
    assert metric(body, "**Detection to recovery**") == "88s"


def test_real_escalated_incident(make):
    body = make(ESCALATED, FAULT)
    assert "**Outcome:** Escalated to a person" in body
    assert metric(body, "Human decision") == "not applicable"
    assert metric(body, "Fix") == "not applicable"
    assert metric(body, "**Total") == "not recorded"
    assert metric(body, "Alert duration") == "135s (2m 15s)"
    assert "A person must edit it." in body
    assert "Persist the change" not in body


def test_odd_clocks_never_give_a_negative_time(make):
    late = "2026-12-28T07:30:00+00:00"
    assert metric(make(FIXED, late), "Detection (MTTD)") == "unknown"
    rows = copy.deepcopy(FIXED)
    for item in rows:
        if item["event"] == "approval":
            item["time"] = "2026-12-28T07:21:00.000+00:00"
        if item["event"] == "verification":
            item["details"]["seconds_to_healthy"] = 99
    body = make(rows, FAULT)
    assert metric(body, "Human decision") == "unknown (clock mismatch)"
    assert metric(body, "Fix") == "not recorded"
    assert not re.search(r"-\d+s\b", body)


def test_equal_times_give_zero(make):
    rows = copy.deepcopy(FIXED)
    for item in rows:
        if item["event"] == "approval":
            item["time"] = "2026-12-28T07:21:19.789+00:00"
    assert metric(make(rows), "Human decision") == "0s"


# --- Fault start from the harness log -------------------------------------


def harness(at: str, event: str = FAULT_START, service: str = "cart") -> dict:
    return {"event": event, "fault": 987654, "service": service, "at": at}


def test_harness_gives_the_time_and_nothing_else(make):
    old = harness("2026-12-28T07:18:00+00:00")
    body = make(FIXED, harness=[harness(FAULT), old])
    assert metric(body, "Detection (MTTD)") == "77s"
    assert "test harness fault injection time" in body
    assert "987654" not in body


@pytest.mark.parametrize(
    "entries",
    [
        [harness("2026-12-28T07:10:00+00:00")],
        [harness("2026-12-28T07:22:00+00:00")],
        [harness(FAULT, service="auth")],
        [harness("2026-12-28T07:19:42")],
        [harness(FAULT), harness("2026-12-28T07:20:00+00:00", event="other")],
    ],
    ids=["too old", "after the alert", "other service", "no zone", "not a start"],
)
def test_unclear_harness_entries_are_not_used(entries, make):
    assert "Impact start: unknown" in make(FIXED, harness=entries)


# --- Outcomes -------------------------------------------------------------


@pytest.mark.parametrize(
    "outcome", sorted(set(OUTCOMES) - {"resolved", "unverified", "other", "open"})
)
def test_every_outcome_has_its_own_title(outcome, make):
    rows = [*ESCALATED[:-2], row("07:22:00.000", "incident_closed", outcome=outcome)]
    assert f"**Outcome:** {OUTCOMES[outcome][0]}" in make(rows)


def test_incomplete_and_strange_endings(make):
    assert OUTCOMES["open"][0] in make(ESCALATED[:-2])
    strange = row("07:22:00.000", "incident_closed", outcome="banana")
    assert OUTCOMES["other"][0] in make([*ESCALATED[:-2], strange])
    unproven = [item for item in FIXED if item["event"] != "verification"]
    assert OUTCOMES["unverified"][0] in make(unproven)


def test_failed_check_is_not_called_recovered(make):
    rows = copy.deepcopy(FIXED)
    rows[-2]["details"] = {"result": "failed", "seconds_to_healthy": None}
    rows[-1]["details"] = {"outcome": "not recovered"}
    body = make(rows, FAULT)
    assert "recovery not confirmed" in body
    assert metric(body, "**Total") == "not recorded"
    assert "| P0 |" in body


def test_ignored_alerts_alone_give_no_report(make):
    with pytest.raises(NoReportError):
        make([START[0], row("07:21:10.000", "alert_ignored", reason="too many")])


# --- Broken logs ----------------------------------------------------------


def test_order_in_the_file_does_not_matter(make):
    assert make(FIXED, FAULT) == make(list(reversed(FIXED)), FAULT)


def test_bad_lines_are_counted_and_skipped(make):
    bad = [
        "{broken",
        "[]",
        json.dumps(row("07:21:00.000", "made_up_event")),
        json.dumps(row("07:21:00.000", "proposal") | {"time": "yesterday"}),
        json.dumps(row("07:21:00.000", "proposal") | {"details": "text"}),
        json.dumps(row("07:21:00.000", "proposal") | {"event": ["list"]}),
    ]
    body = make(FIXED, FAULT, extra="\n".join(bad))
    assert "could not be used: 6." in body
    assert metric(body, "**Total") == "165s (2m 45s)"


def test_events_without_details_do_not_crash(make):
    names = sorted({item["event"] for item in FIXED})
    assert "unknown service" in make([row("07:21:00.000", name) for name in names])


def test_tool_calls_become_one_line(make):
    body = make(FIXED)
    assert body.count("Investigation: 4 read-only tool calls") == 1


# --- Safe output ----------------------------------------------------------


def test_people_are_never_named(make):
    body = make(FIXED)
    assert "telegram:" not in body and "111222333" not in body
    assert "The approver approved the change" in body


def test_hostile_text_is_scrubbed_and_harmless(make, monkeypatch):
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "777888999")
    bot_token = "123456789:" + "A" * 35
    attack = (
        "<script>x</script> [click](https://evil.example) | cell | @someone "
        "DB_PASSWORD=hunter2 LOG_LEVEL: verbose9 MODE=private8 "
        f"telegram:444555666 777888999 {bot_token} {'ab' * 32}"
    )
    body = make(with_cause(attack))
    for text in (
        "<script",
        "[click]",
        "https://",
        "@someone",
        "hunter2",
        "verbose9",
        "private8",
        "444555666",
        "777888999",
        bot_token,
        "ab" * 32,
    ):
        assert text not in body
    assert "\\| cell \\|" in body


def test_text_cannot_add_lines_or_headings(make):
    body = make(with_cause("one\n\n# Fake heading\n- item"))
    assert "\n# Fake" not in body and "\n- item" not in body


def test_huge_text_is_cut(make):
    assert len(make(with_cause("word " * 100_000))) < 10_000


@pytest.mark.parametrize(
    "bad",
    ["", "../../etc/passwd", f"{ID}/../x", f"{ID}\n", ID.upper(), "receiver", None],
)
def test_bad_incident_ids_never_become_a_file_name(bad, tmp_path):
    with pytest.raises(ValueError, match="valid incident id"):
        write_postmortem(bad, tmp_path / "audit.jsonl")
    assert list(tmp_path.iterdir()) == []


# --- Command line ---------------------------------------------------------


@pytest.fixture
def command(monkeypatch, tmp_path):
    path = tmp_path / "audit.jsonl"
    path.write_text("\n".join(json.dumps(item) for item in FIXED))
    monkeypatch.setattr(scribe, "AUDIT_FILE", path)

    def run(*args) -> int:
        monkeypatch.setattr(sys, "argv", ["scribe.py", *args])
        return scribe.main()

    return run


@pytest.mark.parametrize("choice", [["--latest"], ["--all"], ["--incident", ID]])
def test_command_writes_the_file(choice, command, tmp_path):
    assert command(*choice, "--out", str(tmp_path / "out")) == 0
    assert (tmp_path / "out" / f"{ID}.md").exists()


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--incident", "../x"],
        ["--latest", "--impact-start", "2026-12-28T07:19:42"],
        ["--all", "--impact-start", FAULT],
    ],
)
def test_command_refuses_bad_options(args, command):
    with pytest.raises(SystemExit):
        command(*args)


def test_command_reports_an_unknown_incident(command, capsys):
    assert command("--incident", "inc-20200101-000000-0000") == 1
    assert "SKIPPED" in capsys.readouterr().out
