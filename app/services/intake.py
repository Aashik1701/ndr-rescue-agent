import asyncio
import json
import logging
import time
from collections import deque
from datetime import timedelta

from cryptography.fernet import InvalidToken
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from app.agent.machine import Session, State
from app.config.brands import policy_for
from app.services.channel import dispatch
from app.services.conversations import Conversations, chats, events, operations
from app.services.retention import purge
from app.tms.client import TmsError
from app.tms.contracts import Ndr
from app.tms.identity import tenant_hash
from app.tms.limit import Priority

log = logging.getLogger(__name__)


class Intake:
    fresh_burst = 3
    contact_window = timedelta(minutes=30)
    delivery_batch = 50

    def __init__(self, service: Conversations, key: str):
        self.service = service
        self.key = key
        self.tenant = tenant_hash(key)
        self.pending: dict[str, Ndr] = {}
        self.fresh: deque[str] = deque()
        self.older: deque[str] = deque()
        self.fresh_run = 0
        self.delivery_cursor = None
        self.sync = "Starting" if key else "Disabled"
        self.wake = asyncio.Event()
        self.beat = time.monotonic()
        self.retention: timedelta | None = None

    async def hydrate(self):
        """Project pre-migration encrypted sessions without sending retroactive messages."""
        svc = self.service
        async with svc.engine.begin() as conn:
            rows = (
                await conn.execute(select(chats).where(chats.c.received.is_(None)))
            ).all()
            for row in rows:
                session = Session.model_validate_json(svc.cipher.decrypt(row.sealed))
                history = (
                    await conn.execute(
                        select(events)
                        .where(events.c.conversation == row.id)
                        .order_by(events.c.id)
                    )
                ).all()
                ndr = next(
                    (
                        json.loads(svc.cipher.decrypt(e.sealed))
                        for e in history
                        if e.role == "ndr"
                    ),
                    {},
                )
                first = history[0].created if history else svc.clock()
                last = history[-1].created if history else first
                contacted = next(
                    (e.created for e in history if e.role == "agent"), None
                )
                await svc.save(conn, row.id, session)
                await conn.execute(
                    update(chats)
                    .where(chats.c.id == row.id)
                    .values(
                        brand=ndr.get("brand", "Unknown"),
                        reason=ndr.get("reason_code", "UNKNOWN"),
                        received=first,
                        updated=last,
                        resolved=last if session.state == State.RESOLVED else None,
                        due=svc.clock() + svc.interval
                        if contacted
                        and not session.replied
                        and session.state.name.startswith("AWAITING")
                        else None,
                    )
                )

    async def poll(self):
        svc = self.service
        self.sync = "Syncing"
        async for page in svc.tms.event_pages(self.key, priority=Priority.INTAKE):
            batch = {
                row.ndr_id: row for row in page.data if row.ndr_id not in self.pending
            }
            if not batch:
                continue
            async with svc.engine.connect() as conn:
                known = set(
                    await conn.scalars(
                        select(chats.c.ndr).where(
                            chats.c.tenant == self.tenant, chats.c.ndr.in_(batch.keys())
                        )
                    )
                )
            for ndr, row in batch.items():
                if ndr in known or ndr in self.pending:
                    continue
                self.pending[ndr] = row
                lane = self.fresh if self.is_fresh(row) else self.older
                lane.append(ndr)
                self.wake.set()
        self.sync = "Connected"

    def is_fresh(self, row: Ndr) -> bool:
        return row.attempted_at.tzinfo is not None and (
            timedelta(0)
            <= self.service.clock() - row.attempted_at
            <= self.contact_window
        )

    def take_next(self) -> Ndr:
        while self.fresh and not self.is_fresh(self.pending[self.fresh[0]]):
            self.older.append(self.fresh.popleft())
        if self.fresh and (not self.older or self.fresh_run < self.fresh_burst):
            self.fresh_run = self.fresh_run + 1 if self.older else 0
            return self.pending[self.fresh.popleft()]
        self.fresh_run = 0
        return self.pending[self.older.popleft()]

    async def backfill(self):
        while True:
            await self.wake.wait()
            if not self.fresh and not self.older:
                self.wake.clear()
                continue
            row = self.take_next()
            try:
                priority = Priority.INTAKE if self.is_fresh(row) else Priority.BACKFILL
                await self.service.ingest(self.key, row, priority)
            except (ValueError, KeyError, TmsError, SQLAlchemyError):
                # A later poll will rediscover any still-open NDR.
                log.warning("Background shipment unavailable")
            finally:
                self.pending.pop(row.ndr_id, None)

    async def webhook(self, awb: str):
        row = await self.service.tms.lookup(self.key, awb, Priority.INTAKE)
        await self.service.ingest(self.key, row, Priority.INTAKE)

    async def tick(self):
        svc = self.service
        await dispatch(svc)
        now = svc.clock()
        async with svc.engine.connect() as conn:
            rows = (
                await conn.execute(
                    select(chats.c.id, chats.c.contact)
                    .where((chats.c.due <= now) | (chats.c.status == State.EXECUTING))
                    .order_by(chats.c.due)
                    .limit(100)
                )
            ).all()
        for chat, contact in rows:
            lock = svc.lock(contact)
            if lock.locked():
                continue
            try:
                await self.advance(chat, contact, lock, now)
            except (InvalidToken, ValueError, KeyError):
                # One damaged case must not stop reminders for everybody else.
                log.error("Unreadable case skipped")
        self.beat = time.monotonic()

    async def advance(self, chat, contact, lock, now):
        svc = self.service
        async with lock, svc.engine.begin() as conn:
            row = (
                await conn.execute(
                    select(chats).where(chats.c.id == chat).with_for_update()
                )
            ).first()
            if not row or await svc.suppressed(conn, contact):
                return
            session = Session.model_validate_json(svc.cipher.decrypt(row.sealed))
            session.restrict(policy_for(row.brand))
            if session.state == State.EXECUTING:
                result = (
                    await conn.execute(
                        select(operations.c.status, operations.c.error).where(
                            operations.c.identity == session.identity
                        )
                    )
                ).first()
                if not result or result.status == "pending":
                    return
                reply = session.complete(result.status, result.error)
                await svc.record(conn, chat, "result", result.status)
            elif row.due and row.due <= now:
                reply = session.on_silence()
                await conn.execute(
                    update(chats)
                    .where(chats.c.id == chat)
                    .values(due=now + svc.interval if reply else None)
                )
                if session.outcome == "no_reply":
                    await svc.record(
                        conn, chat, "handoff", "No reply after one reminder"
                    )
            else:
                return
            await svc.save(conn, chat, session)
            if reply and not session.human:
                await svc.record(conn, chat, "agent", reply)

    async def expire(self):
        if self.retention and await purge(self.service, self.retention):
            log.warning("Expired customer text deleted")

    async def delivery_check(self):
        svc = self.service
        query = select(chats.c.id, chats.c.awb).where(
            chats.c.tenant == self.tenant,
            chats.c.resolved.is_not(None),
            chats.c.outcome != "rto",
            chats.c.delivered.is_(None),
        )
        if self.delivery_cursor is not None:
            query = query.where(chats.c.id > self.delivery_cursor)
        async with svc.engine.connect() as conn:
            rows = (
                await conn.execute(
                    query.order_by(chats.c.id).limit(self.delivery_batch + 1)
                )
            ).all()
        for chat, awb in rows[: self.delivery_batch]:
            try:
                shipment = await svc.tms.shipment(self.key, awb, Priority.BACKFILL)
            except TmsError:
                log.warning("Delivery check deferred")
                continue
            if shipment.status == "DELIVERED":
                async with svc.engine.begin() as conn:
                    await conn.execute(
                        update(chats)
                        .where(chats.c.id == chat)
                        .values(delivered=svc.clock())
                    )
                    await svc.record(conn, chat, "tms", "Delivery confirmed by TMS")

        self.delivery_cursor = (
            rows[self.delivery_batch - 1].id
            if len(rows) > self.delivery_batch
            else None
        )

    async def repeat(self, task, seconds):
        while True:
            try:
                await task()
            except (TmsError, SQLAlchemyError, ValueError, KeyError, OSError):
                if task == self.poll:
                    self.sync = "Retrying"
                log.warning("Periodic task delayed")
            await asyncio.sleep(seconds)

    async def run(self):
        async with asyncio.TaskGroup() as group:
            group.create_task(self.repeat(self.tick, 3))
            group.create_task(self.repeat(self.expire, 3600))
            if self.key:
                group.create_task(self.repeat(self.poll, 180))
                group.create_task(self.backfill())
                group.create_task(self.repeat(self.delivery_check, 600))
