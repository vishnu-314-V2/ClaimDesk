"""Tests for finance approval and expense category limits."""

from decimal import Decimal

import pytest

from app.services.claims import LIMITS, THRESHOLD


def test_finance_threshold():
    assert THRESHOLD == Decimal("25000.00")


def test_threshold_boundary():
    assert not Decimal("25000.00") > THRESHOLD
    assert Decimal("25000.01") > THRESHOLD


@pytest.mark.parametrize(
    "category, amount, is_valid",
    [
        ("travel", Decimal("40000.00"), True),
        ("travel", Decimal("40000.01"), False),
        ("food", Decimal("5000.00"), True),
        ("food", Decimal("5000.01"), False),
        ("accommodation", Decimal("15000.00"), True),
        ("accommodation", Decimal("15000.01"), False),
    ],
)
def test_expense_category_policy(category, amount, is_valid):
    is_within_limit = amount <= LIMITS[category]
    assert is_within_limit is is_valid
