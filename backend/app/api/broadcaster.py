from __future__ import annotations

import asyncio


class Broadcaster:
    """In-process fan-out of event dicts to all subscribed async queues."""

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue] = set()

    async def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    async def publish(self, event: dict) -> None:
        for q in list(self._subscribers):
            await q.put(event)

    def publish_threadsafe(self, event: dict, loop: asyncio.AbstractEventLoop) -> None:
        """Publish from a non-async thread (e.g. the scheduler) onto `loop`."""
        for q in list(self._subscribers):
            loop.call_soon_threadsafe(q.put_nowait, event)
