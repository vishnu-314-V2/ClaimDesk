"""Expense category limits for the in-memory claim domain."""

from decimal import Decimal

from app.exceptions.claim_exceptions import ExpenseLimitError
from app.models.claim import ExpenseCategory, ExpenseLine

EXPENSE_LIMITS = {
    ExpenseCategory.TRAVEL: Decimal("40000.00"),
    ExpenseCategory.FOOD: Decimal("5000.00"),
    ExpenseCategory.ACCOMMODATION: Decimal("15000.00"),
}


def validate_expense_policy(expense: ExpenseLine) -> None:
    """Raise an error when an expense is above its category limit."""
    limit = EXPENSE_LIMITS[expense.category]

    if expense.amount > limit:
        raise ExpenseLimitError(
            f"{expense.category.value} limit is ₹{limit}"
        )
