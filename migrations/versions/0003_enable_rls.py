"""Enable row-level security for claims and expense lines."""

from alembic import op

revision = "0003_enable_rls"
down_revision = "0002_outbox_notify"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE claims ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE claims FORCE ROW LEVEL SECURITY")

    op.execute("""
        CREATE POLICY claims_access_policy ON claims
        USING (
            current_setting('app.user_role', true) IN ('manager', 'finance')
            OR (
                current_setting('app.user_role', true) = 'employee'
                AND employee_id =
                    NULLIF(current_setting('app.user_id', true), '')::integer
            )
        )
        WITH CHECK (
            current_setting('app.user_role', true) IN ('manager', 'finance')
            OR (
                current_setting('app.user_role', true) = 'employee'
                AND employee_id =
                    NULLIF(current_setting('app.user_id', true), '')::integer
            )
        )
    """)

    op.execute(
        "ALTER TABLE expense_lines ENABLE ROW LEVEL SECURITY"
    )
    op.execute(
        "ALTER TABLE expense_lines FORCE ROW LEVEL SECURITY"
    )

    op.execute("""
        CREATE POLICY expense_lines_access_policy ON expense_lines
        USING (
            EXISTS (
                SELECT 1 FROM claims
                WHERE claims.id = expense_lines.claim_id
            )
        )
        WITH CHECK (
            EXISTS (
                SELECT 1 FROM claims
                WHERE claims.id = expense_lines.claim_id
            )
        )
    """)


def downgrade():
    op.execute(
        "DROP POLICY IF EXISTS expense_lines_access_policy ON expense_lines"
    )
    op.execute("ALTER TABLE expense_lines NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE expense_lines DISABLE ROW LEVEL SECURITY")

    op.execute("DROP POLICY IF EXISTS claims_access_policy ON claims")
    op.execute("ALTER TABLE claims NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE claims DISABLE ROW LEVEL SECURITY")
