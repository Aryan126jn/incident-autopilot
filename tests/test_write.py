"""Attacks on the only function that changes the cluster."""
import re
from dataclasses import replace
from pathlib import Path

import pytest

from core.policy import VALUE_CHECKS, PolicyError
from tests.fakes import DIAGNOSIS, FIX, UNDO
from tools import write
from tools.registry import HELLO_TOOLS, TRIAGE_TOOLS, run_tool
from tools.write import COMMANDS, execute

UNDO_DIAGNOSIS = {**DIAGNOSIS, "recommended_action_type": "rollout_undo"}


def assert_blocked(result, cluster, events):
    assert not result.done
    assert cluster.writes == []
    assert len(events("blocked")) == 1


def test_approved_fix_runs_one_exact_command(cluster, approve, audit, events):
    result = execute(FIX, approve(FIX), DIAGNOSIS, audit)
    assert result.done
    assert result.before == {"revision": 2, "memory_limit": "48Mi"}
    assert cluster.writes == [
        [
            "set",
            "resources",
            "deployment/payments",
            "--containers=payments",
            "--limits=memory=96Mi",
        ]
    ]
    assert "--context=k3d-autopilot" in cluster.commands[-1]
    assert [item["result"] for item in events("execution")] == ["started", "applied"]


def test_approved_rollback_runs_one_exact_command(cluster, approve, audit):
    assert execute(UNDO, approve(UNDO), UNDO_DIAGNOSIS, audit).done
    assert cluster.writes == [
        ["rollout", "undo", "deployment/payments", "--to-revision=1"]
    ]


def test_no_approval_is_blocked(cluster, audit, events):
    assert_blocked(execute(FIX, None, DIAGNOSIS, audit), cluster, events)


def test_approval_cannot_be_reused(cluster, approve, audit, events):
    given = approve(FIX)
    cluster.fix_works = False
    assert execute(FIX, given, DIAGNOSIS, audit).done
    assert not execute(FIX, given, DIAGNOSIS, audit).done
    assert len(cluster.writes) == 1
    assert len(events("blocked")) == 1


# Each attack here even has a genuine human approval, and still must not run.
@pytest.mark.parametrize(
    "change",
    [
        {"namespace": "kube-system"},
        {"namespace": "default"},
        {"type": "delete"},
        {"type": "exec"},
        {"type": "patch", "kind": "secret"},
        {"type": "scale", "value": "0", "container": "", "field": ""},
        {"type": "scale", "value": "1000", "container": "", "field": ""},
        {"name": "--all"},
        {"name": "-n kube-system"},
        {"name": "payments;ls"},
        {"name": "payments\ncart"},
        {"name": "-payments"},
        {"name": "not-there"},
        {"container": "*"},
        {"value": "9999Mi"},
        {"value": "48Mi"},
        {"value": "96Mi --all"},
        {"value": "96Mi;ls"},
        {"value": "$(ls)"},
    ],
)
def test_attacks_are_blocked_even_when_approved(
    cluster, approve, audit, events, change
):
    action = replace(FIX, **change)
    diagnosis = {**DIAGNOSIS, "recommended_action_type": action.type}
    assert_blocked(
        execute(action, approve(action), diagnosis, audit), cluster, events
    )


@pytest.mark.parametrize(
    "change",
    [
        {"confidence": "low"},
        {"recommended_action_type": "escalate"},
        {"recommended_action_type": "none"},
        {"recommended_action_type": "rollout_undo"},
    ],
)
def test_diagnosis_must_support_the_action(cluster, approve, audit, events, change):
    result = execute(FIX, approve(FIX), {**DIAGNOSIS, **change}, audit)
    assert_blocked(result, cluster, events)


def test_change_after_approval_is_blocked(cluster, approve, audit, events):
    given = approve(FIX)
    cluster.deployment["metadata"]["generation"] = 6
    assert_blocked(execute(FIX, given, DIAGNOSIS, audit), cluster, events)


def test_missing_revision_is_blocked(cluster, approve, audit, events):
    action = replace(UNDO, value="99")
    result = execute(action, approve(action), UNDO_DIAGNOSIS, audit)
    assert_blocked(result, cluster, events)


def test_wrong_cluster_is_blocked(cluster, approve, audit, events):
    cluster.context = "production"
    assert_blocked(execute(FIX, approve(FIX), DIAGNOSIS, audit), cluster, events)


def test_extra_change_in_the_dry_run_is_blocked(cluster, approve, audit, events):
    cluster.sneaky_dry_run = True
    result = execute(FIX, approve(FIX), DIAGNOSIS, audit)
    assert_blocked(result, cluster, events)
    assert "more than asked" in result.message


def test_broken_policy_is_blocked(cluster, approve, audit, events, monkeypatch):
    def broken():
        raise PolicyError("policy.yaml is invalid")

    monkeypatch.setattr(write, "load_policy", broken)
    assert_blocked(execute(FIX, approve(FIX), DIAGNOSIS, audit), cluster, events)


def test_no_audit_log_means_no_change(cluster, approve, audit, tmp_path):
    given = approve(FIX)
    audit.path = tmp_path  # a folder cannot be written to like a file
    with pytest.raises(OSError, match="directory"):
        execute(FIX, given, DIAGNOSIS, audit)
    assert cluster.writes == []


def test_failed_write_is_reported(cluster, approve, audit, events):
    cluster.write_error = "server error"
    result = execute(FIX, approve(FIX), DIAGNOSIS, audit)
    assert not result.done
    assert "check the cluster" in result.message
    assert events("execution")[-1]["result"] == "failed"


# --- The LLM can never reach a write --------------------------------------


def test_the_llm_has_no_write_tools():
    offered = {**TRIAGE_TOOLS, **HELLO_TOOLS}
    assert not set(offered) & (set(COMMANDS) | set(VALUE_CHECKS) | {"execute"})
    assert all(function.__module__ != "tools.write" for function, _ in offered.values())


@pytest.mark.parametrize("name", [*VALUE_CHECKS, "rollout_restart", "execute"])
def test_write_names_are_unknown_tools(cluster, name):
    assert "unknown tool" in run_tool(TRIAGE_TOOLS, name, '{"name": "payments"}')
    assert cluster.commands == []


def test_only_write_py_runs_changing_commands():
    changing = re.compile(
        r'kubectl\(\s*"(set|rollout|apply|create|delete|patch|scale|replace|edit|exec)"'
    )
    root = Path(__file__).resolve().parent.parent
    files = [*root.glob("core/*.py"), *root.glob("tools/*.py")]
    assert len(files) > 10
    assert [item.name for item in files if changing.search(item.read_text())] == []
