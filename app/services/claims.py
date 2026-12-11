"""Database operations and business rules for expense claims."""

import json
from decimal import Decimal

from sqlalchemy import select

from app.db.models import (
    Claim,
    ClaimReceipt,
    DepartmentBudget,
    ExpenseLine,
    OutboxEvent,
    Payment,
)


# Maximum amount allowed for one expense line.
LIMITS = {
    "travel": Decimal("40000.00"),
    "food": Decimal("5000.00"),
    "accommodation": Decimal("15000.00"),
}

# Claims above this amount need additional finance approval.
THRESHOLD = Decimal("25000.00")


def record_outbox_event(db, claim, event_type):
    """Store a structured notification event in the outbox."""

    payload = {
        "claim_id": claim.id,
        "employee_id": claim.employee_id,
        "status": claim.status,
        "message": (
            f"Claim {claim.id} status changed to {claim.status}"
        ),
    }

    db.add(
        OutboxEvent(
            event_type=event_type,
            payload=json.dumps(payload),
        )
    )


def prepare_expenses(data):
    """Validate expense lines and calculate the claim total."""

    total_amount = Decimal("0.00")
    expense_lines = []
    receipt_hashes = set()

    for expense_data in data.expenses:
        category = expense_data.category
        amount = expense_data.amount
        receipt_hash = expense_data.receipt_hash

        if category not in LIMITS:
            raise ValueError("Unknown expense category")

        if amount > LIMITS[category]:
            raise ValueError(
                f"{category} limit exceeded"
            )

        if not receipt_hash:
            raise ValueError("Receipt is required")

        if len(receipt_hash) != 64:
            raise ValueError("Invalid receipt hash")

        total_amount += amount
        receipt_hashes.add(receipt_hash)

        expense_lines.append(
            ExpenseLine(
                category=category,
                description=expense_data.description,
                amount=amount,
            )
        )

    return total_amount, expense_lines, receipt_hashes


async def create_claim(db, user, data):
    """Create a claim with claim-level receipt records."""

    total_amount, expense_lines, receipt_hashes = (
        prepare_expenses(data)
    )

    claim = Claim(
        employee_id=user.id,
        department=user.department,
        status="draft",
        total_amount=total_amount,
    )

    claim.expenses = expense_lines

    # Store each unique receipt only once per claim.
    claim.receipts = [
        ClaimReceipt(receipt_hash=receipt_hash)
        for receipt_hash in receipt_hashes
    ]

    db.add(claim)

    await db.flush()

    return claim


async def replace_claim_expenses(db, claim, data):
    """Replace claim expenses and synchronize claim-level receipts."""

    total_amount, expense_lines, receipt_hashes = (
        prepare_expenses(data)
    )

    existing_receipts = {
        receipt.receipt_hash: receipt
        for receipt in claim.receipts
    }

    # Preserve receipts still referenced by the new expenses.
    claim.receipts[:] = [
        receipt
        for receipt_hash, receipt in existing_receipts.items()
        if receipt_hash in receipt_hashes
    ]

    # Add newly referenced receipts.
    for receipt_hash in receipt_hashes:
        if receipt_hash not in existing_receipts:
            claim.receipts.append(
                ClaimReceipt(
                    receipt_hash=receipt_hash,
                )
            )

    # Replace expense lines.
    claim.expenses.clear()
    claim.expenses.extend(expense_lines)

    claim.total_amount = total_amount

    await db.flush()

    return claim


async def transition(db, claim, action):
    """Move a claim to its next status and record an outbox event."""

    allowed_transitions = {
        "submit": ("draft", "submitted"),
        "approve": ("submitted", "manager_approved"),
        "return": ("submitted", "returned"),
        "reject": (
            ("submitted", "manager_approved"),
            "rejected",
        ),
    }

    if action not in allowed_transitions:
        raise ValueError("Invalid action")

    expected_status, new_status = allowed_transitions[action]

    # Some actions can start from more than one status.
    if isinstance(expected_status, str):
        valid_statuses = (expected_status,)
    else:
        valid_statuses = expected_status

    if claim.status not in valid_statuses:
        raise ValueError(
            f"Cannot {action} from {claim.status}"
        )

    claim.status = new_status

    record_outbox_event(
        db,
        claim,
        f"claim.{action}",
    )

    return claim


async def finance_approve(db, claim):
    """Approve a claim that is above the finance threshold."""

    if claim.total_amount <= THRESHOLD:
        raise ValueError(
            "Finance approval only required above ₹25,000"
        )

    if claim.status != "manager_approved":
        raise ValueError(
            "Manager approval required"
        )

    claim.status = "finance_approved"

    record_outbox_event(
        db,
        claim,
        "claim.finance_approved",
    )

    return claim


async def pay(db, claim, user, idempotency_key):
    """Pay an approved claim while protecting the monthly budget."""

    if user.role != "finance":
        raise PermissionError(
            "Only finance can pay"
        )

    # Check whether this idempotency key was already used.
    existing_payment = await db.scalar(
        select(Payment).where(
            Payment.idempotency_key == idempotency_key
        )
    )

    if existing_payment:
        if existing_payment.claim_id != claim.id:
            raise ValueError(
                "Idempotency key already used for another claim"
            )

        return claim

    # Determine the required approval status.
    if claim.total_amount > THRESHOLD:
        required_status = "finance_approved"
    else:
        required_status = "manager_approved"

    if claim.status != required_status:
        raise ValueError(
            "Claim is not ready for payment"
        )

    claim_month = claim.created_at.strftime("%Y-%m")

    # Lock the department budget row.
    budget = await db.scalar(
        select(DepartmentBudget)
        .where(
            DepartmentBudget.department == claim.department,
            DepartmentBudget.month == claim_month,
        )
        .with_for_update()
    )

    if budget is None:
        raise ValueError(
            "Monthly department budget is not configured"
        )

    new_spent_amount = (
        budget.spent + claim.total_amount
    )

    if new_spent_amount > budget.amount:
        raise ValueError(
            "Department budget exceeded"
        )

    budget.spent = new_spent_amount
    claim.status = "paid"

    db.add(
        Payment(
            claim_id=claim.id,
            idempotency_key=idempotency_key,
            amount=claim.total_amount,
        )
    )

    record_outbox_event(
        db,
        claim,
        "claim.paid",
    )

    return claim