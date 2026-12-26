"""Shared test setup. Every test gets a fake cluster, never the real one."""
import json
from datetime import timedelta

import pytest

from core import approval
from core.audit import AuditLog
from core.policy import load_policy
from tests.fakes import FakeClock, FakeCluster


@pytest.fixture(autouse=True)
def cluster(monkeypatch):
    fake = FakeCluster()
    monkeypatch.setattr("tools.kube.subprocess.run", fake.run)
    return fake


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr("core.verifier.time", fake)
    return fake


@pytest.fixture
def policy():
    return load_policy()


@pytest.fixture
def audit(tmp_path):
    return AuditLog("inc-test", tmp_path / "audit.jsonl")


@pytest.fixture
def events(audit):
    """Read back the audit entries of one type."""

    def read(event: str) -> list:
        if not audit.path.exists():
            return []
        entries = [json.loads(line) for line in audit.path.read_text().splitlines()]
        return [entry["details"] for entry in entries if entry["event"] == event]

    return read


@pytest.fixture
def approve(monkeypatch, audit):
    """Give a genuine approval, as if a person had typed yes."""

    def give(action, minutes: int = 10):
        monkeypatch.setattr(approval, "read_answer", lambda prompt, seconds: "yes")
        deadline = approval.utc_now() + timedelta(minutes=minutes)
        return approval.approve_in_terminal(action, deadline, audit)

    return give
