"""Refuse to start with the wrong key or beside another live worker."""

import asyncio
import hashlib
import hmac

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.db.conversations import KeyCheck
from app.services.conversations import chats
from app.services.outbox import table as operations

checks = KeyCheck.__table__
LOCK = 7_301_906  # Arbitrary application-wide advisory lock number.


async def verify_key(engine: AsyncEngine, secret: str):
    """A different key would unlink every stored opt-out from its customer."""
    print_ = hmac.new(secret.encode(), b"fingerprint", hashlib.sha256).hexdigest()
    async with engine.begin() as conn:
        saved = await conn.scalar(select(checks.c.fingerprint))
        if saved is None:
            for column in (chats.c.sealed, operations.c.sealed):
                blob = await conn.scalar(select(column).where(column != b"").limit(1))
                if blob:
                    try:
                        Fernet(secret).decrypt(blob)
                    except InvalidToken:
                        break
            else:
                await conn.execute(
                    insert(checks)
                    .values(name="outbox", fingerprint=print_)
                    .on_conflict_do_nothing()
                )
                return
        elif hmac.compare_digest(saved, print_):
            return
    raise RuntimeError("OUTBOX_KEY does not match the stored data. Restore the key.")


class SingleWorker:
    """Hold a PostgreSQL session lock for as long as this process serves traffic."""

    def __init__(self, engine: AsyncEngine, wait: float = 30):
        self.engine = engine
        self.wait = wait
        self.conn = None
        self.held = False

    async def _try(self) -> bool:
        if self.conn is None:
            self.conn = await self.engine.connect()
            await self.conn.execution_options(isolation_level="AUTOCOMMIT")
        self.held = bool(
            await self.conn.scalar(text("SELECT pg_try_advisory_lock(:n)"), {"n": LOCK})
        )
        return self.held

    async def acquire(self):
        for _ in range(max(1, int(self.wait))):
            if await self._try():
                return
            await asyncio.sleep(1)
        await self.release()
        raise RuntimeError("Another worker is using this database. Stop it first.")

    async def watch(self):
        while True:
            await asyncio.sleep(5)
            try:
                if self.held:
                    await self.conn.execute(text("SELECT 1"))
                else:
                    await self._try()
            except (SQLAlchemyError, OSError, TimeoutError):
                await self.release()

    async def release(self):
        self.held = False
        conn, self.conn = self.conn, None
        if conn is not None:
            try:
                # Closing the session frees the lock. A pooled one would keep it.
                await conn.invalidate()
                await conn.close()
            except (SQLAlchemyError, OSError):
                pass
