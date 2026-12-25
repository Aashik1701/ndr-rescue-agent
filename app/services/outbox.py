import asyncio
import json
import logging
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from weakref import WeakValueDictionary

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import case, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.agent.slots import available_slots
from app.config.brands import policy_for
from app.db.conversations import Conversation
from app.db.outbox import OutboxRow
from app.tms.client import TmsClient, TmsError, applied, identifier
from app.tms.contracts import PAYLOADS
from app.tms.identity import compact, operation_id, tenant_hash
from app.tms.limit import Priority

table = OutboxRow.__table__
log = logging.getLogger(__name__)

# Closed without asking the TMS whether an earlier request had landed.
UNREAD = ("CONTACT_OPTED_OUT", "BRAND_ACTION_DISABLED")
pending = table.c.status == "pending"
sent = table.c.sent_at.is_not(None)
state = case(
    (pending & (table.c.error == "DECRYPTION_FAILED"), "blocked"),
    # A first request refused with 429 was not processed.
    (
        pending & (table.c.error == "RATE_LIMIT") & (table.c.attempts <= 1),
        "retrying",
    ),
    (pending & sent, "uncertain"),
    (pending & (table.c.attempts > 0), "retrying"),
    (pending, "queued"),
    (sent & table.c.error.in_(UNREAD), "uncertain"),
    else_="failed",
)


@dataclass(frozen=True)
class Result:
    status: str
    identity: str
    error: str | None = None

    @property
    def notice(self) -> str | None:
        if self.status == "pending":
            return "Your request is noted. It has not yet been confirmed by the delivery team."
        if self.status == "handoff":
            return "A delivery attempt was already requested. Our desk will review your change."
        return None


class Outbox:
    """Single-process dispatcher. Keep database transactions outside network waits."""

    def __init__(self, engine: AsyncEngine, client: TmsClient, secret: str):
        self.clock: Callable[[], datetime] = lambda: datetime.now(UTC)
        self.on_remote_stop: (
            Callable[[AsyncConnection, str], Awaitable[None]] | None
        ) = None
        self.engine = engine
        self.client = client
        self.cipher = Fernet(secret)
        self.locks: WeakValueDictionary[tuple[str, str, str], asyncio.Lock] = (
            WeakValueDictionary()
        )

        self.contacts: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
        self.beat = time.monotonic()

    def contact_lock(self, contact: str) -> asyncio.Lock:
        return self.contacts.setdefault(contact, asyncio.Lock())

    def conversation_lock(self, tenant: str, awb: str, ndr: str) -> asyncio.Lock:
        return self.locks.setdefault((tenant, awb, ndr), asyncio.Lock())

    async def submit(
        self,
        key: str,
        awb: str,
        ndr: str,
        action: str,
        payload: dict,
        *,
        deadline: float = 10,
        on_queued: Callable[[AsyncConnection, str], Awaitable[None]] | None = None,
    ) -> Result:
        identifier.validate_python(awb)
        identifier.validate_python(ndr)
        if (
            action not in PAYLOADS
            or not key
            or not key.isascii()
            or not key.isprintable()
        ):
            raise ValueError("Invalid TMS operation")
        body = PAYLOADS[action].model_validate(payload).model_dump(mode="json")
        tenant = tenant_hash(key)
        identity = operation_id(key, awb, ndr, action, body)
        # The independent commit is the durability boundary, including on cancellation.
        sealed = self.cipher.encrypt(compact([key, body]).encode())
        async with self.engine.begin() as conn:
            inserted = await conn.scalar(
                insert(table)
                .values(
                    identity=identity,
                    tenant=tenant,
                    awb=awb,
                    ndr=ndr,
                    action=action,
                    sealed=sealed,
                )
                .on_conflict_do_nothing()
                .returning(table.c.identity)
            )
            row = (
                await conn.execute(
                    select(table.c.status, table.c.error).where(
                        table.c.identity == identity
                    )
                )
            ).first()
            if row is not None and on_queued:
                await on_queued(conn, identity)
        if row is None:
            return Result("handoff", identity, "REATTEMPT_EXISTS")
        if row.status != "pending":
            return Result(row.status, identity, row.error)
        try:
            async with asyncio.timeout(deadline) as budget:
                async with self.conversation_lock(tenant, awb, ndr):
                    return await self._deliver(
                        identity,
                        Priority.LIVE,
                        budget.when(),
                        fresh=inserted is not None,
                    )
        except TimeoutError:
            return Result("pending", identity, "DEADLINE")

    async def _mark_sent(self, identity: str, *claim) -> None:
        """Record that the TMS may have seen this write, unless it was cancelled."""
        async with self.engine.begin() as conn:
            active = await conn.scalar(
                update(table)
                .where(
                    table.c.identity == identity, table.c.status == "pending", *claim
                )
                .values(sent_at=func.now())
                .returning(table.c.identity)
            )
        if not active:
            raise TmsError("BOOKING_CLAIM_LOST", True)

    async def _book(
        self,
        row,
        key: str,
        body: dict,
        priority: Priority,
        expires_at: float | None,
        fresh: bool,
        lease: datetime,
    ) -> None:
        def check_slot() -> None:
            if body["slot"] not in available_slots(self.clock()).get(body["date"], ()):
                raise TmsError("SLOT_EXPIRED", False)

        async def validate_dispatch() -> None:
            check_slot()
            # STOP can revoke a lease while a different worker waits for a token.
            await self._mark_sent(
                row.identity, table.c.due == lease, table.c.due > func.now()
            )

        async def reconcile() -> bool:
            try:
                shipment = await self.client.shipment(key, row.awb, priority)
            except TmsError as exc:
                raise TmsError("BOOKING_UNVERIFIED", True, exc.retry_after) from exc
            if shipment.opted_out:
                raise TmsError("CONTACT_OPTED_OUT", False)
            if shipment.matches_booking(body):
                return True
            if shipment.next_attempt or shipment.status in {
                "REATTEMPT_SCHEDULED",
                "DELIVERED",
                "RTO_CONFIRMED",
            }:
                raise TmsError("BOOKING_CONFLICT", False)
            check_slot()
            return False

        # A crash can leave attempts at zero even after the TMS committed.
        if not fresh or row.attempts:
            if await reconcile():
                return
            try:
                current = await self.client.lookup(key, row.awb, priority)
            except TmsError as exc:
                if exc.code == "NOT_FOUND":
                    raise TmsError("NDR_CLOSED", False) from exc
                raise
            if current.ndr_id != row.ndr:
                raise TmsError("NDR_CHANGED", False)

        check_slot()
        try:
            await self.client.send_stored(
                key,
                row.awb,
                row.ndr,
                row.action,
                body,
                row.identity,
                priority,
                expires_at,
                before_send=validate_dispatch,
            )
        except TmsError as exc:
            if exc.code in {
                "RATE_LIMIT",
                "SLOT_EXPIRED",
                "CORRUPT_OPERATION",
                "BOOKING_CLAIM_LOST",
            }:
                raise
            try:
                confirmed = await reconcile()
            except TmsError as read_error:
                if not exc.retryable and read_error.retryable:
                    # A failed read must not turn a terminal POST into a retry.
                    raise exc from read_error
                raise
            if not confirmed:
                raise

    async def _deliver(
        self,
        identity: str,
        priority: Priority,
        expires_at: float | None,
        *,
        fresh: bool = False,
    ) -> Result:
        async with self.engine.connect() as conn:
            row = (
                await conn.execute(
                    select(
                        table,
                        Conversation.brand,
                        Conversation.contact,
                        (table.c.due <= func.now()).label("ready"),
                    )
                    .outerjoin(
                        Conversation,
                        (Conversation.tenant == table.c.tenant)
                        & (Conversation.ndr == table.c.ndr),
                    )
                    .where(table.c.identity == identity)
                )
            ).one()
        if row.status != "pending" or not row.ready:
            return Result(row.status, identity, row.error)
        # Claim the due version before network I/O. A killed worker leaves a
        # bounded lease. The next owner must read back even at zero attempts.
        version = row.due
        if row.action == "reattempt":
            remaining = (
                15
                if expires_at is None
                else max(0, expires_at - asyncio.get_running_loop().time())
            )
            async with self.engine.begin() as conn:
                version = await conn.scalar(
                    update(table)
                    .where(
                        table.c.identity == identity,
                        table.c.status == "pending",
                        table.c.due == row.due,
                    )
                    .values(due=func.now() + timedelta(seconds=remaining + 1))
                    .returning(table.c.due)
                )
            if version is None:
                return Result("pending", identity)
        owned = update(table).where(
            table.c.identity == identity,
            table.c.status == "pending",
            table.c.due == version,
        )
        try:
            if not policy_for(row.brand).permits(row.action):
                raise TmsError("BRAND_ACTION_DISABLED", retryable=False)
            key, body = json.loads(self.cipher.decrypt(row.sealed))

            async def remote_stop_confirmed() -> bool:
                try:
                    shipment = await self.client.shipment(key, row.awb, priority)
                except TmsError as exc:
                    # A failed read cannot prove rejection of a previous POST.
                    raise TmsError("OPT_OUT_UNVERIFIED", True, exc.retry_after) from exc
                return shipment.opted_out

            async def already_applied() -> bool:
                try:
                    shipment = await self.client.shipment(key, row.awb, priority)
                except TmsError as exc:
                    raise TmsError("WRITE_UNVERIFIED", True, exc.retry_after) from exc
                if shipment.opted_out:
                    raise TmsError("CONTACT_OPTED_OUT", False)
                return applied(shipment, row.action, body)

            stop = row.action == "opt-out"
            recovering = stop and (priority == Priority.RECOVERY or row.attempts > 0)
            if row.action == "reattempt":
                await self._book(row, key, body, priority, expires_at, fresh, version)
            elif stop and recovering and await remote_stop_confirmed():
                pass
            elif not stop and row.sent_at and await already_applied():
                # An earlier send landed. Do not rely on the TMS remembering its key.
                pass
            else:
                try:
                    await self.client.send_stored(
                        key,
                        row.awb,
                        row.ndr,
                        row.action,
                        body,
                        identity,
                        priority,
                        expires_at,
                        before_send=lambda: self._mark_sent(identity),
                    )
                except TmsError as exc:
                    if not stop or not exc.retryable or exc.code == "RATE_LIMIT":
                        raise
                    if not await remote_stop_confirmed():
                        raise
            status, error, wait = "confirmed", None, 0
        except asyncio.CancelledError:
            if row.action == "reattempt":
                async with self.engine.begin() as conn:
                    await conn.execute(owned.values(due=func.now()))
            raise
        except InvalidToken:
            log.error("Outbox encryption key mismatch")
            status, error, wait = "pending", "DECRYPTION_FAILED", 300
        except TmsError as exc:
            status = "pending" if exc.retryable else "rejected"
            error = exc.code
            wait = max(exc.retry_after, min(300, 2 ** min(row.attempts + 1, 9)))
            if row.action == "reattempt" and exc.retryable:
                wait += random.uniform(0, 0.25)
        async with self.engine.begin() as conn:
            changed = await conn.execute(
                owned.values(
                    status=status,
                    error=error,
                    attempts=row.attempts + 1,
                    due=func.now() + timedelta(seconds=wait),
                )
            )
            if not changed.rowcount:
                current = (
                    await conn.execute(
                        select(table.c.status, table.c.error).where(
                            table.c.identity == identity
                        )
                    )
                ).one()
                return Result(current.status, identity, current.error)
            if error == "CONTACT_OPTED_OUT" and row.contact and self.on_remote_stop:
                await self.on_remote_stop(conn, row.contact)
        if row.action == "reattempt" and self.client.trace:
            await self.client.trace(
                identity, f"Booking · {status}" + (f" · {error}" if error else "")
            )
        if row.action == "opt-out" and self.client.trace:
            await self.client.trace(
                identity,
                f"Remote opt-out · {status}" + (f" · {error}" if error else ""),
            )
        return Result(status, identity, error)

    async def _resume(self, row) -> None:
        lock = self.conversation_lock(row.tenant, row.awb, row.ndr)
        contact = self.contact_lock(row.contact) if row.contact else asyncio.Lock()
        if lock.locked() or contact.locked():
            return
        try:
            async with asyncio.timeout(15) as budget:
                async with contact, lock:
                    await self._deliver(row.identity, Priority.RECOVERY, budget.when())
        except TimeoutError:
            # Preserve a slow operation but let other due rows advance.
            async with self.engine.begin() as conn:
                await conn.execute(
                    update(table)
                    .where(
                        table.c.identity == row.identity,
                        table.c.status == "pending",
                        table.c.due <= func.now(),
                    )
                    .values(due=func.now() + timedelta(seconds=10), error="DEADLINE")
                )

    async def drain(self) -> None:
        async with self.engine.connect() as conn:
            rows = (
                await conn.execute(
                    select(
                        table.c.identity,
                        table.c.tenant,
                        table.c.awb,
                        table.c.ndr,
                        Conversation.contact,
                    )
                    .outerjoin(
                        Conversation,
                        (Conversation.tenant == table.c.tenant)
                        & (Conversation.ndr == table.c.ndr),
                    )
                    .where(table.c.status == "pending", table.c.due <= func.now())
                    .order_by((table.c.action == "opt-out").desc(), table.c.due)
                    .limit(16)
                )
            ).all()
        # Finish one request before starting the next. Sharing one tenant's quota
        # among many would let each of them run out of time.
        queues: dict[str, list] = {}
        for row in rows:
            queues.setdefault(row.tenant, []).append(row)

        async def work(queue):
            for row in queue:
                await self._resume(row)
                self.beat = time.monotonic()

        async with asyncio.TaskGroup() as tasks:
            for queue in queues.values():
                tasks.create_task(work(queue))

    async def run(self) -> None:
        while True:
            try:
                await self.drain()
                self.beat = time.monotonic()
            except* (SQLAlchemyError, OSError, TimeoutError):
                log.error("Outbox recovery interrupted. Retrying shortly.")
            await asyncio.sleep(2)
