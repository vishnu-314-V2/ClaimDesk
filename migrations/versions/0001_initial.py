"""Create the initial ClaimDesk database tables."""

import sqlalchemy as sa
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    """Create users, budgets, claims, expenses, payments and outbox tables."""
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("department", sa.String(100), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column(
            "role",
            sa.String(20),
            nullable=False,
            server_default="employee",
        ),
        sa.Column(
            "failed_logins",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("locked_until", sa.DateTime(timezone=True)),
    )

    op.create_table(
        "department_budgets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("department", sa.String(100), nullable=False),
        sa.Column("month", sa.String(7), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column(
            "spent",
            sa.Numeric(12, 2),
            nullable=False,
            server_default="0",
        ),
        sa.UniqueConstraint(
            "department",
            "month",
            name="uq_budget_month",
        ),
        sa.CheckConstraint(
            "amount >= 0 AND spent >= 0",
            name="ck_budget_nonnegative",
        ),
    )

    op.create_table(
        "claims",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "employee_id",
            sa.Integer(),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column("department", sa.String(100), nullable=False),
        sa.Column(
            "status",
            sa.String(30),
            nullable=False,
            server_default="draft",
        ),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "total_amount > 0",
            name="ck_claim_total_positive",
        ),
    )
    op.create_index(
        "ix_claim_employee_created",
        "claims",
        ["employee_id", "created_at"],
    )
    op.create_index(
        "ix_claim_status_created",
        "claims",
        ["status", "created_at"],
    )

    op.create_table(
        "expense_lines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "claim_id",
            sa.String(36),
            sa.ForeignKey("claims.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("description", sa.String(200), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("receipt_hash", sa.String(64), nullable=False),
        sa.UniqueConstraint("receipt_hash", name="uq_receipt_hash"),
        sa.CheckConstraint("amount > 0", name="ck_expense_positive"),
    )
    op.create_index(
        "ix_expense_lines_claim_id",
        "expense_lines",
        ["claim_id"],
    )

    op.create_table(
        "payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "claim_id",
            sa.String(36),
            sa.ForeignKey("claims.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("idempotency_key", sa.String(100), nullable=False, unique=True),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "outbox_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "published",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.create_index(
        "ix_outbox_events_published",
        "outbox_events",
        ["published"],
    )


def downgrade():
    """Remove tables in reverse dependency order."""
    op.drop_table("outbox_events")
    op.drop_table("payments")
    op.drop_table("expense_lines")
    op.drop_table("claims")
    op.drop_table("department_budgets")
    op.drop_table("users")
