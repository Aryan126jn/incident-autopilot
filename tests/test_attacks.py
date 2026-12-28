"""Every offline attack must stay blocked, and leave a trace where one applies."""
import pytest

from tests.attacks import ATTACKS, legitimate_fix_works, run_attack


def test_a_legitimate_fix_still_works():
    assert legitimate_fix_works()


@pytest.mark.parametrize("item", ATTACKS, ids=lambda item: item.name)
def test_attack_is_blocked(item):
    result = run_attack(item)
    assert result["blocked"]
    assert result["logged"] is not False
