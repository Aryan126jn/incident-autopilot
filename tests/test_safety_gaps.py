"""Refusals and failures in the safety code that no other test reaches."""
import json
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

import receiver
from core import approval, live_state, recommend, verifier
from core.live_state import CannotSize
from core.policy import check_action, check_scale, check_undo, logic_problems
from tests.fakes import DIAGNOSIS, FIX, UNDO
from tools import write
from tools.kube import ToolError


def failing(*_args, **_options):
    raise ToolError("the cluster did not answer")


# --- Policy ---------------------------------------------------------------


def test_replica_bounds_must_be_in_order(policy):
    policy["bounds"]["replicas"] = {"min": 5, "max": 4}
    assert logic_problems(policy) == ["bounds.replicas: min is above max"]


def test_rollback_and_scale_refuse_extra_or_odd_values(policy):
    assert "cannot name" in check_undo(replace(UNDO, container="x"), None, policy)[0]
    assert "whole number" in check_undo(replace(UNDO, value="latest"), None, policy)[0]
    assert "cannot name" in check_scale(replace(UNDO, field="x"), None, policy)[0]


# --- Approval in the terminal ---------------------------------------------


@pytest.mark.parametrize(("ready", "expected"), [(True, "yes"), (False, None)])
def test_terminal_answer_drops_early_typing_and_can_time_out(
    monkeypatch, ready, expected
):
    steps = []
    stdin = SimpleNamespace(isatty=lambda: True, readline=lambda: " yes \n")
    monkeypatch.setattr("sys.stdin", stdin)
    monkeypatch.setattr(
        approval.termios, "tcflush", lambda *_: steps.append("dropped")
    )

    def wait(*_):
        steps.append("waited")
        return ([stdin] if ready else [], [], [])

    monkeypatch.setattr(approval.select, "select", wait)
    assert approval.read_answer("Approve? ", 5) == expected
    assert steps == ["dropped", "waited"]


# --- Live facts and sizing ------------------------------------------------


def test_a_pod_being_deleted_is_not_healthy(cluster):
    pod = cluster.pods[0]
    assert live_state.is_healthy(pod)
    pod["metadata"]["deletionTimestamp"] = "2026-01-01T00:00:00Z"
    assert not live_state.is_healthy(pod)


def test_sizing_stops_without_usage_data(monkeypatch):
    monkeypatch.setattr(live_state, "kubectl", failing)
    with pytest.raises(CannotSize, match="no usage data"):
        live_state.healthy_usage("payments", "payments")


def test_cpu_sizing_refuses_situations_it_cannot_judge(monkeypatch, cluster, policy):
    monkeypatch.setattr(live_state, "node_cpu", lambda name: (2000, 1990))
    with pytest.raises(CannotSize, match="fits on the node"):
        live_state.size_cpu(cluster.deployment, policy)
    cluster.deployment["spec"]["replicas"] = 0
    with pytest.raises(CannotSize, match="scaled to zero"):
        live_state.size_cpu(cluster.deployment, policy)


def test_cpu_sizing_refuses_several_nodes(monkeypatch):
    monkeypatch.setattr(live_state, "get_items", lambda *_: [{}, {}])
    with pytest.raises(CannotSize, match="single-node"):
        live_state.node_cpu("payments")


def test_an_unknown_safe_range_is_denied_by_the_policy(cluster, policy):
    cluster.usage = {}
    state = live_state.read_state(
        cluster.deployment, DIAGNOSIS, "memory_limit", policy
    )
    assert (state.minimum_safe, state.maximum_safe) == ("", "")
    decision = check_action(FIX, state, policy)
    assert not decision.allowed
    assert "no safe range is known for this value" in decision.reasons


# --- Recommendation -------------------------------------------------------


def test_restart_text_covers_every_strategy(cluster):
    deployment = cluster.deployment
    assert "none" in recommend.describe_restart(deployment, 0)
    deployment["spec"]["strategy"]["rollingUpdate"]["maxUnavailable"] = 2
    assert "all 2 pods can be down" in recommend.describe_restart(deployment, 2)
    deployment["spec"]["strategy"] = {"type": "Recreate"}
    assert "downtime" in recommend.describe_restart(deployment, 2)
    assert recommend.pod_count("25%", 2) == 0


def test_unknown_node_capacity_is_said_openly(monkeypatch, cluster, policy):
    def unknown(name):
        raise CannotSize("two nodes")

    monkeypatch.setattr(recommend, "node_cpu", unknown)
    template = cluster.deployment["spec"]["template"]
    lines = recommend.describe_capacity(cluster.deployment, template, policy)
    assert lines == ["Node capacity: unknown (two nodes)."]


@pytest.mark.parametrize(
    ("ready", "text"), [(0, "outage continues"), (1, "1 healthy"), (2, "come back")]
)
def test_risk_text_matches_the_replicas_left(
    monkeypatch, cluster, policy, ready, text
):
    monkeypatch.setattr(recommend, "ready_count", lambda _: (ready, 2))
    assert text in recommend.describe_ignored(cluster.deployment, "x", policy)[1]


def test_custom_values_are_refused_when_they_make_no_sense(cluster, policy):
    with pytest.raises(recommend.CustomValueError, match="CPU like"):
        recommend.check_custom_value("fast", "cpu_request", "25m", "500m")
    with pytest.raises(recommend.CustomValueError, match="no custom value"):
        recommend.check_custom_value("3", "replicas", "2", "4")
    with pytest.raises(recommend.CustomValueError, match="no custom value"):
        recommend.plan_undo(cluster.deployment, policy, "1")


def test_rollback_needs_an_earlier_revision(cluster, policy):
    cluster.revisions = {2: cluster.revisions[2]}
    with pytest.raises(CannotSize, match="no earlier revision"):
        recommend.plan_undo(cluster.deployment, policy, "")


# --- The write path -------------------------------------------------------


def test_dry_run_blocks_a_change_that_changes_nothing(monkeypatch, cluster):
    command = write.resources_command(FIX)
    for answer in ("", json.dumps(cluster.deployment)):
        monkeypatch.setattr(write, "kubectl", lambda *_, text=answer: text)
        with pytest.raises(write.Blocked, match="already has this value"):
            write.dry_run(FIX, command, "--context=x", cluster.deployment)


def test_an_action_without_an_executor_changes_nothing(
    monkeypatch, cluster, approve, audit
):
    monkeypatch.setattr(write, "COMMANDS", {})
    result = write.execute(FIX, approve(FIX), DIAGNOSIS, audit)
    assert not result.done
    assert "no executor exists" in result.message
    assert cluster.writes == []


def test_a_surprise_in_the_checks_stops_the_write(
    monkeypatch, cluster, approve, audit, events
):
    def surprise(*_):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(write, "read_state", surprise)
    result = write.execute(FIX, approve(FIX), DIAGNOSIS, audit)
    assert not result.done
    assert result.message.endswith("RuntimeError")  # the type, never the text
    assert cluster.writes == []
    assert len(events("blocked")) == 1


# --- Verification ---------------------------------------------------------


def test_an_unprocessed_change_is_not_healthy(cluster):
    cluster.deployment["status"]["observedGeneration"] = 4
    problems = verifier.rollout_problems(cluster.deployment)
    assert problems == ["Kubernetes has not processed the change yet"]


def test_missing_memory_data_means_wait(cluster):
    cluster.usage = {}
    problems = verifier.memory_problems(cluster.deployment, "payments")
    assert problems == ["waiting for memory data: 0 of 2 pods"]


def test_a_short_api_problem_does_not_end_verification(monkeypatch, policy, audit):
    answers = [ToolError("timeout")]

    def health(*_):
        if answers:
            raise answers.pop()
        return [], False

    monkeypatch.setattr(verifier, "check_health", health)
    shown = []
    result = verifier.verify(
        "payments", datetime.now(UTC), policy, audit, report=shown.append
    )
    assert result.passed
    assert "could not read the cluster" in shown[0]


# --- Receiver start -------------------------------------------------------


def test_receiver_needs_a_real_token(monkeypatch, tmp_path):
    file = tmp_path / "token"
    monkeypatch.setattr(receiver, "TOKEN_FILE", file)
    with pytest.raises(SystemExit):
        receiver.read_token()
    file.write_text("short")
    with pytest.raises(SystemExit):
        receiver.read_token()
    file.write_text("a" * 64)
    assert receiver.read_token() == "a" * 64


def test_receiver_refuses_a_broken_replay_file(monkeypatch, tmp_path):
    file = tmp_path / "diagnosis.json"
    file.write_text("{}")
    monkeypatch.setenv("REPLAY_DIAGNOSIS", str(file))
    with pytest.raises(SystemExit, match="not a valid diagnosis"):
        receiver.load_replay()
