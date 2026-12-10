"""Simple in-memory notifier for the Python domain layer."""

import asyncio
from collections import defaultdict


class NotificationHub:
    """Send messages to subscribers grouped by user ID."""

    def __init__(self):
        self.subscribers = defaultdict(list)

    async def subscribe(self, user_id: int):
        """Wait for messages for one user."""
        message_queue = asyncio.Queue()
        self.subscribers[user_id].append(message_queue)

        try:
            while True:
                yield await message_queue.get()
        finally:
            self.subscribers[user_id].remove(message_queue)
            if not self.subscribers[user_id]:
                del self.subscribers[user_id]

    async def publish(self, user_id: int, message: str):
        """Send a message to all active subscribers for one user."""
        for message_queue in list(self.subscribers[user_id]):
            await message_queue.put(message)


hub = NotificationHub()
