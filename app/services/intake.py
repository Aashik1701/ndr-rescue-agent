import asyncio
import json
import logging

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from app.agent.machine import Session, State
from app.config.brands import policy_for
from app.services.conversations import Conversations, chats, events, operations
from app.tms.client import TmsError
from app.tms.identity import tenant_hash
from app.tms.limit import Priority

log = logging.getLogger(__name__)


class Intake:
    def __init__(self, service: Conversations, key: str):
        self.service = service
        self.key = key
        self.tenant = tenant_hash(key)
        self.pending = {}
        self.sync = "Starting" if key else "Disabled"
        self.wake = asyncio.Event()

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
                        contacted=contacted,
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
        async with svc.engine.connect() as conn:
            known = set(
                (
                    await conn.scalars(
                        select(chats.c.ndr).where(chats.c.tenant == self.tenant)
                    )
                ).all()
            )
        self.sync = "Syncing"
        async for row in svc.tms.events(self.key, priority=Priority.BACKFILL):
            if row.ndr_id not in known:
                self.pending[row.ndr_id] = row
                self.wake.set()
        self.sync = "Connected"

    async def backfill(self):
        while True:
            await self.wake.wait()
            if not self.pending:
                self.wake.clear()
                continue
            ndr = next(iter(self.pending))
            row = self.pending.pop(ndr)
            try:
                await self.service.ingest(self.key, row, Priority.BACKFILL)
            except (ValueError, KeyError, TmsError, SQLAlchemyError):
                # A later poll will rediscover any still-open NDR.
                log.warning("Background shipment unavailable")

    async def webhook(self, awb: str):
        row = await self.service.tms.lookup(self.key, awb, Priority.INTAKE)
        await self.service.ingest(self.key, row, Priority.INTAKE)

    async def tick(self):
        svc = self.service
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
            async with lock, svc.engine.begin() as conn:
                row = (
                    await conn.execute(
                        select(chats).where(chats.c.id == chat).with_for_update()
                    )
                ).first()
                if not row or await svc.suppressed(conn, contact):
                    continue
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
                        continue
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
                    continue
                await svc.save(conn, chat, session)
                if reply and not session.human:
                    await svc.record(conn, chat, "agent", reply)

    async def delivery_check(self):
        svc = self.service
        async with svc.engine.connect() as conn:
            rows = (
                await conn.execute(
                    select(chats.c.id, chats.c.awb).where(
                        chats.c.tenant == self.tenant,
                        chats.c.resolved.is_not(None),
                        chats.c.outcome != "rto",
                        chats.c.delivered.is_(None),
                    )
                )
            ).all()
        for chat, awb in rows:
            shipment = await svc.tms.shipment(self.key, awb, Priority.BACKFILL)
            if shipment.status == "DELIVERED":
                async with svc.engine.begin() as conn:
                    await conn.execute(
                        update(chats)
                        .where(chats.c.id == chat)
                        .values(delivered=svc.clock())
                    )
                    await svc.record(conn, chat, "tms", "Delivery confirmed by TMS")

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
            if self.key:
                group.create_task(self.repeat(self.poll, 180))
                group.create_task(self.backfill())
                group.create_task(self.repeat(self.delivery_check, 600))
