"""Alerts describe symptoms only, and every alert has a promtool test."""
from pathlib import Path

import yaml

FOLDER = Path(__file__).resolve().parent.parent / "monitoring"
CAUSE_WORDS = ("oom", "image", "probe", "selector", "secret", "configmap")


def load_rules() -> list:
    text = (FOLDER / "rules/shop-alerts.yml").read_text()
    return [rule for group in yaml.safe_load(text)["groups"] for rule in group["rules"]]


def test_alerts_never_name_a_cause():
    for rule in load_rules():
        text = " ".join([rule["alert"], *rule["annotations"].values()]).lower()
        assert [word for word in CAUSE_WORDS if word in text] == [], rule["alert"]


def test_every_alert_is_proven_to_fire_and_to_stay_silent():
    tests = yaml.safe_load((FOLDER / "tests/shop-alerts.test.yml").read_text())["tests"]
    checks = [check for test in tests for check in test["alert_rule_test"]]
    alerts = {rule["alert"] for rule in load_rules()}
    assert {check["alertname"] for check in checks if check["exp_alerts"]} == alerts
    assert {check["alertname"] for check in checks if not check["exp_alerts"]} == alerts
