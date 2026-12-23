"""Save the healthy state of the shop to .state/healthy-snapshot.json."""

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

OUTPUT = Path(".state/healthy-snapshot.json")


def kubectl_json(*args: str) -> dict:
    result = subprocess.run(
        ["kubectl", *args, "-o", "json"],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def main() -> int:
    services = {}
    for item in kubectl_json("-n", "shop", "get", "deployments")["items"]:
        name = item["metadata"]["name"]
        wanted = item["spec"]["replicas"]
        ready = item["status"].get("readyReplicas", 0)
        if ready != wanted:
            print(f"{name}: {ready}/{wanted} ready, snapshot not saved")
            return 1
        container = item["spec"]["template"]["spec"]["containers"][0]
        services[name] = {
            "replicas": wanted,
            "image": container["image"],
            "resources": container["resources"],
        }

    if not services:
        print("No deployments found, snapshot not saved")
        return 1

    node = kubectl_json("get", "nodes")["items"][0]
    allocatable = node["status"]["allocatable"]
    snapshot = {
        "taken_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "node_allocatable": {
            "cpu": allocatable["cpu"],
            "memory": allocatable["memory"],
        },
        "services": services,
    }
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(json.dumps(snapshot, indent=2) + "\n")
    print(f"Saved {OUTPUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())