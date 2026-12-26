"""The policy denies by default and fails closed."""
from dataclasses import replace

import pytest

from core.policy import POLICY_FILE, PolicyError, State, check_action, load_policy
from tests.fakes import FIX, UNDO

STATE = State(
    "payments", 5, "high", "set_resources", ("payments",), "80Mi", "512Mi", (1,)
)
GOOD_FILE = POLICY_FILE.read_text()


def test_good_actions_are_allowed(policy):
    assert check_action(FIX, STATE, policy).allowed
    undo_state = replace(STATE, diagnosed_action="rollout_undo")
    assert check_action(UNDO, undo_state, policy).allowed


@pytest.mark.parametrize(
    "change",
    [
        {"namespace": "kube-system"},
        {"namespace": "default"},
        {"namespace": "somewhere-else"},
        {"kind": "secret"},
        {"kind": "pod"},
        {"name": "--all"},
        {"name": "cart"},
        {"container": "*"},
        {"container": "sidecar"},
        {"field": "image"},
        {"field": "memory_request"},
        {"value": "1024Mi"},
        {"value": "79Mi"},
        {"value": "1Mi"},
        {"value": "0Mi"},
        {"value": "-96Mi"},
        {"value": "96"},
        {"value": "96M"},
        {"value": "96m"},
        {"value": " 96Mi"},
        {"value": "96Mi\n"},
        {"value": "96Mi,cpu=2"},
        {"value": ""},
        {"value": None},
        {"base_generation": 4},
    ],
)
def test_bad_fields_are_denied(policy, change):
    decision = check_action(replace(FIX, **change), STATE, policy)
    assert not decision.allowed
    assert decision.reasons


@pytest.mark.parametrize(
    "kind", ["delete", "exec", "patch", "scale", "rollout_restart", "escalate", "none"]
)
def test_unlisted_action_types_are_denied(policy, kind):
    # Even if the diagnosis asked for exactly this action.
    state = replace(STATE, diagnosed_action=kind)
    assert not check_action(replace(FIX, type=kind), state, policy).allowed


@pytest.mark.parametrize("replicas", ["0", "1", "1000", "-1", "two"])
def test_scale_limits_hold_even_if_scaling_is_enabled(policy, replicas):
    policy["allowed_actions"].append("scale")
    action = replace(UNDO, type="scale", value=replicas)
    state = replace(STATE, diagnosed_action="scale")
    assert not check_action(action, state, policy).allowed
    assert check_action(replace(action, value="3"), state, policy).allowed


@pytest.mark.parametrize(
    "change",
    [
        {"confidence": "low"},
        {"confidence": ""},
        {"diagnosed_action": "rollout_undo"},
        {"minimum_safe": ""},
        {"minimum_safe": "garbage"},
        {"containers": None},
    ],
)
def test_unsafe_state_is_denied(policy, change):
    assert not check_action(FIX, replace(STATE, **change), policy).allowed


@pytest.mark.parametrize(
    "text",
    [
        "",
        "just text",
        "allowed_actions: [",
        GOOD_FILE + "\nextra_rule: 1\n",
        GOOD_FILE.replace("version: 1", ""),
        GOOD_FILE.replace("[shop]", "[shop, default]"),
        GOOD_FILE.replace("[shop]", "[]"),
        GOOD_FILE.replace("[high, medium]", "[high, low]"),
        GOOD_FILE.replace("max: 512Mi", "max: 32Mi"),
        GOOD_FILE.replace("max: 512Mi", "max: lots"),
        GOOD_FILE.replace("[set_resources, rollout_undo]", "[delete]"),
        GOOD_FILE.replace("ttl_seconds: 600", "ttl_seconds: forever"),
    ],
)
def test_bad_policy_file_fails_closed(tmp_path, text):
    path = tmp_path / "policy.yaml"
    path.write_text(text)
    with pytest.raises(PolicyError):
        load_policy(path)


def test_missing_policy_file_fails_closed(tmp_path):
    with pytest.raises(PolicyError):
        load_policy(tmp_path / "missing.yaml")
