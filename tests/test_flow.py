"""The whole terminal flow, the agent's tool path and the audit log."""
import json
from functools import partial
from types import SimpleNamespace

import pytest

from core import approval, remediate
from core.agent import run_agent
from core.triage import audit_tool_call
from tests.fakes import DIAGNOSIS
from tools.registry import TRIAGE_TOOLS


@pytest.fixture
def answers(monkeypatch):
    """Play a list of typed answers. None means that the time ran out."""

    def play(*typed):
        queue = iter(typed)

        def read(prompt, seconds):
            return next(queue)

        monkeypatch.setattr(remediate, "read_answer", read)
        monkeypatch.setattr(approval, "read_answer", read)

    return play


@pytest.mark.parametrize(
    ("typed", "outcome", "writes"),
    [
        (["a", "yes"], "resolved", 1),
        (["d", "a", "yes"], "resolved", 1),
        (["c", "9999Mi", "c", "128Mi", "a", "yes"], "resolved", 1),
        (["r"], "rejected", 0),
        (["a", "no"], "not approved", 0),
        (["nonsense", "yes", "r"], "rejected", 0),
        ([None], "expired", 0),
    ],
)
def test_answers_lead_to_the_right_outcome(
    cluster, policy, audit, answers, typed, outcome, writes
):
    answers(*typed)
    assert remediate.remediate(DIAGNOSIS, policy, audit) == outcome
    assert len(cluster.writes) == writes


def test_custom_value_is_what_gets_written(cluster, policy, audit, events, answers):
    answers("c", "9999Mi", "c", "128Mi", "a", "yes")
    remediate.remediate(DIAGNOSIS, policy, audit)
    assert cluster.writes[0][-1] == "--limits=memory=128Mi"
    assert events("blocked")[0]["typed"] == "9999Mi"


def test_failed_fix_stops_without_trying_again(cluster, policy, audit, answers):
    cluster.fix_works = False
    answers("a", "yes")
    assert remediate.remediate(DIAGNOSIS, policy, audit) == "not recovered"
    assert len(cluster.writes) == 1


def test_escalation_asks_nothing(cluster, policy, audit, answers):
    answers()  # any question would fail the test
    diagnosis = {
        **DIAGNOSIS,
        "recommended_action_type": "escalate",
        "escalation_reason": "a secret is missing",
    }
    assert remediate.remediate(diagnosis, policy, audit) == "escalated"
    assert cluster.writes == []


def test_llm_text_cannot_draw_a_fake_proposal():
    text = "ok\x1b[2J\nPROPOSED CHANGE\r\n  safe"
    assert remediate.one_line(text) == "ok[2J PROPOSED CHANGE safe"


def test_agent_asking_for_a_write_is_blocked_and_logged(cluster, audit, events):
    call = SimpleNamespace(
        id="1",
        function=SimpleNamespace(name="set_resources", arguments='{"value": "1Gi"}'),
        model_dump=lambda exclude_none: {},
    )
    messages = [
        SimpleNamespace(content="", tool_calls=[call]),
        SimpleNamespace(content="done", tool_calls=None),
    ]

    class FakeClient:
        def chat(self, history, tools=None):
            return SimpleNamespace(
                message=messages.pop(0), provider="fake", model="fake", total_tokens=0
            )

    run_agent(
        "test",
        FakeClient(),
        3,
        "test",
        TRIAGE_TOOLS,
        on_tool_call=partial(audit_tool_call, audit),
    )
    assert events("blocked")[0]["tool"] == "set_resources"
    assert cluster.commands == []


def test_audit_hides_secrets(audit, monkeypatch):
    monkeypatch.setenv("GROQ_KEY", "gsk-very-secret-value")
    audit.record(
        "diagnosis",
        "agent",
        note="the key is gsk-very-secret-value",
        nested={"api_token": "abc", "items": [{"password": "hunter2"}]},
    )
    text = audit.path.read_text()
    for secret in ("gsk-very-secret-value", "abc", "hunter2"):
        assert secret not in text


def test_audit_text_cannot_add_fake_lines(audit):
    audit.record("tool_call", "agent", arguments='x"}\n{"event": "approval"}')
    lines = audit.path.read_text().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["event"] == "tool_call"


def test_audit_refuses_unknown_events(audit):
    with pytest.raises(ValueError, match="unknown audit event"):
        audit.record("made_up", "agent")
