import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from weakref import WeakValueDictionary

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.config.brands import policy_for
from app.db.conversations import Conversation
from app.db.outbox import OutboxRow
from app.tms.client import TmsClient, TmsError, identifier
from app.tms.contracts import PAYLOADS
from app.tms.identity import compact, operation_id, tenant_hash
from app.tms.limit import Priority

table = OutboxRow.__table__
log = logging.getLogger(__name__)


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
        self.engine = engine
        self.client = client
        self.cipher = Fernet(secret)
        self.locks: WeakValueDictionary[tuple[str, str, str], asyncio.Lock] = (
            WeakValueDictionary()
        )

        self.contacts: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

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
            await conn.execute(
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
                    return await self._deliver(identity, Priority.LIVE, budget.when())
        except TimeoutError:
            return Result("pending", identity, "DEADLINE")

    async def _deliver(
        self, identity: str, priority: Priority, expires_at: float | None
    ) -> Result:
        async with self.engine.connect() as conn:
            row = (
                await conn.execute(
                    select(
                        table,
                        Conversation.brand,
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
        try:
            if not policy_for(row.brand).permits(row.action):
                raise TmsError("BRAND_ACTION_DISABLED", retryable=False)
            key, body = json.loads(self.cipher.decrypt(row.sealed))
            await self.client.send_stored(
                key, row.awb, row.ndr, row.action, body, identity, priority, expires_at
            )
            status, error, wait = "confirmed", None, 0
        except InvalidToken:
            log.error("Outbox encryption key mismatch")
            status, error, wait = "pending", "DECRYPTION_FAILED", 300
        except TmsError as exc:
            status = "pending" if exc.retryable else "rejected"
            error = exc.code
            wait = max(exc.retry_after, min(300, 2 ** min(row.attempts + 1, 9)))
        async with self.engine.begin() as conn:
            await conn.execute(
                update(table)
                .where(table.c.identity == identity)
                .values(
                    status=status,
                    error=error,
                    attempts=row.attempts + 1,
                    due=func.now() + timedelta(seconds=wait),
                )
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
                    await self._deliver(row.identity, Priority.BACKFILL, budget.when())
        except TimeoutError:
            # Preserve a slow operation but let other due rows advance.
            async with self.engine.begin() as conn:
                await conn.execute(
                    update(table)
                    .where(
                        table.c.identity == row.identity, table.c.status == "pending"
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
                    .order_by(table.c.due)
                    .limit(16)
                )
            ).all()
        async with asyncio.TaskGroup() as tasks:
            for row in rows:
                tasks.create_task(self._resume(row))

    async def run(self) -> None:
        while True:
            try:
                await self.drain()
            except* (SQLAlchemyError, OSError, TimeoutError):
                log.error("Outbox recovery interrupted. Retrying shortly.")
            await asyncio.sleep(2)
