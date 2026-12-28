"""Send one made-up Alertmanager webhook to the running receiver."""
import argparse
import json
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import yaml


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--service", default="payments")
    parser.add_argument("--alert", default="ShopServiceDegraded")
    parser.add_argument("--namespace", default="shop")
    parser.add_argument("--status", choices=["firing", "resolved"], default="firing")
    parser.add_argument("--bad-token", action="store_true")
    args = parser.parse_args()

    settings = yaml.safe_load(Path("config.yaml").read_text())["receiver"]
    token = Path(".state/webhook-token").read_text().strip()
    now = datetime.now(UTC).isoformat()
    ended = now if args.status == "resolved" else "0001-01-01T00:00:00Z"
    alert = {
        "status": args.status,
        "labels": {
            "alertname": args.alert,
            "namespace": args.namespace,
            "service": args.service,
            "severity": "warning",
        },
        "annotations": {"summary": "Synthetic test alert"},
        "startsAt": now,
        "endsAt": ended,
        "fingerprint": "0123456789abcdef",
    }
    body = {"version": "4", "status": args.status, "alerts": [alert]}
    request = urllib.request.Request(
        f"http://{settings['host']}:{settings['port']}/alerts",
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {'wrong' if args.bad_token else token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            print(response.status, response.read().decode())
    except urllib.error.HTTPError as exc:
        print(exc.code, exc.read().decode())
    except urllib.error.URLError:
        raise SystemExit("The receiver is not running. Start it: make receiver") from None


if __name__ == "__main__":
    main()
