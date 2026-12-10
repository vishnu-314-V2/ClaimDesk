"""Database operations and business rules for expense claims."""

from decimal import Decimal

from sqlalchemy import select

from app.db.models import (
    Claim,
    DepartmentBudget,
    ExpenseLine,
    OutboxEvent,
    Payment,
)

# Maximum amount allowed for one expense line in each category.
LIMITS = {
    "travel": Decimal("40000.00"),
    "food": Decimal("5000.00"),
    "accommodation": Decimal("15000.00"),
}

# Claims above this amount need an additional finance approval.
THRESHOLD = Decimal("25000.00")


async def create_claim(db, user, data):
    """Validate expense lines and add a new claim to the database session."""
    total_amount = Decimal("0.00")
    expense_lines = []

    for expense_data in data.expenses:
        category = expense_data.category
        amount = expense_data.amount

        if category not in LIMITS:
            raise ValueError("Unknown expense category")

        if amount > LIMITS[category]:
            raise ValueError(f"{category} limit exceeded")

        total_amount += amount
        expense_lines.append(ExpenseLine(**expense_data.model_dump()))

    claim = Claim(
        employee_id=user.id,
        department=user.department,
        status="draft",
        total_amount=total_amount,
    )
    claim.expenses = expense_lines

    db.add(claim)
    await db.flush()
    return claim


async def transition(db, claim, action):
    """Move a claim to its next status and record an outbox event."""
    allowed_transitions = {
        "submit": ("draft", "submitted"),
        "approve": ("submitted", "manager_approved"),
        "return": ("submitted", "returned"),
        "reject": (("submitted", "manager_approved"), "rejected"),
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
        raise ValueError(f"Cannot {action} from {claim.status}")

    claim.status = new_status
    db.add(
        OutboxEvent(
            event_type=f"claim.{action}",
            payload=claim.id,
        )
    )
    return claim


async def finance_approve(db, claim):
    """Approve a claim that is above the finance approval threshold."""
    if claim.total_amount <= THRESHOLD:
        raise ValueError("Finance approval only required above ₹25,000")

    if claim.status != "manager_approved":
        raise ValueError("Manager approval required")

    claim.status = "finance_approved"
    db.add(
        OutboxEvent(
            event_type="claim.finance_approved",
            payload=claim.id,
        )
    )
    return claim


async def pay(db, claim, user, idempotency_key):
    """Pay an approved claim while protecting the monthly department budget."""
    if user.role != "finance":
        raise PermissionError("Only finance can pay")

    # If this key was already used for this claim, return safely.
    existing_payment = await db.scalar(
        select(Payment).where(Payment.idempotency_key == idempotency_key)
    )
    if existing_payment:
        if existing_payment.claim_id != claim.id:
            raise ValueError("Idempotency key already used for another claim")
        return claim

    # Large claims need finance approval; smaller claims need manager approval.
    if claim.total_amount > THRESHOLD:
        required_status = "finance_approved"
    else:
        required_status = "manager_approved"

    if claim.status != required_status:
        raise ValueError("Claim is not ready for payment")

    claim_month = claim.created_at.strftime("%Y-%m")

    # Lock the budget row so two payments cannot spend the same balance.
    budget = await db.scalar(
        select(DepartmentBudget)
        .where(
            DepartmentBudget.department == claim.department,
            DepartmentBudget.month == claim_month,
        )
        .with_for_update()
    )

    if budget is None:
        raise ValueError("Monthly department budget is not configured")

    new_spent_amount = budget.spent + claim.total_amount
    if new_spent_amount > budget.amount:
        raise ValueError("Department budget exceeded")

    budget.spent = new_spent_amount
    claim.status = "paid"

    db.add(
        Payment(
            claim_id=claim.id,
            idempotency_key=idempotency_key,
            amount=claim.total_amount,
        )
    )
    db.add(
        OutboxEvent(
            event_type="claim.paid",
            payload=claim.id,
        )
    )

    return claim
