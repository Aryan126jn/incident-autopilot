"""Attacks and mistakes against the bot. No network, no cluster, no LLM."""
import asyncio
import threading
from datetime import timedelta

import pytest
from telegram.error import Conflict

from core import approval
from tests.fake_telegram import Phone
from tests.fakes import DIAGNOSIS
from tools.write import Execution

ROLLBACK = {**DIAGNOSIS, "recommended_action_type": "rollout_undo"}
STRANGERS = [
    (222, 222, "private"),
    (222, 111, "private"),
    (111, 222, "private"),
    (111, 111, "group"),
]


@pytest.fixture(autouse=True)
def owner_id(monkeypatch):
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "111")


@pytest.fixture
def play(policy, audit):
    """Open an incident on a fake phone, then run the scenario."""

    def run(scenario, diagnosis=DIAGNOSIS, rules=None):
        async def main():
            phone = Phone(audit)
            await phone.open(diagnosis, rules or policy, audit)
            await scenario(phone)

        asyncio.run(main())

    return run


# --- Sending --------------------------------------------------------------


def test_buttons_carry_no_values(play):
    async def scenario(phone):
        rows = phone.telegram.sent[0]["reply_markup"].inline_keyboard
        data = [button.callback_data for row in rows for button in row]
        actions = ("apply", "custom", "details", "reject")
        assert data == [f"inc-test|{action}" for action in actions]
        assert all(len(item.encode()) <= 64 for item in data)

    play(scenario)


def test_escalation_is_sent_without_buttons(play, cluster):
    async def scenario(phone):
        assert phone.telegram.sent[0]["reply_markup"] is None
        assert await phone.wait() == "escalated"

    changes = {"recommended_action_type": "escalate", "escalation_reason": "Why"}
    play(scenario, {**DIAGNOSIS, **changes})
    assert cluster.writes == []


# --- Decisions ------------------------------------------------------------


def test_apply_fixes_and_verifies(play, cluster, events):
    async def scenario(phone):
        await phone.tap("apply")
        assert await phone.wait() == "resolved"
        assert "Recovered" in phone.last_text
        assert phone.telegram.edits[-1]["reply_markup"] is None

    play(scenario)
    assert len(cluster.writes) == 1
    assert "--limits=memory=96Mi" in cluster.writes[0]
    assert events("approval")[0]["by"] == "telegram:111"


def test_double_tap_acts_once(play, cluster, events):
    async def scenario(phone):
        await phone.tap("apply")
        await phone.tap("apply")
        await phone.tap("reject")
        assert await phone.wait() == "resolved"

    play(scenario)
    assert len(cluster.writes) == 1
    assert len(events("blocked")) == 2


def test_reject_changes_nothing(play, cluster, events):
    async def scenario(phone):
        await phone.tap("reject")
        assert await phone.wait() == "rejected"
        assert "Rejected" in phone.telegram.edits[-1]["text"]
        await phone.tap("apply")

    play(scenario)
    assert cluster.writes == []
    assert events("approval")[0]["result"] == "rejected"


def test_tap_after_the_deadline_is_refused(play, cluster, monkeypatch):
    async def scenario(phone):
        later = approval.utc_now() + timedelta(minutes=11)
        monkeypatch.setattr("bot.telegram_bot.utc_now", lambda: later)
        await phone.tap("apply")
        assert await phone.wait() == "expired"
        assert "expired" in phone.telegram.answers[-1]

    play(scenario)
    assert cluster.writes == []


def test_incident_expires_by_itself(play, policy, cluster):
    async def scenario(phone):
        assert await phone.wait() == "expired"
        assert "Expired" in phone.telegram.edits[-1]["text"]
        assert phone.telegram.edits[-1]["reply_markup"] is None

    now = {**policy["approval"], "ttl_seconds": 0}
    play(scenario, rules={**policy, "approval": now})
    assert cluster.writes == []


def test_details_decides_nothing(play):
    async def scenario(phone):
        await phone.tap("details")
        assert "fingerprint" in phone.last_text
        assert phone.item.state == "open"

    play(scenario)


# --- Attacks on the buttons -----------------------------------------------


@pytest.mark.parametrize("sender", STRANGERS)
def test_strangers_are_ignored_and_logged_once(sender, play, cluster, events):
    async def scenario(phone):
        await phone.tap("apply", sender=sender)
        await phone.tap("custom", sender=sender)
        await phone.write("128Mi", sender=sender)
        assert len(phone.telegram.sent) == 1
        assert phone.telegram.answers == []
        assert phone.item.state == "open"

    play(scenario)
    assert cluster.writes == []
    assert len(events("blocked")) == 1


@pytest.mark.parametrize(
    ("action", "message_id"),
    [
        ("apply", 999),
        ("confirm", None),
        ("delete", None),
        ("apply:9999Mi", None),
        ("", None),
    ],
)
def test_forged_or_old_buttons_are_refused(
    action, message_id, play, cluster, events
):
    async def scenario(phone):
        await phone.tap(action, message_id)
        assert phone.telegram.answers[-1]
        assert phone.item.state == "open"

    play(scenario)
    assert cluster.writes == []
    assert len(events("blocked")) == 1


def test_unknown_incident_loses_its_buttons(play, cluster):
    async def scenario(phone):
        await phone.tap("apply", 55, incident="inc-from-before-a-restart")
        assert "closed or unknown" in phone.telegram.answers[-1]
        assert phone.telegram.removed == [55]

    play(scenario)
    assert cluster.writes == []


# --- Custom value ---------------------------------------------------------


def test_custom_value_needs_confirmation(play, cluster):
    async def scenario(phone):
        await phone.tap("custom")
        await phone.write("9999Mi")
        assert "Refused" in phone.last_text
        await phone.write("128Mi")
        assert "to 128Mi" in phone.last_text
        assert cluster.writes == []
        await phone.tap("confirm", phone.item.confirm_id)
        assert await phone.wait() == "resolved"

    play(scenario)
    assert "--limits=memory=128Mi" in cluster.writes[0]


@pytest.mark.parametrize(
    "typed",
    [
        "",
        "128",
        "128MB",
        "-5Mi",
        "1e9Gi",
        "999999Gi",
        "64Mi",
        "513Mi",
        "128Mi; rm -rf /",
        "<b>128Mi</b>",
    ],
)
def test_bad_custom_values_are_refused(typed, play, cluster, events):
    async def scenario(phone):
        await phone.tap("custom")
        await phone.write(typed)
        assert "Refused" in phone.last_text
        assert phone.item.confirm_id is None
        assert phone.item.state == "open"

    play(scenario)
    assert cluster.writes == []
    assert len(events("blocked")) == 1


def test_old_confirm_cannot_run_a_newer_value(play, cluster):
    async def scenario(phone):
        await phone.tap("custom")
        await phone.write("128Mi")
        old = phone.item.confirm_id
        await phone.tap("custom")
        await phone.write("160Mi")
        await phone.tap("confirm", old)
        assert "out of date" in phone.telegram.answers[-1]
        assert cluster.writes == []
        await phone.tap("confirm", phone.item.confirm_id)
        assert await phone.wait() == "resolved"

    play(scenario)
    assert len(cluster.writes) == 1
    assert "--limits=memory=160Mi" in cluster.writes[0]


def test_cancel_returns_to_the_recommended_value(play, cluster):
    async def scenario(phone):
        await phone.tap("custom")
        await phone.write("128Mi")
        confirm = phone.item.confirm_id
        await phone.tap("cancel", confirm)
        await phone.tap("confirm", confirm)
        assert cluster.writes == []
        await phone.tap("apply")
        assert await phone.wait() == "resolved"

    play(scenario)
    assert "--limits=memory=96Mi" in cluster.writes[0]


def test_text_nobody_asked_for_does_nothing(play, cluster):
    async def scenario(phone):
        await phone.write("128Mi")
        assert "No incident is waiting" in phone.last_text
        assert phone.item.changed is None

    play(scenario)
    assert cluster.writes == []


def test_rollback_refuses_a_custom_value(play):
    async def scenario(phone):
        await phone.tap("custom")
        assert "no custom value" in phone.telegram.answers[-1]

    play(scenario, ROLLBACK)


# --- When things go wrong -------------------------------------------------


def test_failed_recovery_says_how_to_go_back(play, cluster):
    async def scenario(phone):
        await phone.tap("apply")
        assert await phone.wait() == "not recovered"
        assert "Not recovered" in phone.last_text
        assert "rollout undo" in phone.last_text

    cluster.fix_works = False
    play(scenario)


def test_changed_deployment_blocks_the_fix(play, cluster):
    async def scenario(phone):
        cluster.deployment["metadata"]["generation"] += 1
        await phone.tap("apply")
        assert await phone.wait() == "blocked"
        assert "Nothing was changed" in phone.last_text

    play(scenario)
    assert cluster.writes == []


def test_stopping_the_bot_cancels_open_incidents(play, cluster):
    async def scenario(phone):
        await phone.bot.withdraw_all()
        assert phone.item.outcome == "stopped"

    play(scenario)
    assert cluster.writes == []


def test_fix_finishes_when_telegram_goes_down(play, cluster):
    async def scenario(phone):
        phone.telegram.down = True
        await phone.tap("apply")
        assert await phone.wait() == "resolved"

    play(scenario)
    assert len(cluster.writes) == 1


def test_undelivered_incident_is_closed(policy, audit):
    async def main():
        phone = Phone(audit)
        phone.telegram.down = True
        await phone.open(DIAGNOSIS, policy, audit)
        assert phone.item.outcome == "not delivered"

    asyncio.run(main())


def test_second_poller_is_reported(audit):
    phone = Phone(audit)
    for _ in range(3):
        assert not phone.bot.broken.is_set()
        phone.bot.on_poll_error(Conflict("two pollers"))
    assert phone.bot.broken.is_set()


def test_bot_answers_while_a_fix_is_running(play, monkeypatch):
    release = threading.Event()

    def slow_execute(*_):
        release.wait(5)
        return Execution(False, "fake result")

    async def scenario(phone):
        monkeypatch.setattr("bot.telegram_bot.execute", slow_execute)
        await phone.tap("apply")
        await asyncio.sleep(0.05)
        await phone.tap("details")
        assert "already made" in phone.telegram.answers[-1]
        assert not phone.item.done.is_set()
        release.set()
        assert await phone.wait() == "blocked"

    play(scenario)
