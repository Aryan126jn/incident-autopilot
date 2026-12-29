"""Choose the Kubernetes identity for each call outside the triage agent.

AUTOPILOT_KUBE_DIR points to the folder with the login files. When it is not
set, kubectl uses its normal login. When it is set, a missing file is an error,
so a call can never fall back to admin rights without anyone noticing.
"""
import json
import os
from pathlib import Path

from tools import kube

KUBE_DIR = "AUTOPILOT_KUBE_DIR"


def login(identity: str) -> list:
    folder = os.environ.get(KUBE_DIR)
    if not folder:
        return []
    path = Path(folder) / f"{identity}.yaml"
    if not path.is_file():
        raise kube.ToolError(f"no login file for {identity}: run make rbac-up")
    return [f"--kubeconfig={path}"]


def planner_kubectl(*args: str) -> str:
    return kube.kubectl(*args, *login("planner"))


def fixer_kubectl(*args: str) -> str:
    return kube.kubectl(*args, *login("fixer"))


def planner_get_items(resource: str, service: str | None = None) -> list:
    args = ["get", resource, "-o", "json"]
    if service:
        args.append(f"--selector={kube.SERVICE_LABEL}={kube.check_name(service)}")
    return json.loads(planner_kubectl(*args))["items"]
