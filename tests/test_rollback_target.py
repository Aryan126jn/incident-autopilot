"""A rollback must not bring back values that the policy forbids."""
import pytest

from core.recommend import recommend
from tests.fakes import DIAGNOSIS

ROLLBACK = {**DIAGNOSIS, "recommended_action_type": "rollout_undo"}


@pytest.mark.parametrize(
    ("group", "resource", "value"),
    [("limits", "memory", "48Mi"), ("limits", "memory", "1Gi"), ("requests", "cpu", "900m")],
)
def test_target_outside_the_bounds_is_not_offered(
    group, resource, value, cluster, policy
):
    container = cluster.revisions[1]["spec"]["containers"][0]
    container["resources"][group][resource] = value
    proposal = recommend(ROLLBACK, policy)
    assert proposal.action is None
    assert "outside the policy bounds" in proposal.no_fix_reason


def test_target_inside_the_bounds_is_offered(policy):
    assert recommend(ROLLBACK, policy).action.value == "1"
