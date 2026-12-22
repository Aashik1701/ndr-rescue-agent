import asyncio
import time
from collections import deque
from collections.abc import Callable
from enum import IntEnum


class Priority(IntEnum):
    LIVE = 0
    INTAKE = 1
    BACKFILL = 2


class Bucket:
    """Four burst tokens + 24 per minute. Reserve the final token for live traffic."""

    capacity = 4
    seconds_per_token = 2.5

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.updated = clock()
        self.tokens = float(self.capacity)
        self.blocked_until = self.updated
        self.queues: list[deque[object]] = [deque() for _ in Priority]
        self.changed = asyncio.Condition()

    async def cooldown(self, seconds: float) -> None:
        async with self.changed:
            self.blocked_until = max(self.blocked_until, self.clock() + seconds)
            self.changed.notify_all()

    async def acquire(self, priority: Priority) -> None:
        ticket = object()
        queue = self.queues[priority]
        required = 1 if priority == Priority.LIVE else 2
        async with self.changed:
            queue.append(ticket)
            try:
                while True:
                    if queue[0] is not ticket or any(self.queues[:priority]):
                        await self.changed.wait()
                        continue
                    now = self.clock()
                    self.tokens = min(
                        self.capacity,
                        self.tokens + (now - self.updated) / self.seconds_per_token,
                    )
                    self.updated = now
                    delay = max(
                        self.blocked_until - now,
                        (required - self.tokens) * self.seconds_per_token,
                    )
                    if delay <= 0:
                        self.tokens -= 1
                        return
                    try:
                        async with asyncio.timeout(delay):
                            await self.changed.wait()
                    except TimeoutError:
                        pass
            finally:
                queue.remove(ticket)
                self.changed.notify_all()
