import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import delete, select

from app.db.models import Claim, DepartmentBudget, OutboxEvent, Payment, User
from app.db.session import SessionLocal
from app.services.claims import pay


async def _run_concurrent_budget_safety():
    department = f"CONCURRENCY_TEST_{uuid4().hex[:8]}"
    month = datetime.now(UTC).strftime("%Y-%m")
    claim_ids = [str(uuid4()), str(uuid4())]

    async with SessionLocal() as db:
        finance = await db.get(User, 3)
        assert finance is not None
        assert finance.role == "finance"

        db.add(DepartmentBudget(
            department=department,
            month=month,
            amount=Decimal("100.00"),
            spent=Decimal("0.00"),
        ))

        for claim_id in claim_ids:
            db.add(Claim(
                id=claim_id,
                employee_id=1,
                department=department,
                status="manager_approved",
                total_amount=Decimal("80.00"),
                created_at=datetime.now(UTC),
            ))

        await db.commit()

    async def attempt_payment(claim_id, key):
        async with SessionLocal() as db:
            try:
                claim = await db.get(Claim, claim_id)
                finance = await db.get(User, 3)

                await pay(db, claim, finance, key)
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
            attempt_payment(claim_ids[0], f"concurrency-{uuid4()}"),
            attempt_payment(claim_ids[1], f"concurrency-{uuid4()}"),
        )

        print("\nCONCURRENT PAYMENT RESULTS:")
        for result in results:
            print(result)

        assert results.count("SUCCESS") == 1
        assert sum(result.startswith("REJECTED") for result in results) == 1

        async with SessionLocal() as db:
            budget = await db.scalar(
                select(DepartmentBudget).where(
                    DepartmentBudget.department == department,
                    DepartmentBudget.month == month,
                )
            )

            assert budget.spent == Decimal("80.00")
            print(f"\nFinal budget spent: {budget.spent}")
            print("CONCURRENCY TEST PASSED")

    finally:
        async with SessionLocal() as db:
            await db.execute(
                delete(OutboxEvent).where(
                    OutboxEvent.payload.in_(claim_ids)
                )
            )
            await db.execute(
                delete(Payment).where(Payment.claim_id.in_(claim_ids))
            )
            await db.execute(
                delete(Claim).where(Claim.id.in_(claim_ids))
            )
            await db.execute(
                delete(DepartmentBudget).where(
                    DepartmentBudget.department == department
                )
            )
            await db.commit()


def test_postgres_concurrent_budget_safety():
    asyncio.run(_run_concurrent_budget_safety())
