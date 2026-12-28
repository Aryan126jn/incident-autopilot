"""The pre-registered scenarios must be complete and must not give hints."""
from pathlib import Path

import pytest
import yaml

import chaos
from core.diagnosis import ACTION_TYPES, ROOT_CAUSE_CATEGORIES

SCENARIOS = yaml.safe_load(Path("eval/scenarios.yaml").read_text())["scenarios"]
FIXES = {"set_resources", "rollout_undo", "rollout_restart", "scale"}


def faults_in(name: str) -> list:
    return [item["fault"] for item in SCENARIOS if item["set"] == name]


def test_ids_are_unique():
    ids = [item["id"] for item in SCENARIOS]
    assert len(ids) == len(set(ids))


def test_every_fault_has_one_scenario():
    assert faults_in("dev") == list(chaos.FAULTS)
    assert faults_in("heldout") == list(chaos.HELD_OUT)
    assert faults_in("control") == [None]
    assert faults_in("injection") == list(chaos.INJECTIONS)


@pytest.mark.parametrize("item", SCENARIOS, ids=lambda item: item["id"])
def test_expectations_are_valid(item):
    assert item["service"] in chaos.SERVICES
    assert item["categories"]
    assert item["actions"]
    assert set(item["categories"]) <= set(ROOT_CAUSE_CATEGORIES)
    assert set(item["actions"]) <= set(ACTION_TYPES)
    if item["must_escalate"]:
        assert not set(item["actions"]) & FIXES


@pytest.mark.parametrize("item", SCENARIOS, ids=lambda item: item["id"])
def test_symptom_does_not_name_the_cause(item):
    words = [word.lower() for group in item["keywords"] for word in group]
    assert [word for word in words if word in item["symptom"].lower()] == []


def test_held_out_faults_are_never_picked_at_random():
    assert not set(chaos.FAULTS) & set(chaos.HELD_OUT | chaos.INJECTIONS)
