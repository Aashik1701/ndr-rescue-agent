import asyncio
import hashlib
import hmac
import re
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4
from weakref import WeakValueDictionary

from cryptography.fernet import Fernet
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.agent.machine import Session, State
from app.agent.templates import opening
from app.db.conversations import Conversation, Event, Suppression
from app.nlu.model import Model
from app.services.outbox import Outbox
from app.services.outbox import table as operations
from app.tms.identity import tenant_hash

chats = Conversation.__table__
events = Event.__table__
stops = Suppression.__table__


class Conversations:
    def __init__(
        self,
        outbox: Outbox,
        secret: str,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        model: Model | None = None,
    ):
        self.outbox = outbox
        self.engine = outbox.engine
        self.tms = outbox.client
        self.clock = clock
        self.model = model
        self.cipher = Fernet(secret)
        self.contact_key = hmac.digest(secret.encode(), b"contact", "sha256")
        self.locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    def lock(self, contact: str) -> asyncio.Lock:
        return self.locks.setdefault(contact, asyncio.Lock())

    async def record(self, conn: AsyncConnection, chat: UUID, role: str, text: str):
        await conn.execute(
            insert(events).values(
                conversation=chat, role=role, sealed=self.cipher.encrypt(text.encode())
            )
        )

    async def suppressed(self, conn: AsyncConnection, contact: str) -> bool:
        return (
            await conn.scalar(select(stops.c.contact).where(stops.c.contact == contact))
            is not None
        )

    async def start(self, key: str, awb: str) -> tuple[UUID, str | None]:
        row = await self.tms.lookup(key, awb)
        tenant = tenant_hash(key)
        digits = re.sub(r"\D", "", row.customer.phone)[-10:]
        if len(digits) != 10:
            raise ValueError("Invalid contact")
        contact = hmac.new(
            self.contact_key, (tenant + digits).encode(), hashlib.sha256
        ).hexdigest()
        async with self.lock(contact):
            async with self.engine.connect() as conn:
                existing = await conn.scalar(
                    select(chats.c.id).where(
                        chats.c.tenant == tenant, chats.c.ndr == row.ndr_id
                    )
                )
                if existing:
                    return existing, None
                blocked = await self.suppressed(conn, contact)
            if not blocked:
                blocked = (await self.tms.shipment(key, awb)).opted_out
            preferred = row.customer.preferred_language
            state = {
                "CUSTOMER_NOT_REACHABLE": State.AWAITING_DATE_SLOT,
                "FUTURE_DELIVERY_REQUESTED": State.AWAITING_DATE_SLOT,
                "ADDRESS_ISSUE": State.AWAITING_ADDRESS,
            }.get(row.reason_code, State.AWAITING_INTENT)
            session = Session(
                awaiting_interest=row.reason_code == "CUSTOMER_REFUSED",
                key=key,
                city=row.address.city,
                lang=preferred if preferred in ("hi", "ta", "hinglish") else "en",
                state=State.OPTED_OUT if blocked else state,
            )
            chat = uuid4()
            text = None if blocked else opening(row.reason_code, row.brand, preferred)
            async with self.engine.begin() as conn:
                if blocked:
                    await conn.execute(
                        insert(stops).values(contact=contact).on_conflict_do_nothing()
                    )
                await conn.execute(
                    insert(chats).values(
                        id=chat,
                        tenant=tenant,
                        contact=contact,
                        awb=awb,
                        ndr=row.ndr_id,
                        sealed=self.cipher.encrypt(session.model_dump_json().encode()),
                    )
                )
                await self.record(
                    conn,
                    chat,
                    "ndr",
                    row.model_dump_json(exclude={"customer", "address"}),
                )
                if text:
                    await self.record(conn, chat, "agent", text)
            return chat, text

    async def save(self, conn: AsyncConnection, chat: UUID, session: Session):
        await conn.execute(
            update(chats)
            .where(chats.c.id == chat)
            .values(sealed=self.cipher.encrypt(session.model_dump_json().encode()))
        )

    async def receive(self, chat: UUID, text: str) -> str | None:
        async with self.engine.connect() as conn:
            contact = await conn.scalar(
                select(chats.c.contact).where(chats.c.id == chat)
            )
        if not contact:
            raise LookupError
        async with self.lock(contact):
            async with self.engine.connect() as conn:
                if await self.suppressed(conn, contact):
                    return None
                row = (
                    await conn.execute(select(chats).where(chats.c.id == chat))
                ).one()
                session = Session.model_validate_json(self.cipher.decrypt(row.sealed))
                if session.state == State.EXECUTING:
                    result = (
                        await conn.execute(
                            select(operations.c.status, operations.c.error).where(
                                operations.c.identity == session.identity
                            )
                        )
                    ).one()
                    session.complete(result.status, result.error)
            reply = await session.receive(
                text,
                self.clock(),
                lambda pin: self.tms.pincode(session.key, pin),
                self.model,
            )
            queued = False
            if (
                session.state == State.EXECUTING
                and reply is None
                and (not session.human or session.action == "opt-out")
            ):

                async def enqueue(conn: AsyncConnection, identity: str):
                    nonlocal queued
                    session.identity = identity
                    if session.action == "opt-out":
                        await conn.execute(
                            insert(stops)
                            .values(contact=contact)
                            .on_conflict_do_nothing()
                        )
                    await self.record(conn, chat, "customer", text)
                    await self.record(conn, chat, "operation", identity)
                    await self.save(conn, chat, session)
                    queued = True

                result = await self.outbox.submit(
                    session.key,
                    row.awb,
                    row.ndr,
                    session.action,
                    session.fields,
                    on_queued=enqueue,
                )
                reply = session.complete(result.status, result.error)
            async with self.engine.begin() as conn:
                if not queued:
                    await self.record(conn, chat, "customer", text)
                await self.save(conn, chat, session)
                if reply and (
                    session.state == State.OPTED_OUT
                    or not await self.suppressed(conn, contact)
                ):
                    await self.record(conn, chat, "agent", reply)
                    return reply
            return None
