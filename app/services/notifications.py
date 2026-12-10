"""In-memory notification hub used by the current SSE endpoint.

This hub is useful for local demonstrations. It is not durable: messages are
lost when the application stops. The PostgreSQL outbox is the durable record.
"""

import asyncio
from collections import defaultdict


class NotificationHub:
    """Keep one async message queue for each connected user."""

    def __init__(self):
        self.queues = defaultdict(list)

    async def subscribe(self, user_id: str):
        """Create a queue and yield messages until the client disconnects."""
        message_queue = asyncio.Queue()
        self.queues[user_id].append(message_queue)

        try:
            while True:
                message = await message_queue.get()
                yield message
        finally:
            # Remove the queue so disconnected clients are not retained.
            self.queues[user_id].remove(message_queue)
            if not self.queues[user_id]:
                del self.queues[user_id]

    async def publish(self, user_id: str, message: str):
        """Send a message to every active connection for this user."""
        active_queues = list(self.queues[user_id])
        for message_queue in active_queues:
            await message_queue.put(message)


hub = NotificationHub()


async def background_notification(
    claim_id: str,
    user_id: str,
    status: str,
):
    message = (
        f"Claim {claim_id} status changed to {status}"
    )
    await hub.publish(user_id, message)
