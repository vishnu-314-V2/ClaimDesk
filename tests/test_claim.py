from decimal import Decimal

import pytest

from app.exceptions.claim_exceptions import (
    ApprovalError,
    DuplicateReceiptError,
    ExpenseLimitError,
    InvalidStatusTransitionError,
)
from app.models.claim import (
    Claim,
    ClaimStatus,
    ExpenseCategory,
    ExpenseLine,
)
from app.services.claim_service import ClaimService


def make_claim(
    amount="1000.00",
    category=ExpenseCategory.TRAVEL,
    receipt="receipt-001",
):
    return Claim(
        employee_id=101,
        expense_lines=[
            ExpenseLine(
                category=category,
                description="Business expense",
                amount=Decimal(amount),
                receipt_hash=receipt,
            )
        ],
    )


def test_create_claim():
    service = ClaimService()
    claim = service.create_claim(make_claim())

    assert claim.status == ClaimStatus.DRAFT


def test_calculate_total():
    claim = Claim(
        employee_id=101,
        expense_lines=[
            ExpenseLine(
                category=ExpenseCategory.TRAVEL,
                description="Taxi",
                amount=Decimal("500.00"),
                receipt_hash="receipt-a",
            ),
            ExpenseLine(
                category=ExpenseCategory.FOOD,
                description="Lunch",
                amount=Decimal("300.00"),
                receipt_hash="receipt-b",
            ),
        ],
    )

    assert claim.total_amount == Decimal("800.00")


def test_submit_claim():
    service = ClaimService()
    claim = service.create_claim(make_claim())

    result = service.submit_claim(claim.claim_id)

    assert result.status == ClaimStatus.SUBMITTED


def test_manager_approval():
    service = ClaimService()
    claim = service.create_claim(make_claim())

    service.submit_claim(claim.claim_id)
    result = service.manager_approve(claim.claim_id)

    assert result.status == ClaimStatus.MANAGER_APPROVED


def test_invalid_transition():
    service = ClaimService()
    claim = service.create_claim(make_claim())

    with pytest.raises(InvalidStatusTransitionError):
        service.manager_approve(claim.claim_id)


def test_duplicate_receipt_across_claims():
    service = ClaimService()

    service.create_claim(make_claim(receipt="same-receipt"))

    with pytest.raises(DuplicateReceiptError):
        service.create_claim(make_claim(receipt="same-receipt"))


def test_duplicate_receipt_within_claim():
    service = ClaimService()

    claim = Claim(
        employee_id=101,
        expense_lines=[
            ExpenseLine(
                category=ExpenseCategory.TRAVEL,
                description="Taxi",
                amount=Decimal("500.00"),
                receipt_hash="duplicate",
            ),
            ExpenseLine(
                category=ExpenseCategory.FOOD,
                description="Lunch",
                amount=Decimal("300.00"),
                receipt_hash="duplicate",
            ),
        ],
    )

    with pytest.raises(DuplicateReceiptError):
        service.create_claim(claim)


def test_expense_limit():
    service = ClaimService()

    with pytest.raises(ExpenseLimitError):
        service.create_claim(
            make_claim(
                amount="40000.01",
                category=ExpenseCategory.TRAVEL,
            )
        )


def test_finance_approval_required():
    service = ClaimService()

    claim = make_claim(
        amount="13000.00",
        category=ExpenseCategory.TRAVEL,
    )

    second_expense = claim.expense_lines[0].model_copy(
        update={
            "amount": Decimal("13000.00"),
            "receipt_hash": "receipt-002",
        }
    )

    claim = claim.model_copy(
        update={
            "expense_lines": [
                claim.expense_lines[0],
                second_expense,
            ]
        }
    )

    claim = service.create_claim(claim)

    assert claim.total_amount == Decimal("26000.00")

    service.submit_claim(claim.claim_id)
    service.manager_approve(claim.claim_id)

    approved = service.finance_approve(claim.claim_id)

    assert approved.status == ClaimStatus.FINANCE_APPROVED


def test_finance_approval_not_required():
    service = ClaimService()

    claim = service.create_claim(
        make_claim(amount="2000.00")
    )

    service.submit_claim(claim.claim_id)
    service.manager_approve(claim.claim_id)

    with pytest.raises(ApprovalError):
        service.finance_approve(claim.claim_id)


def test_finance_can_pay():
    service = ClaimService()

    claim = service.create_claim(
        make_claim(amount="2000.00")
    )

    service.submit_claim(claim.claim_id)
    service.manager_approve(claim.claim_id)

    result = service.pay_claim(
        claim.claim_id,
        role="finance",
    )

    assert result.status == ClaimStatus.PAID


def test_employee_cannot_pay():
    service = ClaimService()

    claim = service.create_claim(make_claim())

    service.submit_claim(claim.claim_id)
    service.manager_approve(claim.claim_id)

    with pytest.raises(ApprovalError):
        service.pay_claim(
            claim.claim_id,
            role="employee",
        )


def test_reject_claim():
    service = ClaimService()

    claim = service.create_claim(make_claim())
    service.submit_claim(claim.claim_id)

    result = service.reject_claim(claim.claim_id)

    assert result.status == ClaimStatus.REJECTED


def test_return_claim():
    service = ClaimService()

    claim = service.create_claim(make_claim())
    service.submit_claim(claim.claim_id)

    result = service.return_claim(claim.claim_id)

    assert result.status == ClaimStatus.RETURNED


def test_invalid_expense_amount():
    with pytest.raises(ValueError):
        ExpenseLine(
            category=ExpenseCategory.FOOD,
            description="Lunch",
            amount=Decimal(-100),
            receipt_hash="receipt-invalid",
        )


def test_empty_expense_lines():
    with pytest.raises(ValueError):
        Claim(
            employee_id=101,
            expense_lines=[],
        )