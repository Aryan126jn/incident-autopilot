"""The verifier passes only a service that stays healthy."""
from datetime import UTC, datetime, timedelta

from core.verifier import verify
from tests.fakes import make_template


def run(cluster, policy, audit, container="payments"):
    since = datetime.now(UTC) - timedelta(minutes=1)
    return verify(
        "payments", since, policy, audit, container, report=lambda text: None
    )


def test_stable_service_passes(cluster, policy, audit, events):
    cluster.recover(make_template("x"))
    result = run(cluster, policy, audit)
    assert result.passed
    assert result.seconds_to_healthy == 0
    assert result.seconds_total == policy["verifier"]["stable_seconds"]
    assert events("verification")[0]["result"] == "passed"


def test_unfinished_rollout_times_out(cluster, policy, audit, events):
    cluster.pods = cluster.pods[:1]
    result = run(cluster, policy, audit)
    assert not result.passed
    assert result.seconds_total == policy["verifier"]["timeout_seconds"]
    assert "1 of 2 replicas ready" in result.reasons
    assert events("verification")[0]["result"] == "failed"


def test_restart_after_the_change_fails_at_once(cluster, policy, audit):
    result = run(cluster, policy, audit)  # the new pod was OOMKilled just now
    assert not result.passed
    assert result.seconds_total == 0
    assert "pod restarted" in result.reasons[0]


def test_missing_endpoints_fail(cluster, policy, audit):
    cluster.recover(make_template("x"))
    cluster.endpoints = 1
    assert run(cluster, policy, audit).reasons == ("1 of 2 endpoints ready",)


def test_memory_above_the_limit_fails(cluster, policy, audit):
    cluster.recover(make_template("x", memory="96Mi"))
    cluster.usage["pay-a"] = ("2m", "96Mi")
    assert not run(cluster, policy, audit).passed


def test_missing_memory_data_fails(cluster, policy, audit):
    cluster.recover(make_template("x"))
    del cluster.usage["pay-a"]
    assert not run(cluster, policy, audit).passed
    assert run(cluster, policy, audit, container="").passed
