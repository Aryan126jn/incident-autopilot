"""The recorded answer for the backup demo must stay valid and clearly labelled."""
from pathlib import Path

import receiver

FILE = Path(__file__).resolve().parent.parent / "demo/replay-payments-bad-image.json"


def test_recorded_answer_is_valid_and_says_it_is_a_replay(monkeypatch):
    monkeypatch.setenv("REPLAY_DIAGNOSIS", str(FILE))
    diagnosis = receiver.load_replay()
    assert diagnosis["symptom"].startswith("REPLAY, no LLM used: ")
    # scripts/demo.sh injects fault 2 into payments, so these must match.
    assert diagnosis["service"] == "payments"
    assert diagnosis["recommended_action_type"] == "rollout_undo"
