"""Build the Alertmanager config and the Helm values from the committed files."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / ".state/monitoring"


def read(path: str) -> dict:
    return yaml.safe_load((ROOT / path).read_text())


def write(name: str, data: dict) -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / name).write_text(yaml.safe_dump(data, sort_keys=False))


def build_alertmanager() -> dict:
    config = read("monitoring/alertmanager.yml")
    seconds = read("policy.yaml")["approval"]["recheck_interval_seconds"]
    config["route"]["repeat_interval"] = f"{seconds}s"
    target = read("config.yaml")["receiver"]
    url = f"http://{target['host']}:{target['port']}/alerts"
    for receiver in config["receivers"]:
        for webhook in receiver.get("webhook_configs", []):
            webhook["url"] = url
    return config


def main() -> None:
    alertmanager = build_alertmanager()
    rules = read("monitoring/rules/shop-alerts.yml")
    write("alertmanager.yml", alertmanager)
    write(
        "values.yaml",
        {
            "serverFiles": {"alerting_rules.yml": rules},
            "alertmanager": {"config": alertmanager},
        },
    )
    print(f"Rendered, repeat interval {alertmanager['route']['repeat_interval']}")


if __name__ == "__main__":
    main()
