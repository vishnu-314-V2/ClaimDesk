"""Move receipt hashes from expense lines to claims."""

from alembic import op
import sqlalchemy as sa


revision = "0004_claim_receipts"
down_revision = "0003_enable_rls"
branch_labels = None
depends_on = None


def upgrade():
    # 1. Create claim-level receipt storage.
    op.create_table(
        "claim_receipts",
        sa.Column(
            "id",
            sa.Integer(),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column(
            "claim_id",
            sa.String(36),
            sa.ForeignKey(
                "claims.id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "receipt_hash",
            sa.String(64),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "receipt_hash",
            name="uq_claim_receipts_receipt_hash",
        ),
    )

    # 2. Create claim ID index.
    op.create_index(
        "ix_claim_receipts_claim_id",
        "claim_receipts",
        ["claim_id"],
    )

    # 3. Copy all existing receipt hashes.
    # Existing receipt hashes are globally unique.
    op.execute("""
        INSERT INTO claim_receipts (claim_id, receipt_hash)
        SELECT DISTINCT claim_id, receipt_hash
        FROM expense_lines
        WHERE receipt_hash IS NOT NULL
    """)

    # 4. Enable RLS on the new table.
    op.execute(
        "ALTER TABLE claim_receipts ENABLE ROW LEVEL SECURITY"
    )

    op.execute(
        "ALTER TABLE claim_receipts FORCE ROW LEVEL SECURITY"
    )

    # 5. Apply the same claim ownership protection.
    op.execute("""
        CREATE POLICY claim_receipts_access_policy
        ON claim_receipts
        USING (
            EXISTS (
                SELECT 1
                FROM claims
                WHERE claims.id = claim_receipts.claim_id
            )
        )
        WITH CHECK (
            EXISTS (
                SELECT 1
                FROM claims
                WHERE claims.id = claim_receipts.claim_id
            )
        )
    """)

    # 6. Remove the old unique constraint.
    op.drop_constraint(
        "uq_receipt_hash",
        "expense_lines",
        type_="unique",
    )

    # 7. Remove receipt_hash from expense_lines.
    op.drop_column(
        "expense_lines",
        "receipt_hash",
    )


def downgrade():
    raise RuntimeError(
        "This migration cannot be safely downgraded because "
        "claim-level receipts cannot always be represented "
        "by the previous expense-level receipt schema."
    )