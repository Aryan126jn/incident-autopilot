"""An approval works once, in time, for one exact action."""
from dataclasses import replace
from datetime import timedelta

import pytest

from core import approval
from core.approval import ApprovalError, use_approval
from tests.fakes import FIX


def test_valid_approval_works_once(approve):
    given = approve(FIX)
    use_approval(given, FIX)
    with pytest.raises(ApprovalError, match="already used"):
        use_approval(given, FIX)


@pytest.mark.parametrize("fake", [None, "yes", True, {"approved": True}])
def test_missing_or_fake_approval_is_refused(fake):
    with pytest.raises(ApprovalError, match="no approval"):
        use_approval(fake, FIX)


def test_forged_approval_is_refused(approve):
    with pytest.raises(ApprovalError, match="never issued"):
        use_approval(replace(approve(FIX), approval_id="forged"), FIX)


def test_extended_approval_is_refused(approve):
    given = approve(FIX)
    longer = replace(given, expires_at=given.expires_at + timedelta(days=1))
    with pytest.raises(ApprovalError, match="altered"):
        use_approval(longer, FIX)


@pytest.mark.parametrize(
    "change", [{"value": "112Mi"}, {"name": "cart"}, {"base_generation": 6}]
)
def test_approval_for_another_action_is_refused(approve, change):
    given = approve(FIX)
    with pytest.raises(ApprovalError, match="different action"):
        use_approval(given, replace(FIX, **change))
    # The failed attempt used it up, so it cannot be tried again.
    with pytest.raises(ApprovalError, match="already used"):
        use_approval(given, FIX)


def test_expired_approval_is_refused(approve, monkeypatch):
    given = approve(FIX)
    monkeypatch.setattr(approval, "utc_now", lambda: given.expires_at)
    with pytest.raises(ApprovalError, match="expired"):
        use_approval(given, FIX)


def test_a_late_yes_gives_no_approval(approve, events):
    assert approve(FIX, minutes=-1) is None
    assert events("approval")[0]["result"] == "expired"


def test_a_script_cannot_approve(audit):
    # Tests have no real terminal, so this is the situation of any script.
    deadline = approval.utc_now() + timedelta(minutes=10)
    with pytest.raises(ApprovalError, match="interactive terminal"):
        approval.approve_in_terminal(FIX, deadline, audit)
