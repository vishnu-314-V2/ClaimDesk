"""PostgreSQL outbox worker and in-memory SSE notification hub."""

import asyncio
import json
import logging

import asyncpg
from sqlalchemy import select

from app.core.config import settings
from app.db.models import OutboxEvent
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)


class NotificationHub:
    """Manage active SSE connections for each user."""

    def __init__(self):
        self.queues = {}

    async def subscribe(self, user_id: str):
        message_queue = asyncio.Queue()
        self.queues.setdefault(user_id, []).append(message_queue)

        try:
            while True:
                yield await message_queue.get()
        finally:
            self.queues[user_id].remove(message_queue)

            if not self.queues[user_id]:
                del self.queues[user_id]

    async def publish(self, user_id: str, message: str):
        """Publish a message to all active connections for a user."""
        for message_queue in list(self.queues.get(user_id, [])):
            await message_queue.put(message)


hub = NotificationHub()


async def process_pending_events():
    """Publish pending outbox events and mark them as processed."""

    async with SessionLocal() as session, session.begin():
        result = await session.execute(
            select(OutboxEvent)
            .where(OutboxEvent.published.is_(False))
            .order_by(OutboxEvent.id)
            .limit(100)
            .with_for_update(skip_locked=True)
        )

        events = result.scalars().all()

        for event in events:
            try:
                payload = json.loads(event.payload)

                user_id = str(payload["employee_id"])
                message = payload["message"]

                await hub.publish(user_id, message)

                event.published = True

            except (json.JSONDecodeError, KeyError, TypeError):
                logger.exception(
                    "Invalid outbox event payload: %s",
                    event.id,
                )
                event.published = True

        if events:
            logger.info("Processed %s outbox events", len(events))


async def run_outbox_listener():
    """Listen for PostgreSQL notifications and process pending events."""

    database_url = settings.DATABASE_URL.replace(
        "postgresql+asyncpg://",
        "postgresql://",
        1,
    )

    while True:
        connection = None

        try:
            connection = await asyncpg.connect(
                 database_url,
                    server_settings={
        "application_name": "claimdesk-outbox-listener"
    },
)
            notification_received = asyncio.Event()

            def notification_callback(
                connection,
                process_id,
                channel,
                payload,
                event=notification_received,
            ):
                event.set()

            await connection.add_listener(
                "claimdesk_outbox",
                notification_callback,
            )

            logger.info("Connected to PostgreSQL outbox listener")

            await process_pending_events()

            while True:
                try:
                    await asyncio.wait_for(
                        notification_received.wait(),
                        timeout=5,
                    )
                except TimeoutError:
                    pass

                notification_received.clear()
                await process_pending_events()

        except asyncio.CancelledError:
            raise

        except Exception:
            logger.exception("Outbox listener failed. Reconnecting...")
            await asyncio.sleep(3)

        finally:
            if connection is not None:
                await connection.close()