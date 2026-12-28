"""The policy engine: decides whether one exact action is allowed.

Deny by default: an action is allowed only if every check passes.
"""
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from core.quantities import cpu_millis, memory_bytes
from tools.kube import NAME_PATTERN

POLICY_FILE = Path(__file__).resolve().parent.parent / "policy.yaml"

# The exact shape policy.yaml must have. [str] means a non-empty list of text.
MIN_MAX_TEXT = {"min": str, "max": str}
SHAPE = {
    "version": int,
    "cluster_context": str,
    "allowed_namespaces": [str],
    "protected_namespaces": [str],
    "allowed_kinds": [str],
    "allowed_actions": [str],
    "bounds": {
        "memory_limit": MIN_MAX_TEXT,
        "cpu_request": MIN_MAX_TEXT,
        "replicas": {"min": int, "max": int},
    },
    "sizing": {
        "memory_peak": {
            "namespace": str,
            "service": str,
            "port": int,
            "window_minutes": int,
            "minimum_samples": int,
        },
        "memory_recommended_margin_percent": int,
        "memory_minimum_margin_percent": int,
        "memory_round_to_mi": int,
        "cpu_recommended_margin_percent": int,
        "cpu_minimum_margin_percent": int,
        "cpu_round_to_millis": int,
        "cpu_node_headroom_percent": int,
    },
    "approval": {
        "ttl_seconds": int,
        "executable_confidence": [str],
        "recheck_interval_seconds": int,
    },
    "verifier": {
        "timeout_seconds": int,
        "poll_seconds": int,
        "stable_seconds": int,
    },
    "severity": {"SEV1": str, "SEV2": str, "SEV3": str, "SEV4": str},
}


class PolicyError(Exception):
    """The policy file cannot be trusted, so nothing may be changed."""


@dataclass(frozen=True)
class Action:
    """One exact change. The value is always text, such as '112Mi' or '3'."""

    type: str
    namespace: str
    kind: str
    name: str
    base_generation: int  # version of the Deployment the proposal was based on
    container: str = ""
    field: str = ""  # memory_limit or cpu_request
    value: str = ""


@dataclass(frozen=True)
class State:
    """Facts the policy needs, read from the live cluster and the diagnosis."""

    name: str
    generation: int
    confidence: str
    diagnosed_action: str
    containers: tuple = ()
    minimum_safe: str = ""
    maximum_safe: str = ""
    revisions: tuple = ()  # revisions that can be rolled back to


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reasons: tuple


# --- Loading --------------------------------------------------------------


def shape_problems(value, shape, path: str = "policy") -> list:
    if isinstance(shape, dict):
        if not isinstance(value, dict) or set(value) != set(shape):
            return [f"{path} must have exactly these keys: {sorted(shape)}"]
        return [
            problem
            for key, child in shape.items()
            for problem in shape_problems(value[key], child, f"{path}.{key}")
        ]
    if isinstance(shape, list):
        if not isinstance(value, list) or not value:
            return [f"{path} must be a non-empty list"]
        return [
            problem
            for item in value
            for problem in shape_problems(item, shape[0], path)
        ]
    if type(value) is not shape or not value or (shape is int and value < 0):
        return [f"{path} must be a non-empty {shape.__name__}"]
    return []


def logic_problems(policy: dict) -> list:
    problems = []
    overlap = set(policy["allowed_namespaces"]) & set(policy["protected_namespaces"])
    if overlap:
        problems.append(f"namespaces both allowed and protected: {sorted(overlap)}")
    unknown = set(policy["allowed_actions"]) - set(VALUE_CHECKS)
    if unknown:
        problems.append(f"unknown allowed_actions: {sorted(unknown)}")
    if "low" in policy["approval"]["executable_confidence"]:
        problems.append("low confidence can never be executable")
    bounds = policy["bounds"]
    for field, parse in FIELD_PARSERS.items():
        if parse(bounds[field]["min"]) > parse(bounds[field]["max"]):
            problems.append(f"bounds.{field}: min is above max")
    if bounds["replicas"]["min"] > bounds["replicas"]["max"]:
        problems.append("bounds.replicas: min is above max")
    return problems


def load_policy(path: Path = POLICY_FILE) -> dict:
    """Load and fully validate the policy, or raise PolicyError (fail closed)."""
    try:
        policy = yaml.safe_load(path.read_text())
        problems = shape_problems(policy, SHAPE) or logic_problems(policy)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise PolicyError(f"cannot use {path.name}: {exc}") from exc
    if problems:
        raise PolicyError(f"{path.name} is invalid: {'; '.join(problems)}")
    return policy


# --- Value checks, one per action type ------------------------------------

# Values must use one exact spelling, so there is nothing to misread later.
FIELD_FORMATS = {
    "memory_limit": re.compile(r"[1-9][0-9]{0,6}Mi"),
    "cpu_request": re.compile(r"[1-9][0-9]{0,5}m"),
}
FIELD_PARSERS = {"memory_limit": memory_bytes, "cpu_request": cpu_millis}
WHOLE_NUMBER = re.compile(r"[1-9][0-9]{0,5}")


def check_resources(action: Action, state: State, policy: dict) -> list:
    if action.container not in state.containers:
        return [f"container {action.container!r} does not exist in the deployment"]
    if action.field not in FIELD_PARSERS:
        return [f"field {action.field!r} may not be changed"]
    if not FIELD_FORMATS[action.field].fullmatch(action.value):
        return [f"value {action.value!r} is not in the expected format"]
    if not state.minimum_safe or not state.maximum_safe:
        return ["no safe range is known for this value"]

    parse = FIELD_PARSERS[action.field]
    bounds = policy["bounds"][action.field]
    value = parse(action.value)
    problems = []
    if value < parse(bounds["min"]):
        problems.append(f"{action.value} is below the policy minimum {bounds['min']}")
    if value > parse(bounds["max"]):
        problems.append(f"{action.value} is above the policy maximum {bounds['max']}")
    if value < parse(state.minimum_safe):
        problems.append(f"{action.value} is below safe minimum {state.minimum_safe}")
    if value > parse(state.maximum_safe):
        problems.append(f"{action.value} is above safe maximum {state.maximum_safe}")
    return problems


def check_undo(action: Action, state: State, policy: dict) -> list:
    if action.container or action.field:
        return ["a rollback cannot name a container or field"]
    if not WHOLE_NUMBER.fullmatch(action.value):
        return [f"revision {action.value!r} is not a whole number"]
    if int(action.value) not in state.revisions:
        return [f"revision {action.value} is not available to roll back to"]
    return []


def check_scale(action: Action, state: State, policy: dict) -> list:
    bounds = policy["bounds"]["replicas"]
    if action.container or action.field:
        return ["scaling cannot name a container or field"]
    if not WHOLE_NUMBER.fullmatch(action.value):
        return [f"replica count {action.value!r} is not a whole number above 0"]
    if not bounds["min"] <= int(action.value) <= bounds["max"]:
        return [f"replicas must be from {bounds['min']} to {bounds['max']}"]
    return []


VALUE_CHECKS = {
    "set_resources": check_resources,
    "rollout_undo": check_undo,
    "scale": check_scale,
}


# --- The decision ---------------------------------------------------------


def find_problems(action: Action, state: State, policy: dict) -> list:
    problems = []
    if action.namespace in policy["protected_namespaces"]:
        problems.append(f"namespace {action.namespace!r} is protected")
    elif action.namespace not in policy["allowed_namespaces"]:
        problems.append(f"namespace {action.namespace!r} is not allowed")
    if action.kind not in policy["allowed_kinds"]:
        problems.append(f"kind {action.kind!r} is not allowed")
    if not NAME_PATTERN.fullmatch(action.name):
        problems.append(f"invalid name {action.name!r}")
    elif action.name != state.name:
        problems.append("the live state belongs to a different deployment")
    if action.base_generation != state.generation:
        problems.append("the deployment changed after this action was proposed")
    if state.confidence not in policy["approval"]["executable_confidence"]:
        problems.append(f"confidence {state.confidence!r} may not be executed")
    if action.type != state.diagnosed_action:
        problems.append("the action does not match the diagnosis")
    if action.type not in policy["allowed_actions"]:
        problems.append(f"action {action.type!r} is not allowed")
    else:
        problems += VALUE_CHECKS[action.type](action, state, policy)
    return problems


def check_action(action: Action, state: State, policy: dict) -> Decision:
    """Allow an action only if every check runs and finds no problem."""
    try:
        problems = find_problems(action, state, policy)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        problems = [f"the policy check failed: {type(exc).__name__}"]
    return Decision(allowed=not problems, reasons=tuple(problems))
