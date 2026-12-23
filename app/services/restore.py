"""Run once after restoring a backup, before the app starts.

A backup misses everything that happened after it was taken. Compare each case
with the TMS so a lost opt-out or booking is not repeated. This only reads the TMS.
"""

import asyncio
import os
import sys
from collections import Counter

import httpx
from sqlalchemy import select

from app.agent.machine import Session, State
from app.db.session import create_engine
from app.nlu.privacy import private_logs
from app.services.conversations import Conversations, chats
from app.services.outbox import Outbox
from app.services.startup import SingleWorker, verify_key
from app.tms.client import TmsClient, TmsError
from app.tms.limit import Priority

# No automatic booking or reminder can start from these states.
SETTLED = (
    State.RESOLVED,
    State.CLOSED,
    State.HANDOFF,
    State.EXECUTING,
)
MOVED = ("REATTEMPT_SCHEDULED", "DELIVERED", "RTO_CONFIRMED")


async def reconcile(svc: Conversations) -> Counter:
    result = Counter(checked=0, opted_out=0, handed_over=0, unreadable=0)
    async with svc.engine.connect() as conn:
        cases = (
            await conn.execute(
                select(chats.c.id, chats.c.contact)
                .where(chats.c.status != State.OPTED_OUT)
                .order_by(chats.c.received.desc())
            )
        ).all()
    for chat, contact in cases:
        async with svc.engine.connect() as conn:
            if await svc.suppressed(conn, contact):
                continue
            row = (await conn.execute(select(chats).where(chats.c.id == chat))).one()
        session = Session.model_validate_json(svc.cipher.decrypt(row.sealed))
        try:
            shipment = await svc.tms.shipment(session.key, row.awb, Priority.LIVE)
        except TmsError:
            result["unreadable"] += 1
            continue
        result["checked"] += 1
        async with svc.engine.begin() as conn:
            if shipment.opted_out:
                await svc.suppress(conn, contact)
                result["opted_out"] += 1
                continue
            if session.state in SETTLED or session.human:
                continue
            moved = shipment.next_attempt or shipment.status in MOVED
            # A reminder due by now may already have gone out before the failure.
            overdue = row.due is not None and row.due <= svc.clock()
            if not moved and not overdue:
                continue
            session.select(None)
            session.state = State.HANDOFF
            await svc.save(conn, chat, session)
            await svc.record(
                conn,
                chat,
                "handoff",
                f"Restored from backup · TMS shows {shipment.status}"
                if moved
                else "Restored from backup · a reminder may already have been sent",
            )
            result["handed_over"] += 1
    return result


async def main() -> int:
    engine = create_engine()
    guard = SingleWorker(engine, wait=1)
    try:
        with private_logs():
            secret = os.environ["OUTBOX_KEY"]
            await guard.acquire()
            await verify_key(engine, secret)
            async with httpx.AsyncClient() as http:
                svc = Conversations(Outbox(engine, TmsClient(http), secret), secret)
                result = await reconcile(svc)
    except RuntimeError as exc:
        print(exc)
        return 1
    finally:
        await guard.release()
        await engine.dispose()
    print(" · ".join(f"{k.replace('_', ' ')} {v}" for k, v in result.items()))
    if result["unreadable"]:
        print("Run this again before starting the app. Some shipments were not read.")
    return 1 if result["unreadable"] else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
