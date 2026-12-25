import asyncio
import hashlib
import hmac
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from cryptography.fernet import Fernet
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.agent.machine import Session, State
from app.agent.templates import opening
from app.config.brands import policy_for
from app.db.conversations import Conversation, Event, Suppression
from app.nlu.model import Model
from app.services.outbox import Outbox
from app.services.outbox import table as operations
from app.tms.contracts import Ndr
from app.tms.identity import tenant_hash
from app.tms.limit import Priority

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
        interval: timedelta = timedelta(minutes=30),
    ):
        self.outbox = outbox
        self.engine = outbox.engine
        self.tms = outbox.client
        self.clock = clock
        outbox.clock = lambda: self.clock()
        outbox.on_remote_stop = self.suppress
        self.model = model
        self.interval = interval
        self.tms.trace = self.trace
        self.cipher = Fernet(secret)
        self.contact_key = hmac.digest(secret.encode(), b"contact", "sha256")

    def lock(self, contact: str) -> asyncio.Lock:
        return self.outbox.contact_lock(contact)

    async def already_sent(
        self, conn, chat: UUID, role: str, submission: UUID | None
    ) -> bool:
        if submission is None:
            return False
        return (
            await conn.scalar(
                select(events.c.id).where(
                    events.c.conversation == chat,
                    events.c.role == role,
                    events.c.submission == submission,
                )
            )
            is not None
        )

    async def record(
        self,
        conn: AsyncConnection,
        chat: UUID,
        role: str,
        text: str,
        submission: UUID | None = None,
        actor: str | None = None,
    ):
        return await conn.scalar(
            insert(events)
            .returning(events.c.id)
            .values(
                conversation=chat,
                role=role,
                submission=submission,
                actor=actor,
                created=self.clock(),
                sealed=self.cipher.encrypt(text.encode()),
            )
        )

    async def trace(self, identity: str, detail: str):
        async with self.engine.begin() as conn:
            chat = await conn.scalar(
                select(chats.c.id).where(chats.c.operation == identity)
            )
            if chat:
                await self.record(conn, chat, "tms", detail)

    async def suppress(self, conn: AsyncConnection, contact: str):
        await conn.execute(
            insert(stops).values(contact=contact).on_conflict_do_nothing()
        )
        # STOP supersedes pending writes across every shipment for this contact.
        await conn.execute(
            update(operations)
            .where(
                operations.c.status == "pending",
                operations.c.action != "opt-out",
                operations.c.tenant == chats.c.tenant,
                operations.c.ndr == chats.c.ndr,
                chats.c.contact == contact,
            )
            .values(status="rejected", error="CONTACT_OPTED_OUT")
        )
        affected = (
            await conn.execute(
                update(chats)
                .where(chats.c.contact == contact)
                .values(due=None, status=State.OPTED_OUT, updated=self.clock())
                .returning(chats.c.id)
            )
        ).scalars()
        for chat in affected:
            await self.record(conn, chat, "opt_out", "Contact opted out")

    async def suppressed(self, conn: AsyncConnection, contact: str) -> bool:
        return (
            await conn.scalar(select(stops.c.contact).where(stops.c.contact == contact))
            is not None
        )

    async def start(self, key: str, awb: str) -> tuple[UUID, str | None]:
        row = await self.tms.lookup(key, awb)
        return await self.ingest(key, row, Priority.LIVE)

    async def ingest(
        self, key: str, row: Ndr, priority: Priority
    ) -> tuple[UUID, str | None]:
        tenant = tenant_hash(key)
        # Collapse overlapping webhook, polling and evaluation starts for one NDR.
        async with self.lock(f"intake:{tenant}:{row.ndr_id}"):
            return await self._ingest(key, tenant, row, priority)

    async def _ingest(
        self, key: str, tenant: str, row: Ndr, priority: Priority
    ) -> tuple[UUID, str | None]:
        awb = row.awb
        digits = re.sub(r"\D", "", row.customer.phone)[-10:]
        if len(digits) != 10:
            raise ValueError("Invalid contact")
        contact = hmac.new(
            self.contact_key, (tenant + digits).encode(), hashlib.sha256
        ).hexdigest()
        existing_chat = select(chats.c.id).where(
            chats.c.tenant == tenant, chats.c.ndr == row.ndr_id
        )
        async with self.engine.connect() as conn:
            existing = await conn.scalar(existing_chat)
            if existing:
                return existing, None
            blocked = await self.suppressed(conn, contact)
        # Never hold a customer's reply lock while waiting for background quota.
        if not blocked:
            blocked = (await self.tms.shipment(key, awb, priority)).opted_out
        async with self.lock(contact):
            async with self.engine.connect() as conn:
                blocked = blocked or await self.suppressed(conn, contact)
            preferred = row.customer.preferred_language
            state = {
                "CUSTOMER_NOT_REACHABLE": State.AWAITING_DATE_SLOT,
                "FUTURE_DELIVERY_REQUESTED": State.AWAITING_DATE_SLOT,
                "ADDRESS_ISSUE": State.AWAITING_ADDRESS,
            }.get(row.reason_code, State.AWAITING_INTENT)
            policy = policy_for(row.brand)
            if not policy.unrestricted:
                state = (
                    State.AWAITING_INTENT if policy.allowed_actions else State.HANDOFF
                )
            session = Session(
                missing_preference=preferred is None,
                awaiting_interest=policy.unrestricted
                and row.reason_code == "CUSTOMER_REFUSED",
                key=key,
                city=row.address.city,
                lang=policy.language(preferred),
                state=State.OPTED_OUT if blocked else state,
            )
            chat = uuid4()
            now = self.clock()
            text = None if blocked else opening(row.reason_code, row.brand, preferred)
            async with self.engine.begin() as conn:
                if blocked:
                    await self.suppress(conn, contact)
                await conn.execute(
                    insert(chats).values(
                        id=chat,
                        brand=row.brand,
                        reason=row.reason_code,
                        language=session.lang,
                        status=session.state,
                        received=now,
                        updated=now,
                        attempted_at=row.attempted_at
                        if row.attempted_at.tzinfo
                        else None,
                        handoff=now if session.state == State.HANDOFF else None,
                        due=now + self.interval
                        if text and policy.allowed_actions
                        else None,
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
                    opening_id = await self.record(conn, chat, "agent", text)
                    await conn.execute(
                        update(chats)
                        .where(chats.c.id == chat)
                        .values(opening_id=opening_id)
                    )
            return chat, text

    async def save(self, conn: AsyncConnection, chat: UUID, session: Session):
        now = self.clock()
        values = {
            "status": "HUMAN"
            if session.human and session.state != State.OPTED_OUT
            else session.state,
            "language": session.lang,
            "operation": session.identity,
            "updated": now,
            "outcome": session.outcome,
            "model_cost": session.model_cost_inr,
            "sealed": self.cipher.encrypt(session.model_dump_json().encode()),
        }
        if (
            session.replied
            or session.human
            or session.state
            in (State.HANDOFF, State.OPTED_OUT, State.RESOLVED, State.CLOSED)
        ):
            values["due"] = None
        if session.state == State.RESOLVED:
            values["resolved"] = func.coalesce(chats.c.resolved, now)
        if session.went_quiet:
            # Nobody asked for the desk, so this is not a handoff yet.
            values["handoff"] = None
        elif session.human or session.state == State.HANDOFF:
            values["handoff"] = func.coalesce(chats.c.handoff, now)
        await conn.execute(update(chats).where(chats.c.id == chat).values(**values))

    async def incoming(self, conn, chat, text, session, submission, web_reply):
        if web_reply:
            await conn.execute(
                update(chats)
                .where(chats.c.id == chat, chats.c.replied_at.is_(None))
                .values(replied_at=self.clock())
            )
        await self.record(conn, chat, "customer", text, submission)
        if session.human and session.action != "opt-out":
            return
        detail = f"{session.action or 'No action'} · {session.lang} · {session.state}"
        await self.record(conn, chat, "parse", detail)
        if session.state == State.EXECUTING and session.action != "opt-out":
            # State the slot, so a wrong booking can be traced to what was agreed.
            slot = [session.fields[k] for k in ("date", "slot") if k in session.fields]
            await self.record(
                conn,
                chat,
                "confirmation",
                " · ".join(["Customer confirmed " + session.action, *slot]),
            )

    async def choose_language(self, chat: UUID, lang: str):
        """Switch language and repeat the open question. This is not a reply."""
        async with self.engine.connect() as conn:
            contact = await conn.scalar(
                select(chats.c.contact).where(chats.c.id == chat)
            )
        if not contact:
            raise LookupError
        async with self.lock(contact), self.engine.begin() as conn:
            row = (
                await conn.execute(
                    select(chats).where(chats.c.id == chat).with_for_update()
                )
            ).one()
            if row.purged or await self.suppressed(conn, contact):
                return
            session = Session.model_validate_json(self.cipher.decrypt(row.sealed))
            policy = policy_for(row.brand)
            session.restrict(policy)
            if lang not in policy.languages or (
                lang == session.lang and not session.missing_preference
            ):
                return
            session.lang = lang
            session.missing_preference = False
            await self.record(conn, chat, "language", lang)
            text = None
            if not session.human:
                text = (
                    session.ask_again()
                    if session.replied
                    or not (session.state.startswith("AWAITING") or session.went_quiet)
                    else opening(row.reason, row.brand, lang)
                )
            await self.save(conn, chat, session)
            if text:
                await self.record(conn, chat, "agent", text)

    async def receive(
        self,
        chat: UUID,
        text: str,
        submission: UUID | None = None,
        *,
        web_reply: bool = False,
        seen: int | None = None,
    ) -> str | None:
        """`seen` is the last message on the customer's screen when they sent this."""
        async with self.engine.connect() as conn:
            contact = await conn.scalar(
                select(chats.c.contact).where(chats.c.id == chat)
            )
        if not contact:
            raise LookupError
        async with self.lock(contact):
            async with self.engine.connect() as conn:
                if await self.suppressed(conn, contact) or await self.already_sent(
                    conn, chat, "customer", submission
                ):
                    return None
                row = (
                    await conn.execute(select(chats).where(chats.c.id == chat))
                ).one()
                session = Session.model_validate_json(self.cipher.decrypt(row.sealed))
                session.restrict(policy_for(row.brand))
                if session.state == State.EXECUTING:
                    result = (
                        await conn.execute(
                            select(operations.c.status, operations.c.error).where(
                                operations.c.identity == session.identity
                            )
                        )
                    ).one()
                    session.complete(result.status, result.error)
                asked = session.state == State.AWAITING_CONFIRM and seen is not None
                unseen = asked and await conn.scalar(
                    select(events.c.id)
                    .where(
                        events.c.conversation == chat,
                        events.c.role == "agent",
                        events.c.id > seen,
                    )
                    .limit(1)
                )
            before = session.model_copy(deep=True)
            returned = session.went_quiet
            reply = await session.receive(
                text,
                self.clock(),
                lambda pin: self.tms.pincode(session.key, pin),
                self.model,
            )
            if (
                unseen
                and session.state == State.EXECUTING
                and session.action != "opt-out"
            ):
                # This yes answers an older question. Ask about the current one.
                session = before
                session.replied = True
                reply = session.proposal()
            queued = False
            if (
                session.state == State.EXECUTING
                and reply is None
                and (not session.human or session.action == "opt-out")
            ):

                async def enqueue(conn: AsyncConnection, identity: str):
                    nonlocal queued, reply
                    session.identity = identity
                    if session.action == "opt-out":
                        await self.suppress(conn, contact)
                    await self.incoming(
                        conn, chat, text, session, submission, web_reply
                    )
                    await self.record(conn, chat, "operation", identity)
                    if session.action == "opt-out":
                        # Persist the local acknowledgement before any remote I/O.
                        reply = session.complete("pending", None)
                        await self.record(conn, chat, "agent", reply)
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
                if result.error == "CONTACT_OPTED_OUT":
                    return None
                if session.action == "opt-out":
                    return reply
                reply = session.complete(result.status, result.error)
            async with self.engine.begin() as conn:
                if returned:
                    # Older cases still hold the time when the customer went quiet.
                    await conn.execute(
                        update(chats).where(chats.c.id == chat).values(handoff=None)
                    )
                    if session.state != State.OPTED_OUT:
                        await self.record(
                            conn,
                            chat,
                            "resume",
                            "The customer wrote. Automation resumed",
                        )
                if not queued:
                    await self.incoming(
                        conn, chat, text, session, submission, web_reply
                    )
                    if session.asked_person:
                        await self.record(
                            conn, chat, "handoff", "Customer asked for a person"
                        )
                if queued:
                    await self.record(
                        conn,
                        chat,
                        "result",
                        result.status + (" · " + result.error if result.error else ""),
                    )
                await self.save(conn, chat, session)
                if reply and (
                    session.state == State.OPTED_OUT
                    or not await self.suppressed(conn, contact)
                ):
                    await self.record(conn, chat, "agent", reply)
                    return reply
            return None
