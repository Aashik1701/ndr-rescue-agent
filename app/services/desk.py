from uuid import UUID

from sqlalchemy import func, or_, select

from app.agent.machine import Session, State
from app.nlu.rules import FINANCE
from app.services.channel import stage_metrics
from app.services.conversations import Conversations, chats, events, operations

# One remote operation belongs to the originating shipment. Show its
# state on every case suppressed by the same tenant-scoped contact.
origin = chats.alias("stop_origin")
remote_stop = (
    select(operations.c.status)
    .join(origin, origin.c.operation == operations.c.identity)
    .where(
        origin.c.contact == chats.c.contact,
        origin.c.tenant == chats.c.tenant,
        operations.c.action == "opt-out",
    )
    .order_by(operations.c.created.desc())
    .limit(1)
    .scalar_subquery()
)

columns = [
    remote_stop.label("remote_opt_out"),
    chats.c.id,
    chats.c.awb,
    chats.c.brand,
    chats.c.reason,
    chats.c.language,
    chats.c.status,
    chats.c.outcome,
    chats.c.updated,
    chats.c.received,
    chats.c.opening_id,
    chats.c.attempted_at,
    chats.c.dispatched_at,
    chats.c.chat_delivered_at,
    chats.c.opened_at,
    chats.c.replied_at,
    chats.c.delivered,
]


class Conflict(Exception):
    pass


class Desk:
    def __init__(self, svc: Conversations, tenant: str):
        self.svc = svc
        self.tenant = tenant

    async def list_cases(self, filters: dict, query: str, offset: int):
        scope = chats.c.tenant == self.tenant
        conditions = [scope]
        for name, value in filters.items():
            if name == "status" and value == "OPT_OUT_REJECTED":
                conditions.append(remote_stop == "rejected")
            elif value:
                conditions.append(chats.c[name] == value)
        if query:
            conditions.append(
                or_(
                    chats.c.awb.icontains(query, autoescape=True),
                    chats.c.brand.icontains(query, autoescape=True),
                )
            )
        duration = func.extract("epoch", chats.c.resolved - chats.c.received)
        now = self.svc.clock()
        stats = select(
            func.count().label("total"),
            func.count(chats.c.opening_id).label("eligible"),
            func.count(chats.c.dispatched_at).label("dispatched"),
            func.count(chats.c.chat_delivered_at).label("contacted"),
            func.count(chats.c.opened_at).label("opened"),
            func.count(chats.c.replied_at).label("replied"),
            func.count(chats.c.delivered)
            .filter(chats.c.chat_delivered_at.is_not(None))
            .label("reached_delivered"),
            *stage_metrics(chats.c.dispatched_at, "dispatch", now),
            *stage_metrics(chats.c.chat_delivered_at, "delivery", now),
            func.count(chats.c.resolved).label("resolved"),
            func.count(chats.c.handoff).label("handoffs"),
            func.count(chats.c.delivered).label("delivered"),
            func.count(chats.c.awb.distinct())
            .filter(chats.c.delivered.is_not(None))
            .label("delivered_shipments"),
            func.count().filter(chats.c.outcome == "reattempt").label("scheduled"),
            func.sum(chats.c.model_cost).label("cost"),
            func.percentile_cont(0.5).within_group(duration).label("median"),
        ).where(scope)
        async with self.svc.engine.connect() as conn:
            metrics = dict((await conn.execute(stats)).mappings().one())
            for stage in ("dispatch", "delivery"):
                metrics[stage + "_within_30m_pct"] = (
                    100 * metrics[stage + "_within_30m"] / metrics["eligible"]
                    if metrics["eligible"]
                    else None
                )
            metrics["cost"] = float(metrics["cost"] or 0)
            metrics["cost_per_rescue"] = (
                metrics["cost"] / metrics["delivered_shipments"]
                if metrics["delivered_shipments"]
                else None
            )
            metrics["rescued"] = (
                100 * metrics["reached_delivered"] / metrics["contacted"]
                if metrics["reached_delivered"] and metrics["contacted"]
                else None
            )
            brands = (
                await conn.scalars(
                    select(chats.c.brand)
                    .where(scope)
                    .distinct()
                    .order_by(chats.c.brand)
                )
            ).all()
            count = await conn.scalar(
                select(func.count()).select_from(chats).where(*conditions)
            )
            rows = (
                (
                    await conn.execute(
                        select(*columns)
                        .where(*conditions)
                        .order_by(chats.c.updated.desc(), chats.c.id)
                        .limit(40)
                        .offset(offset)
                    )
                )
                .mappings()
                .all()
            )
        return {
            "metrics": metrics,
            "brands": brands,
            "count": count,
            "items": [dict(row) for row in rows],
        }

    async def detail(self, chat: UUID, *, ops: bool):
        condition = chats.c.id == chat
        if ops:
            condition &= chats.c.tenant == self.tenant
        async with self.svc.engine.connect() as conn:
            row = (
                (await conn.execute(select(*columns).where(condition)))
                .mappings()
                .first()
            )
            if not row:
                raise LookupError
            items = select(events).where(events.c.conversation == chat)
            if not ops:
                items = items.where(events.c.role.in_(("customer", "agent", "desk")))
            history = (
                await conn.execute(items.order_by(events.c.id.desc()).limit(500))
            ).all()
        case = (
            dict(row)
            if ops
            else {k: row[k] for k in ("awb", "brand", "status", "language")}
        )
        if not ops and row["dispatched_at"] and row["status"] != State.OPTED_OUT:
            case["receipt_id"] = None if row["opened_at"] else row["opening_id"]
            case["receipt_delivered"] = row["chat_delivered_at"] is not None
        case["events"] = [
            {
                "id": event.id,
                "role": event.role,
                "at": event.created,
                "text": self.svc.cipher.decrypt(event.sealed).decode(),
            }
            for event in reversed(history)
        ]
        return case

    async def act(
        self, chat: UUID, action: str, text: str | None, submission: UUID | None = None
    ):
        svc = self.svc
        async with svc.engine.connect() as conn:
            contact = await conn.scalar(
                select(chats.c.contact).where(
                    chats.c.id == chat, chats.c.tenant == self.tenant
                )
            )
        if not contact:
            raise LookupError
        async with svc.lock(contact), svc.engine.begin() as conn:
            if action == "reply" and await svc.already_sent(
                conn, chat, "desk", submission
            ):
                return
            sealed = await conn.scalar(
                select(chats.c.sealed).where(chats.c.id == chat).with_for_update()
            )
            session = Session.model_validate_json(svc.cipher.decrypt(sealed))
            if await svc.suppressed(conn, contact) or session.state in (
                State.OPTED_OUT,
                State.EXECUTING,
                State.RESOLVED,
                State.CLOSED,
            ):
                raise Conflict("Conversation unavailable for takeover")
            if action == "take" and not session.human:
                session.human = True
                session.select(None)
                session.state = State.HANDOFF
                await svc.record(
                    conn, chat, "takeover", "Desk took control. Automation paused."
                )
            elif action == "release" and session.human:
                session.human = False
                session.replied = True
                session.state = (
                    State.RESOLVED
                    if session.outcome
                    in ("rto", "prepaid", "address_update", "reattempt")
                    else State.AWAITING_INTENT
                )
                if session.outcome == "no_reply":
                    session.outcome = None
                await svc.record(conn, chat, "release", "Automation resumed")
            elif action == "reply" and session.human and text:
                if FINANCE.search(text.casefold()):
                    raise Conflict(
                        "Refunds, discounts and free delivery cannot be offered."
                    )
                await svc.record(conn, chat, "desk", text, submission)
            else:
                raise Conflict("Refresh the conversation and check who has control.")
            await svc.save(conn, chat, session)
