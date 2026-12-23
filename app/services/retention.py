"""Delete message text and addresses from finished cases. Keep the opt-out hash."""

import logging
from datetime import timedelta

from cryptography.fernet import InvalidToken
from sqlalchemy import delete, or_, select, update

from app.agent.machine import Session, State
from app.services.conversations import Conversations, chats, events, operations

log = logging.getLogger(__name__)

# Every event type that can hold customer or operator text.
PERSONAL = ("ndr", "customer", "agent", "desk", "review")


async def purge(svc: Conversations, keep: timedelta) -> int:
    """The case row stays, so the poller cannot open the same NDR again."""
    cutoff = svc.clock() - keep
    busy = (
        select(operations.c.identity)
        .where(
            operations.c.tenant == chats.c.tenant,
            operations.c.ndr == chats.c.ndr,
            operations.c.status == "pending",
        )
        .exists()
    )
    old = (
        (chats.c.updated < cutoff)
        & or_(chats.c.purged.is_(None), chats.c.purged < chats.c.updated)
        & (chats.c.status != State.EXECUTING)
        & ~busy
    )
    async with svc.engine.connect() as conn:
        due = (
            await conn.execute(
                select(chats.c.id, chats.c.contact).where(old).limit(500)
            )
        ).all()
    done = 0
    for chat, contact in due:
        async with svc.lock(contact), svc.engine.begin() as conn:
            row = (
                await conn.execute(
                    select(chats).where(chats.c.id == chat, old).with_for_update()
                )
            ).first()
            if not row:
                continue
            try:
                session = Session.model_validate_json(svc.cipher.decrypt(row.sealed))
            except InvalidToken:
                log.error("Unreadable case not expired")
                continue
            session.fields = {}
            values = {"purged": svc.clock(), "due": None}
            if session.state.startswith("AWAITING") and not session.human:
                session.select(None)
                session.state = values["status"] = State.CLOSED
            # STOP must still work from an old link, so the session itself stays.
            values["sealed"] = svc.cipher.encrypt(session.model_dump_json().encode())
            await conn.execute(update(chats).where(chats.c.id == chat).values(**values))
            await conn.execute(
                delete(events).where(
                    events.c.conversation == chat, events.c.role.in_(PERSONAL)
                )
            )
            await conn.execute(
                update(operations)
                .where(
                    operations.c.tenant == row.tenant,
                    operations.c.ndr == row.ndr,
                    operations.c.status != "pending",
                )
                .values(sealed=b"")
            )
            await svc.record(
                conn, chat, "retention", "Messages and address deleted on schedule"
            )
            done += 1
    return done
