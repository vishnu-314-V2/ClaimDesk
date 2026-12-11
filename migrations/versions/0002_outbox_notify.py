"""Add PostgreSQL notifications for outbox events."""

from alembic import op

revision = "0002_outbox_notify"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE OR REPLACE FUNCTION notify_claimdesk_outbox()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            PERFORM pg_notify('claimdesk_outbox', NEW.id::text);
            RETURN NEW;
        END;
        $$;
    """)

    op.execute("""
        CREATE TRIGGER trg_outbox_events_notify
        AFTER INSERT ON outbox_events
        FOR EACH ROW
        EXECUTE FUNCTION notify_claimdesk_outbox();
    """)


def downgrade():
    op.execute("""
        DROP TRIGGER IF EXISTS trg_outbox_events_notify
        ON outbox_events;
    """)
    op.execute("""
        DROP FUNCTION IF EXISTS notify_claimdesk_outbox();
    """)
