import json
from datetime import timedelta
from types import EllipsisType
from uuid import UUID

from cryptography.fernet import InvalidToken
from sqlalchemy import case, func, or_, select, true, update

from app.agent.machine import Session, State
from app.agent.slots import available_slots
from app.agent.templates import day_name, say
from app.config.brands import policy_for
from app.config.operators import SHARED, Operator
from app.nlu.rules import FINANCE
from app.services import privacy
from app.services.channel import stage_metrics
from app.services.conversations import Conversations, chats, events, operations
from app.services.outbox import UNREAD, sent, state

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
    chats.c.owner,
    chats.c.purged,
    chats.c.ref,
]

# Who needs a person now. The stored handoff time is the first one only, so the wait
# comes from the messages: since the assistant stepped aside, or since the customer's
# first message that nobody has answered.
STUCK = timedelta(minutes=5)
on_desk = chats.c.status.in_((State.HANDOFF, "HUMAN"))
answer = (
    select(events.c.id, events.c.role, events.c.created)
    .where(
        on_desk,
        events.c.conversation == chats.c.id,
        events.c.role.in_(("agent", "desk", "handoff")),
    )
    .order_by(events.c.id.desc())
    .limit(1)
    .correlate(chats)
    .subquery("answer")
)
asked = events.alias("asked")
from_customer = (asked.c.conversation == chats.c.id) & (asked.c.role == "customer")
unanswered = (
    select(func.min(asked.c.created))
    .where(from_customer, asked.c.id > answer.c.id)
    .correlate(chats, answer)
    .scalar_subquery()
)
wrote = select(asked.c.id).where(from_customer).correlate(chats).exists()
since = case(
    (or_(chats.c.outcome == "no_reply", answer.c.role == "desk"), unanswered),
    (or_(chats.c.status == State.HANDOFF, wrote), answer.c.created),
    else_=None,
)
# Worked out once per case. The offset stops PostgreSQL from copying it into every use.
wait = (
    select(since.label("since"))
    .select_from(answer)
    .correlate(chats)
    .offset(0)
    .lateral("wait")
)
waiting_since = wait.c.since
# The reminder timer also runs while nobody has opened the greeting. That is not a
# customer who ignored us, so every screen and figure asks these two questions here.
silent = (chats.c.status == State.HANDOFF) & func.coalesce(
    chats.c.outcome == "no_reply", False
)
heard = chats.c.chat_delivered_at.is_not(None) | chats.c.replied_at.is_not(None) | wrote
uncontacted = ~heard & (silent | chats.c.status.startswith("AWAITING"))
shown = case((uncontacted, "NOT_CONTACTED"), (silent, "NO_REPLY"), else_=chats.c.status)
own = operations.alias("own")
attention = case(
    (
        (own.c.action == "opt-out")
        & (own.c.status == "rejected")
        & own.c.reviewed_at.is_(None),
        "stop_rejected",
    ),
    (
        waiting_since.is_not(None),
        case((chats.c.status == State.HANDOFF, "waiting"), else_="unanswered"),
    ),
    ((own.c.status == "pending") & (own.c.created < func.now() - STUCK), "stuck"),
    (chats.c.status == State.HANDOFF, "no_reply"),
    else_=None,
)
URGENCY = ("stop_rejected", "waiting", "unanswered", "stuck", "no_reply")
# A silent customer is worth a follow-up, but nobody is waiting. Silence is common, so
# counting it would bury the people who are.
urgent = attention.in_(URGENCY[:-1])
inbox = chats.outerjoin(own, own.c.identity == chats.c.operation).outerjoin(
    wait, true()
)


def visible(row) -> dict:
    """The case id opens the customer's own chat, where nothing is hidden. So the desk
    gets only its own reference until a lead asks to see the details."""
    return {**row, "id": row["ref"], "awb": privacy.reference(row["awb"])}


# Each requested change, as far as our own records can tell.
progress = case(
    (operations.c.status == "confirmed", "confirmed"),
    (
        (operations.c.status == "rejected") & ~sent & operations.c.error.in_(UNREAD),
        "cancelled",
    ),
    else_=state,
)


class Conflict(Exception):
    pass


class Desk:
    def __init__(self, svc: Conversations, tenant: str):
        self.svc = svc
        self.tenant = tenant

    async def list_cases(
        self,
        filters: dict,
        query: str,
        offset: int,
        operator: Operator = SHARED,
        view: str = "",
    ):
        scope = chats.c.tenant == self.tenant
        conditions = [scope]
        for name, value in filters.items():
            if name == "status" and value == "OPT_OUT_REJECTED":
                conditions.append(remote_stop == "rejected")
            elif name == "status" and value:
                conditions.append(shown == value)
            elif value:
                conditions.append(chats.c[name] == value)
        mine = chats.c.owner == operator.name
        if view:
            conditions.append(mine if view == "mine" else urgent)
        if query:
            # Matching any part of the number would let somebody guess the hidden rest.
            whole, size = func.upper(chats.c.awb), func.length(chats.c.awb)
            conditions.append(
                or_(
                    whole == query.upper(),
                    (size >= 12) & (func.right(whole, 4) == query.upper()),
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
            func.count(chats.c.handoff)
            .filter(chats.c.outcome.is_distinct_from("no_reply"))
            .label("handoffs"),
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
                select(func.count()).select_from(inbox).where(*conditions)
            )
            views = (
                (
                    await conn.execute(
                        select(
                            func.count().filter(urgent).label("attention"),
                            func.count().filter(mine).label("mine"),
                            func.count().filter(shown == "NO_REPLY").label("silent"),
                            func.count().filter(uncontacted).label("uncontacted"),
                        )
                        .select_from(inbox)
                        .where(scope)
                    )
                )
                .mappings()
                .one()
            )
            rows = (
                (
                    await conn.execute(
                        select(
                            *columns,
                            shown.label("stage"),
                            attention.label("attention"),
                            func.extract("epoch", now - waiting_since).label(
                                "waiting_seconds"
                            ),
                        )
                        .select_from(inbox)
                        .where(*conditions)
                        .order_by(
                            case(
                                {name: i for i, name in enumerate(URGENCY)},
                                value=attention,
                                else_=len(URGENCY),
                            ),
                            waiting_since,
                            chats.c.updated.desc(),
                            chats.c.id,
                        )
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
            "views": dict(views),
            "items": [visible(row) for row in rows],
        }

    def scope(self, chat: UUID):
        return ((chats.c.id == chat) | (chats.c.ref == chat)) & (
            chats.c.tenant == self.tenant
        )

    async def detail(self, chat: UUID, *, ops: bool, revealed: bool = False):
        condition = self.scope(chat) if ops else chats.c.id == chat
        async with self.svc.engine.connect() as conn:
            row = (
                (
                    await conn.execute(
                        select(
                            *columns,
                            shown.label("stage"),
                            chats.c.sealed,
                            chats.c.ndr,
                            chats.c.tenant,
                        ).where(condition)
                    )
                )
                .mappings()
                .first()
            )
            if not row:
                raise LookupError
            if not ops and (row["status"], row["outcome"]) == (
                State.HANDOFF,
                "no_reply",
            ):
                # The assistant still answers here, so do not promise a person.
                row = {**row, "status": State.AWAITING_INTENT}
            items = select(events).where(events.c.conversation == row["id"])
            if not ops:
                items = items.where(events.c.role.in_(("customer", "agent", "desk")))
            history = (
                await conn.execute(items.order_by(events.c.id.desc()).limit(500))
            ).all()
            changes = await self.changes(conn, row["id"]) if ops else []
        if ops:
            case = {
                k: v for k, v in row.items() if k not in ("sealed", "ndr", "tenant")
            }
            if not revealed:
                case = visible(case)
        else:
            case = {k: row[k] for k in ("awb", "brand", "status", "language")}
        if not ops and row["dispatched_at"] and row["status"] != State.OPTED_OUT:
            case["receipt_id"] = None if row["opened_at"] else row["opening_id"]
            case["receipt_delivered"] = row["chat_delivered_at"] is not None
        if not ops:
            case |= self.choices(row)
            case["cleared"] = row["purged"] is not None
            # A demo chat has its own test company, so nobody will find it on the desk.
            case["demo"] = row["tenant"] != self.tenant
        else:
            case["changes"] = changes
        case["events"] = [
            {
                "id": event.id,
                "role": event.role,
                "at": event.created,
                "text": self.svc.cipher.decrypt(event.sealed).decode(),
                **({"actor": event.actor} if ops else {}),
                # Lets the desk see that its own reply arrived, even when hidden.
                **(
                    {"submission": event.submission}
                    if ops and event.role == "desk"
                    else {}
                ),
            }
            for event in reversed(history)
        ]
        if ops and not revealed:
            known = (row["awb"], row["ndr"])
            case["events"] = privacy.history(case["events"], known, row["reason"])
        return case

    async def reveal(self, chat: UUID, operator: Operator) -> dict:
        """Everything about one case, unmasked. The record is written first."""
        async with self.svc.engine.begin() as conn:
            found = await conn.scalar(select(chats.c.id).where(self.scope(chat)))
            if not found:
                raise LookupError
            await self.svc.record(
                conn,
                found,
                "reveal",
                "Phone number, address and order numbers shown",
                actor=operator.name,
            )
        return await self.detail(chat, ops=True, revealed=True)

    async def changes(self, conn, chat: UUID) -> list[dict]:
        """What was asked of the TMS, oldest first. This never calls the TMS."""
        rows = await conn.execute(
            select(
                operations.c.action,
                progress.label("state"),
                operations.c.created,
                operations.c.sent_at,
                operations.c.error,
                operations.c.checked_at,
                operations.c.finding,
                operations.c.reviewed_at,
                operations.c.reviewed_by,
                operations.c.sealed,
            )
            .join(
                chats,
                (chats.c.tenant == operations.c.tenant)
                & (chats.c.ndr == operations.c.ndr)
                & (chats.c.awb == operations.c.awb),
            )
            .where(chats.c.id == chat)
            .order_by(operations.c.created, operations.c.identity)
        )
        found = []
        for row in rows.mappings():
            change = {k: v for k, v in row.items() if k != "sealed"}
            change["date"] = change["slot"] = None
            if row["action"] == "reattempt" and row["sealed"]:
                # The rest of the stored request holds the key. Take only the slot.
                try:
                    _, body = json.loads(self.svc.cipher.decrypt(row["sealed"]))
                    change |= {k: body[k] for k in ("date", "slot")}
                except InvalidToken:
                    pass
            found.append(change)
        return found

    def choices(self, row) -> dict:
        """What the customer's screen may offer. Address text stays in the chat."""
        policy = policy_for(row["brand"])
        extra = {"languages": policy.languages, "can": sorted(policy.allowed_actions)}
        if row["purged"] or not row["status"].startswith("AWAITING"):
            return extra
        session = Session.model_validate_json(self.svc.cipher.decrypt(row["sealed"]))
        if row["status"] == State.AWAITING_CONFIRM:
            extra["proposal"] = {
                "action": session.action,
                "date": session.fields.get("date"),
                "slot": session.fields.get("slot"),
            }
        if policy.permits("reattempt"):
            extra["options"] = [
                {
                    "date": day,
                    "text": day_name(session.lang, day),
                    "slots": [{"id": s, "text": say(session.lang, s)} for s in slots],
                }
                for day, slots in available_slots(self.svc.clock()).items()
            ]
        return extra

    async def act(
        self,
        chat: UUID,
        action: str,
        text: str | None,
        submission: UUID | None = None,
        operator: Operator = SHARED,
        holder: str | None | EllipsisType = ...,
    ):
        svc = self.svc
        async with svc.engine.connect() as conn:
            found = (
                await conn.execute(
                    select(chats.c.id, chats.c.contact).where(self.scope(chat))
                )
            ).first()
        if not found:
            raise LookupError
        chat, contact = found
        async with svc.lock(contact), svc.engine.begin() as conn:
            if action == "reply" and await svc.already_sent(
                conn, chat, "desk", submission
            ):
                return
            sealed, owner = (
                await conn.execute(
                    select(chats.c.sealed, chats.c.owner)
                    .where(chats.c.id == chat)
                    .with_for_update()
                )
            ).one()
            session = Session.model_validate_json(svc.cipher.decrypt(sealed))
            if await svc.suppressed(conn, contact) or session.state in (
                State.OPTED_OUT,
                State.EXECUTING,
                State.RESOLVED,
                State.CLOSED,
            ):
                raise Conflict("Conversation unavailable for takeover")
            other = session.human and owner not in (None, operator.name)
            # Only a lead may move or end somebody else's takeover.
            if other and (action == "reply" or not operator.can("lead")):
                raise Conflict(f"{owner} is handling this conversation.")
            # An old screen must not move or end a takeover it never showed.
            holds = owner if session.human else None
            if holder is not ... and holder != holds:
                raise Conflict(
                    "You already have this conversation."
                    if holds == operator.name
                    else f"This changed while you were looking. {holds} has it now."
                    if holds
                    else "This changed while you were looking. Nobody on the desk has it now."
                )
            if action == "take" and other:
                await svc.record(
                    conn,
                    chat,
                    "takeover",
                    f"Desk control moved from {owner}.",
                    actor=operator.name,
                )
            elif action == "take" and not session.human:
                session.human = True
                session.select(None)
                session.state = State.HANDOFF
                await svc.record(
                    conn,
                    chat,
                    "takeover",
                    "Desk took control. Automation paused.",
                    actor=operator.name,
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
                await svc.record(
                    conn, chat, "release", "Automation resumed", actor=operator.name
                )
            elif action == "reply" and session.human and text:
                if FINANCE.search(text.casefold()):
                    raise Conflict(
                        "Refunds, discounts and free delivery cannot be offered."
                    )
                await svc.record(
                    conn, chat, "desk", text, submission, actor=operator.name
                )
            else:
                raise Conflict("Refresh the conversation and check who has control.")
            await svc.save(conn, chat, session)
            await conn.execute(
                update(chats)
                .where(chats.c.id == chat)
                .values(owner=operator.name if session.human else None)
            )
