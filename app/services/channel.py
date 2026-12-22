"""Private pilot inbox. A published message needs a separate browser receipt."""

from uuid import UUID

from sqlalchemy import func, select, update

from app.agent.machine import State
from app.services.conversations import Conversations, chats, events, stops

active = (chats.c.status != State.OPTED_OUT) & ~select(stops.c.contact).where(
    stops.c.contact == chats.c.contact
).exists()


async def dispatch(svc: Conversations, only: UUID | None = None):
    async with svc.engine.begin() as conn:
        rows = (
            await conn.execute(
                select(chats.c.id, chats.c.opening_id)
                .where(
                    active,
                    chats.c.id == only if only else True,
                    chats.c.opening_id.is_not(None),
                    chats.c.dispatched_at.is_(None),
                )
                .order_by(chats.c.attempted_at.desc().nulls_last())
                .limit(100)
                .with_for_update(skip_locked=True)
            )
        ).all()
        for chat, opening in rows:
            await conn.execute(
                update(chats)
                .where(chats.c.id == chat)
                .values(dispatched_at=svc.clock())
            )
            await svc.record(
                conn, chat, "dispatch", f"Simulated inbox · message {opening}"
            )


async def mailbox(svc: Conversations, chat: UUID):
    async with svc.engine.connect() as conn:
        row = (
            await conn.execute(
                select(
                    chats.c.opening_id,
                    chats.c.dispatched_at,
                    chats.c.chat_delivered_at,
                    events.c.sealed,
                )
                .join(
                    events,
                    (events.c.conversation == chats.c.id)
                    & (events.c.id == chats.c.opening_id),
                )
                .where(chats.c.id == chat, active)
            )
        ).first()
    if not row:
        return None
    if not row.dispatched_at:
        return {"message": None}
    return {
        "message": {
            "id": row.opening_id,
            "text": svc.cipher.decrypt(row.sealed).decode(),
            "delivered": row.chat_delivered_at is not None,
        }
    }


async def receipt(svc: Conversations, chat: UUID, opening: int, stage: str) -> bool:
    async with svc.engine.begin() as conn:
        row = (
            await conn.execute(
                select(chats.c.chat_delivered_at, chats.c.opened_at)
                .where(
                    chats.c.id == chat,
                    chats.c.opening_id == opening,
                    chats.c.dispatched_at.is_not(None),
                    active,
                )
                .with_for_update()
            )
        ).first()
        if not row:
            return False
        changes = {}
        now = svc.clock()
        if not row.chat_delivered_at:
            changes["chat_delivered_at"] = now
            await svc.record(
                conn,
                chat,
                "chat_delivery",
                f"Simulated browser receipt · message {opening}",
            )
        if stage == "opened" and not row.opened_at:
            changes["opened_at"] = now
            await svc.record(
                conn, chat, "chat_open", f"Simulated visible chat · message {opening}"
            )
        if changes:
            await conn.execute(
                update(chats).where(chats.c.id == chat).values(**changes)
            )
        return True


def stage_metrics(column, name, now):
    """Count unknown timestamps separately from messages still awaiting evidence."""
    eligible = chats.c.opening_id.is_not(None)
    known = (
        eligible
        & chats.c.attempted_at.is_not(None)
        & (chats.c.attempted_at <= chats.c.received)
    )
    seconds = func.extract("epoch", column - chats.c.attempted_at)
    age = func.extract("epoch", now - chats.c.attempted_at)
    completed = known & column.is_not(None) & (seconds >= 0)
    pending = known & column.is_(None) & (chats.c.status != State.OPTED_OUT)
    unknown = (eligible & ~known) | (
        chats.c.opening_id.is_(None) & (chats.c.status != State.OPTED_OUT)
    )
    return [
        func.count().filter(completed & (seconds <= 1800)).label(name + "_within_30m"),
        func.count().filter(pending).label(name + "_pending"),
        func.count().filter(pending & (age > 1800)).label(name + "_overdue"),
        func.count().filter(unknown | (known & (seconds < 0))).label(name + "_unknown"),
        func.max(age).filter(pending).label(name + "_oldest_seconds"),
        func.percentile_cont(0.5)
        .within_group(seconds)
        .filter(completed)
        .label(name + "_p50_seconds"),
        func.percentile_cont(0.95)
        .within_group(seconds)
        .filter(completed)
        .label(name + "_p95_seconds"),
    ]
