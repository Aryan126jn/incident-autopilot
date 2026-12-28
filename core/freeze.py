"""Proof that the agent did not change after the evaluation freeze."""
import argparse
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from core.config import load_config

ROOT = Path(__file__).resolve().parent.parent
RECORD = Path("eval/freeze.json")

# Everything that shapes the agent's answers, plus the policy limits.
FROZEN = [
    "config.yaml",
    "core/agent.py",
    "core/diagnosis.py",
    "core/llm.py",
    "core/prompts.py",
    "core/triage.py",
    "policy.yaml",
    "tools/kube.py",
    "tools/registry.py",
]


def file_hash(name: str) -> str:
    return hashlib.sha256((ROOT / name).read_bytes()).hexdigest()


def changed_files() -> list:
    """Frozen files that differ from the record. Without a record, nothing is proven."""
    path = ROOT / RECORD
    if not path.exists():
        return [f"{RECORD} (missing)"]
    recorded = json.loads(path.read_text())["sha256"]
    return [name for name in FROZEN if recorded.get(name) != file_hash(name)]


def git(*args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def write_record() -> None:
    path = ROOT / RECORD
    if path.exists():
        sys.exit(f"Refusing: {RECORD} already exists. A freeze is made only once.")
    if git("status", "--porcelain", "--", *FROZEN):
        sys.exit("Refusing: commit the frozen files first.")
    record = {
        "frozen_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": git("rev-parse", "HEAD"),
        "models": {
            item["name"]: item["model"] for item in load_config()["llm"]["providers"]
        },
        "sha256": {name: file_hash(name) for name in FROZEN},
    }
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(record, indent=2) + "\n")
    print(f"Frozen at commit {record['commit'][:7]}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="create the record once")
    if parser.parse_args().write:
        write_record()
        return
    changed = changed_files()
    if changed:
        sys.exit(f"FREEZE BROKEN, held-out results are invalid: {', '.join(changed)}")
    print(f"Freeze OK: {len(FROZEN)} files unchanged")


if __name__ == "__main__":
    main()
