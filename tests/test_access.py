"""Each part of the system must use its own Kubernetes identity."""
import ast
import subprocess
from pathlib import Path

import pytest

import core.live_state
import core.verifier
import tools.write
from tools.access import KUBE_DIR, login
from tools.kube import ToolError


@pytest.fixture
def commands(monkeypatch):
    """Record every command instead of running it."""
    seen = []

    def run(command, **_):
        seen.append(command)
        return subprocess.CompletedProcess(command, 0, '{"items": []}', "")

    monkeypatch.setattr("tools.kube.subprocess.run", run)
    return seen


@pytest.fixture
def logins(monkeypatch, tmp_path):
    for name in ("planner", "fixer"):
        (tmp_path / f"{name}.yaml").write_text("")
    monkeypatch.setenv(KUBE_DIR, str(tmp_path))
    return tmp_path


def test_no_setting_keeps_the_normal_login(monkeypatch, commands):
    monkeypatch.delenv(KUBE_DIR, raising=False)
    tools.write.kubectl("get", "deployments")
    assert not any("--kubeconfig" in part for part in commands[0])


def test_missing_login_file_stops_instead_of_using_admin(
    monkeypatch, tmp_path, commands
):
    monkeypatch.setenv(KUBE_DIR, str(tmp_path))
    with pytest.raises(ToolError, match="make rbac-up"):
        login("fixer")
    with pytest.raises(ToolError):
        tools.write.kubectl("get", "deployments")
    assert commands == []


def test_the_write_path_uses_the_fixer(logins, commands):
    tools.write.kubectl("get", "deployments")
    assert commands[0][-1] == f"--kubeconfig={logins / 'fixer.yaml'}"


@pytest.mark.parametrize("module", [core.live_state, core.verifier])
def test_sizing_and_verification_use_the_planner(module, logins, commands):
    assert module.get_items("pods", "cart") == []
    assert commands[0][-1] == f"--kubeconfig={logins / 'planner.yaml'}"
    assert "--selector=app.kubernetes.io/name=cart" in commands[0]


# The triage agent uses the default login, which is READER.
FROZEN_READERS = {"tools/kube.py", "tools/registry.py", "core/triage.py"}


def test_every_other_caller_chooses_an_identity():
    root = Path(__file__).resolve().parent.parent
    files = [root / "receiver.py"]
    for folder in ("core", "tools", "bot"):
        files += (root / folder).glob("*.py")
    wrong = []
    for file in files:
        name = file.relative_to(root).as_posix()
        if name in FROZEN_READERS:
            continue
        for node in ast.walk(ast.parse(file.read_text())):
            if isinstance(node, ast.ImportFrom) and node.module == "tools.kube":
                used = {item.name for item in node.names} & {"kubectl", "get_items"}
                wrong += [f"{name}: {item}" for item in sorted(used)]
    assert wrong == []
