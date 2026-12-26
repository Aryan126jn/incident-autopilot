"""Who can approve from Telegram, and what that approval is good for."""
from datetime import timedelta

import pytest

from core.approval import ApprovalError, approve_in_telegram, use_approval, utc_now
from core.identity import TelegramUser, is_allowed
from tests.fakes import FIX, UNDO

OWNER = TelegramUser(111, 111, "private")
STRANGERS = [
    TelegramUser(222, 222, "private"),
    TelegramUser(222, 111, "private"),
    TelegramUser(111, 222, "private"),
    TelegramUser(111, 111, "group"),
    None,
    "111",
]


@pytest.fixture(autouse=True)
def owner_id(monkeypatch):
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "111")


def in_minutes(minutes: int):
    return utc_now() + timedelta(minutes=minutes)


def test_owner_is_allowed():
    assert is_allowed(OWNER)


@pytest.mark.parametrize("user", STRANGERS)
def test_stranger_cannot_create_an_approval(user, audit, events):
    with pytest.raises(ApprovalError):
        approve_in_telegram(FIX, in_minutes(10), audit, user)
    assert len(events("blocked")) == 1
    assert events("approval") == []


@pytest.mark.parametrize("setting", ["", "abc", "0", "-100123"])
def test_bad_setting_allows_nobody(setting, monkeypatch):
    monkeypatch.setenv("TELEGRAM_CHAT_ID", setting)
    assert not is_allowed(OWNER)


def test_approval_names_the_person_and_works_once(audit, events):
    approval = approve_in_telegram(FIX, in_minutes(10), audit, OWNER)
    assert events("approval")[0]["by"] == "telegram:111"
    use_approval(approval, FIX)
    with pytest.raises(ApprovalError, match="already used"):
        use_approval(approval, FIX)


def test_approval_is_only_for_the_shown_action(audit):
    approval = approve_in_telegram(FIX, in_minutes(10), audit, OWNER)
    with pytest.raises(ApprovalError, match="different action"):
        use_approval(approval, UNDO)


def test_late_tap_gives_no_approval(audit, events):
    assert approve_in_telegram(FIX, in_minutes(-1), audit, OWNER) is None
    assert events("approval")[0]["result"] == "expired"
