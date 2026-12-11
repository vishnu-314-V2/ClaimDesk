"""SQLAlchemy table definitions used by ClaimDesk."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def current_time() -> datetime:
    """Return the current time with timezone information."""
    return datetime.now(UTC)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    full_name: Mapped[str] = mapped_column(String(120))
    department: Mapped[str] = mapped_column(String(100), default="General")
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="employee")
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


class DepartmentBudget(Base):
    __tablename__ = "department_budgets"

    __table_args__ = (
        UniqueConstraint("department", "month", name="uq_budget_month"),
        CheckConstraint(
            "amount >= 0 AND spent >= 0",
            name="ck_budget_nonnegative",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    department: Mapped[str] = mapped_column(String(100))
    month: Mapped[str] = mapped_column(String(7))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    spent: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        default=Decimal("0.00"),
    )


class Claim(Base):
    __tablename__ = "claims"

    __table_args__ = (
        CheckConstraint("total_amount > 0", name="ck_claim_total_positive"),
        Index("ix_claim_employee_created", "employee_id", "created_at"),
        Index("ix_claim_status_created", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid4()),
    )

    employee_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
    )

    department: Mapped[str] = mapped_column(String(100))

    status: Mapped[str] = mapped_column(
        String(30),
        default="draft",
    )

    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_time,
    )

    expenses: Mapped[list["ExpenseLine"]] = relationship(
        back_populates="claim",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    receipts: Mapped[list["ClaimReceipt"]] = relationship(
        back_populates="claim",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class ExpenseLine(Base):
    __tablename__ = "expense_lines"

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_expense_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    claim_id: Mapped[str] = mapped_column(
        ForeignKey("claims.id", ondelete="CASCADE"),
        index=True,
    )

    category: Mapped[str] = mapped_column(String(30))
    description: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))

    claim: Mapped[Claim] = relationship(back_populates="expenses")


class ClaimReceipt(Base):
    __tablename__ = "claim_receipts"

    __table_args__ = (
        UniqueConstraint(
            "receipt_hash",
            name="uq_claim_receipts_receipt_hash",
        ),
        Index("ix_claim_receipts_claim_id", "claim_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    claim_id: Mapped[str] = mapped_column(
        ForeignKey("claims.id", ondelete="CASCADE"),
    )

    receipt_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    claim: Mapped[Claim] = relationship(back_populates="receipts")


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)

    claim_id: Mapped[str] = mapped_column(
        ForeignKey("claims.id"),
        unique=True,
    )

    idempotency_key: Mapped[str] = mapped_column(
        String(100),
        unique=True,
    )

    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_time,
    )


class OutboxEvent(Base):
    __tablename__ = "outbox_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_type: Mapped[str] = mapped_column(String(100))
    payload: Mapped[str] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=current_time,
    )

    published: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        index=True,
    )