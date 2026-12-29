"""Smoke tests on a real cluster with the least-privilege logins: make smoke.

Not covered on purpose: Prometheus, sizing, the LLM and Telegram.
"""
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest

from core.verifier import check_health
from tools import kube, write

pytestmark = pytest.mark.cluster
ROOT = Path(__file__).resolve().parent.parent
SERVICES = ("payments", "cart", "auth")


@pytest.fixture(autouse=True)
def cluster():
    """Replaces the fake cluster of conftest.py with the real one."""


@pytest.fixture(autouse=True)
def clock():
    """Replaces the fake clock of conftest.py with the real one."""


def chaos(*args: str) -> None:
    """Only the fault injector gets the admin login."""
    env = {**os.environ, "KUBECONFIG": os.environ["ADMIN_KUBECONFIG"]}
    subprocess.run([sys.executable, "chaos.py", *args], cwd=ROOT, env=env, check=True)


@contextmanager
def fault(number: int, service: str):
    try:
        chaos("--fault", str(number), "--service", service)
        yield
    finally:
        chaos("--undo")


def wait_until(check, seconds: int = 90) -> None:
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, "the tools never showed the fault"
        time.sleep(2)


def health(service: str) -> list:
    problems, _ = check_health(service, datetime.now(UTC), "")
    return problems


def test_tools_describe_a_healthy_shop():
    overview = kube.list_pods()
    assert overview["deployments"] == dict.fromkeys(SERVICES, "2/2 ready")
    assert overview["service_ready_endpoints"] == dict.fromkeys(SERVICES, 2)
    pod = kube.list_pods("payments")["pods"][0]["pod"]
    assert kube.get_logs(pod)["logs"]
    assert "Image" in kube.describe_resource("pod", pod)["describe"]
    assert "podinfo" in kube.get_resource_yaml("deployment", "payments")["yaml"]
    assert kube.get_rollout_history("payments")["revisions"]
    assert "warnings" in kube.get_events()


def test_metrics_work_or_fail_with_a_clear_message():
    try:
        assert kube.get_metrics("payments")["pods"]
    except kube.ToolError as exc:  # the kind cluster has no metrics-server
        assert "etrics" in str(exc)


def test_verifier_accepts_a_healthy_shop():
    assert [health(name) for name in SERVICES] == [[], [], []]


def test_kubernetes_itself_limits_each_login():
    change = ("set", "resources", "deployment/cart", "--limits=memory=256Mi")
    assert "dry run" in write.kubectl(*change, "--dry-run=server")
    for forbidden in (("get", "secrets"), (*change, "--dry-run=server")):
        with pytest.raises(kube.ToolError, match="orbidden"):
            kube.kubectl(*forbidden)


def test_a_bad_image_is_visible_and_can_be_undone():
    with fault(2, "payments"):
        wait_until(
            lambda: any(
                "Pull" in (pod.get("waiting") or {}).get("reason", "")
                for pod in kube.list_pods("payments")["pods"]
            )
        )
        assert kube.list_pods("payments")["deployments"]["payments"] == "1/2 ready"
        assert "6.17.99" in str(kube.get_events("payments"))
        newest = kube.get_rollout_history("payments")["revisions"][-1]
        assert "6.17.99" in str(newest["changed_from_previous"])
        assert health("payments")
    assert health("payments") == []


def test_a_wrong_selector_is_visible_although_all_pods_are_ready():
    with fault(6, "auth"):
        wait_until(
            lambda: kube.list_pods("auth")["service_ready_endpoints"]["auth"] == 0
        )
        assert kube.list_pods("auth")["deployments"]["auth"] == "2/2 ready"
        assert "auth-v2" in kube.get_resource_yaml("service", "auth")["yaml"]
        assert health("auth") == ["0 of 2 endpoints ready"]
    wait_until(lambda: health("auth") == [])
