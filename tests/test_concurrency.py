import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import delete, or_, select, text

from app.db.models import (
    Claim,
    DepartmentBudget,
    OutboxEvent,
    Payment,
    User,
)
from app.db.session import SessionLocal
from app.services.claims import pay


async def set_finance_rls_context(db, finance):
    """Set transaction-local PostgreSQL RLS context."""

    await db.execute(
        text("""
            SELECT
                set_config('app.user_id', :user_id, true),
                set_config('app.user_role', :user_role, true)
        """),
        {
            "user_id": str(finance.id),
            "user_role": finance.role,
        },
    )


async def _run_concurrent_budget_safety():
    department = f"CONCURRENCY_TEST_{uuid4().hex[:8]}"

    month = datetime.now(UTC).strftime("%Y-%m")

    claim_ids = [
        str(uuid4()),
        str(uuid4()),
    ]

    async with SessionLocal() as db:
        finance = await db.get(User, 3)

        assert finance is not None
        assert finance.role == "finance"

        # Establish RLS context before inserting claims.
        await set_finance_rls_context(db, finance)

        db.add(
            DepartmentBudget(
                department=department,
                month=month,
                amount=Decimal("100.00"),
                spent=Decimal("0.00"),
            )
        )

        for claim_id in claim_ids:
            db.add(
                Claim(
                    id=claim_id,
                    employee_id=1,
                    department=department,
                    status="manager_approved",
                    total_amount=Decimal("80.00"),
                    created_at=datetime.now(UTC),
                )
            )

        await db.commit()

    async def attempt_payment(claim_id, key):
        async with SessionLocal() as db:
            try:
                finance = await db.get(User, 3)

                assert finance is not None

                # Each concurrent transaction needs its own RLS context.
                await set_finance_rls_context(db, finance)

                claim = await db.get(Claim, claim_id)

                assert claim is not None

                await pay(
                    db,
                    claim,
                    finance,
                    key,
                )

                await db.commit()

                return "SUCCESS"

            except ValueError as error:
                await db.rollback()

                return f"REJECTED: {error}"

            except Exception:
                await db.rollback()
                raise

    try:
        results = await asyncio.gather(
            attempt_payment(
                claim_ids[0],
                f"concurrency-{uuid4()}",
            ),
            attempt_payment(
                claim_ids[1],
                f"concurrency-{uuid4()}",
            ),
        )

        print("\nCONCURRENT PAYMENT RESULTS:")

        for result in results:
            print(result)

        assert results.count("SUCCESS") == 1

        assert sum(
            result.startswith("REJECTED")
            for result in results
        ) == 1

        async with SessionLocal() as db:
            finance = await db.get(User, 3)

            assert finance is not None

            await set_finance_rls_context(db, finance)

            budget = await db.scalar(
                select(DepartmentBudget).where(
                    DepartmentBudget.department == department,
                    DepartmentBudget.month == month,
                )
            )

            assert budget is not None
            assert budget.spent == Decimal("80.00")

            print(f"\nFinal budget spent: {budget.spent}")
            print("CONCURRENCY TEST PASSED")

    finally:
        async with SessionLocal() as db:
            finance = await db.get(User, 3)

            assert finance is not None

            # Cleanup also runs under the correct RLS context.
            await set_finance_rls_context(db, finance)

            await db.execute(
                delete(OutboxEvent).where(
                    or_(
                        *[
                            OutboxEvent.payload.contains(
                                f'"claim_id": "{claim_id}"'
                            )
                            for claim_id in claim_ids
                        ]
                    )
                )
            )

            await db.execute(
                delete(Payment).where(
                    Payment.claim_id.in_(claim_ids)
                )
            )

            await db.execute(
                delete(Claim).where(
                    Claim.id.in_(claim_ids)
                )
            )

            await db.execute(
                delete(DepartmentBudget).where(
                    DepartmentBudget.department == department
                )
            )

            await db.commit()


def test_postgres_concurrent_budget_safety():
    asyncio.run(_run_concurrent_budget_safety())