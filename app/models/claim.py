"""Pydantic models for the in-memory claim domain."""

from decimal import Decimal
from enum import Enum
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator


class ExpenseCategory(str, Enum):
    TRAVEL = "travel"
    FOOD = "food"
    ACCOMMODATION = "accommodation"


class ClaimStatus(str, Enum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    MANAGER_APPROVED = "manager_approved"
    FINANCE_APPROVED = "finance_approved"
    PAID = "paid"
    RETURNED = "returned"
    REJECTED = "rejected"


class ExpenseLine(BaseModel):
    category: ExpenseCategory
    description: str = Field(min_length=3, max_length=200)
    amount: Decimal
    receipt_hash: str = Field(min_length=1)

    @field_validator("amount")
    @classmethod
    def validate_amount(cls, amount: Decimal) -> Decimal:
        """Only accept positive finite amounts with at most 2 decimals."""
        if not amount.is_finite() or amount <= 0:
            raise ValueError("Amount must be a positive finite number")

        decimal_places = -amount.as_tuple().exponent
        if decimal_places > 2:
            raise ValueError("Amount cannot have more than two decimal places")

        return amount


class Claim(BaseModel):
    claim_id: str = Field(default_factory=lambda: str(uuid4()))
    employee_id: int
    expense_lines: list[ExpenseLine]
    status: ClaimStatus = ClaimStatus.DRAFT

    @field_validator("employee_id")
    @classmethod
    def validate_employee_id(cls, employee_id: int) -> int:
        """Employee IDs must be positive numbers."""
        if employee_id <= 0:
            raise ValueError("Employee ID must be positive")
        return employee_id

    @model_validator(mode="after")
    def validate_expenses(self):
        """A claim must contain at least one expense line."""
        if not self.expense_lines:
            raise ValueError("At least one expense line is required")
        return self

    @property
    def total_amount(self) -> Decimal:
        """Calculate the total without using floating-point arithmetic."""
        amounts = (line.amount for line in self.expense_lines)
        return sum(amounts, start=Decimal("0.00"))
