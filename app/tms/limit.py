import asyncio
import time
from collections import deque
from collections.abc import Callable
from enum import IntEnum


class Priority(IntEnum):
    LIVE = 0
    # Requests a customer already confirmed, and STOP, retried by the worker.
    RECOVERY = 1
    INTAKE = 2
    BACKFILL = 3


class Bucket:
    """Four burst tokens + 24 per minute. Reserve the final token for live traffic."""

    live_burst = 4
    recovery_burst = 3
    intake_burst = 3
    capacity = 4
    seconds_per_token = 2.5

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.updated = clock()
        self.tokens = float(self.capacity)
        self.blocked_until = self.updated
        self.queues: list[deque[object]] = [deque() for _ in Priority]
        self.changed = asyncio.Condition()
        self.live_run = 0
        self.recovery_run = 0
        self.intake_run = 0

    def _next(self) -> Priority:
        live, recovery, intake, backfill = self.queues
        if live and (
            self.live_run < self.live_burst or not (recovery or intake or backfill)
        ):
            return Priority.LIVE
        if recovery and (
            self.recovery_run < self.recovery_burst or not (intake or backfill)
        ):
            return Priority.RECOVERY
        if intake and (self.intake_run < self.intake_burst or not backfill):
            return Priority.INTAKE
        return Priority.BACKFILL

    def _grant(self, priority: Priority) -> None:
        _, recovery, intake, backfill = self.queues
        if priority == Priority.LIVE:
            waiting = recovery or intake or backfill
            self.live_run = self.live_run + 1 if waiting else 0
            return
        self.live_run = 0
        if priority == Priority.RECOVERY:
            waiting = intake or backfill
            self.recovery_run = self.recovery_run + 1 if waiting else 0
            return
        self.recovery_run = 0
        self.intake_run = (
            self.intake_run + 1 if priority == Priority.INTAKE and backfill else 0
        )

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
            self.changed.notify_all()
            try:
                while True:
                    if queue[0] is not ticket or self._next() != priority:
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
                        self._grant(priority)
                        return
                    try:
                        async with asyncio.timeout(delay):
                            await self.changed.wait()
                    except TimeoutError:
                        pass
            finally:
                queue.remove(ticket)
                self.changed.notify_all()
