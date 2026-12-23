"""Show stuck, failed and uncertain writes. Nothing here creates a new TMS write."""

import json

from cryptography.fernet import InvalidToken
from sqlalchemy import and_, case, func, or_, select, update

from app.agent.machine import State
from app.config.operators import SHARED, Operator
from app.services.conversations import Conversations, chats
from app.services.desk import Conflict
from app.services.outbox import table as rows
from app.tms.client import applied
from app.tms.limit import Priority

# Alert thresholds in seconds.
STUCK_WRITE = 300
STALE_WORKER = 60
OLD_HANDOFF = 1800

# Closed without asking the TMS whether an earlier request had landed.
UNREAD = ("CONTACT_OPTED_OUT", "BRAND_ACTION_DISABLED")
pending = rows.c.status == "pending"
sent = rows.c.sent_at.is_not(None)
state = case(
    (pending & (rows.c.error == "DECRYPTION_FAILED"), "blocked"),
    # A first request refused with 429 was not processed.
    (
        pending & (rows.c.error == "RATE_LIMIT") & (rows.c.attempts <= 1),
        "retrying",
    ),
    (pending & sent, "uncertain"),
    (pending & (rows.c.attempts > 0), "retrying"),
    (pending, "queued"),
    (sent & rows.c.error.in_(UNREAD), "uncertain"),
    else_="failed",
)
# STOP cancelling a write that never left is the intended result, not a failure.
attention = or_(
    pending,
    and_(
        rows.c.status == "rejected",
        rows.c.reviewed_at.is_(None),
        or_(sent, rows.c.error.not_in(UNREAD)),
    ),
)
STATES = ("queued", "retrying", "uncertain", "blocked", "failed")


class Recovery:
    def __init__(self, svc: Conversations, tenant: str):
        self.svc = svc
        self.tenant = tenant

    async def queue(self, operator: Operator = SHARED) -> dict:
        now = self.svc.clock()
        mine = rows.c.tenant == self.tenant
        age = func.extract("epoch", func.now() - rows.c.created)
        joined = rows.outerjoin(
            chats, (chats.c.tenant == rows.c.tenant) & (chats.c.ndr == rows.c.ndr)
        )
        async with self.svc.engine.connect() as conn:
            counts = dict(
                (
                    await conn.execute(
                        select(state.label("state"), func.count())
                        .where(mine, attention)
                        .group_by("state")
                    )
                ).all()
            )
            oldest = await conn.scalar(select(func.max(age)).where(mine, pending))
            items = (
                (
                    await conn.execute(
                        select(
                            rows.c.identity,
                            rows.c.awb,
                            rows.c.action,
                            state.label("state"),
                            rows.c.status,
                            rows.c.attempts,
                            rows.c.error,
                            rows.c.created,
                            rows.c.sent_at,
                            rows.c.due,
                            rows.c.checked_at,
                            rows.c.finding,
                            chats.c.brand,
                            (
                                chats.c.id if operator.can("agent") else chats.c.ref
                            ).label("conversation"),
                        )
                        .select_from(joined)
                        .where(mine, attention)
                        .order_by(rows.c.created, rows.c.identity)
                        .limit(100)
                    )
                )
                .mappings()
                .all()
            )
            waiting, since = (
                await conn.execute(
                    select(func.count(), func.min(chats.c.handoff)).where(
                        chats.c.tenant == self.tenant, chats.c.status == State.HANDOFF
                    )
                )
            ).one()
            elsewhere = await conn.scalar(
                select(func.count()).where(rows.c.tenant != self.tenant, pending)
            )
        return {
            "counts": {name: counts.get(name, 0) for name in STATES},
            "total": sum(counts.values()),
            "oldest_seconds": float(oldest) if oldest is not None else None,
            "items": [dict(row) for row in items],
            "handoffs": {
                "waiting": waiting,
                "oldest_seconds": (now - since).total_seconds() if since else None,
            },
            # Evaluation tenants are not visible to this desk. Only count them.
            "other_tenants_pending": elsewhere,
        }

    async def act(
        self, identity: str, action: str, note: str | None, operator: Operator = SHARED
    ):
        svc = self.svc
        async with svc.engine.connect() as conn:
            row = (
                await conn.execute(
                    select(rows, state.label("state"), chats.c.id.label("chat"))
                    .select_from(
                        rows.outerjoin(
                            chats,
                            (chats.c.tenant == rows.c.tenant)
                            & (chats.c.ndr == rows.c.ndr),
                        )
                    )
                    .where(rows.c.identity == identity, rows.c.tenant == self.tenant)
                )
            ).first()
        if not row:
            raise LookupError
        lock = svc.outbox.conversation_lock(row.tenant, row.awb, row.ndr)
        if lock.locked():
            raise Conflict("This request is being processed. Refresh in a moment.")
        async with lock:
            if row.status == "confirmed" or row.reviewed_at:
                raise Conflict("This request is already settled.")
            if action == "check":
                values, detail = await self.look(row)
            elif action == "retry":
                if row.status != "pending":
                    raise Conflict("A rejected request is never sent again.")
                # Same row, key and payload. Bookings are read back before sending.
                values, detail = {"due": func.now()}, "Retry requested"
            else:
                if row.status != "rejected":
                    raise Conflict("Only rejected requests can be closed.")
                if row.state == "uncertain" and not row.checked_at:
                    raise Conflict("Check the TMS first. This request may have landed.")
                if not note:
                    raise Conflict("Add a short note on what was done.")
                values = {"reviewed_at": func.now(), "reviewed_by": operator.name}
                detail = "Closed · " + note
            async with svc.engine.begin() as conn:
                changed = await conn.scalar(
                    update(rows)
                    .where(
                        rows.c.identity == identity,
                        rows.c.status == row.status,
                        rows.c.reviewed_at.is_(None),
                    )
                    .values(**values)
                    .returning(rows.c.identity)
                )
                if not changed:
                    raise Conflict("This request just changed. Refresh and try again.")
                if row.chat:
                    await svc.record(
                        conn,
                        row.chat,
                        "review" if action == "resolve" else "recovery",
                        f"{row.action} · {detail}",
                        actor=operator.name,
                    )

    async def look(self, row) -> tuple[dict, str]:
        """Read the shipment. This never writes to the TMS."""
        svc = self.svc
        try:
            key, body = json.loads(svc.cipher.decrypt(row.sealed))
        except InvalidToken:
            raise Conflict("The stored request cannot be read.") from None
        shipment = await svc.tms.shipment(key, row.awb, Priority.INTAKE)
        found = applied(shipment, row.action, body)
        shown = shipment.status
        if attempt := shipment.next_attempt:
            shown += f" {attempt.date} {attempt.slot}"
        finding = ("Applied" if found else "Not applied") + f" · TMS shows {shown}"
        return {"checked_at": func.now(), "finding": finding}, finding


def alerts(report: dict) -> list[str]:
    """Conditions somebody should act on. The runbook lists each response."""
    counts, found = report["counts"], []
    if any(w["seconds"] > STALE_WORKER for w in report["workers"].values()):
        found.append("A background worker has stopped responding")
    if counts["blocked"]:
        found.append("Requests cannot be decrypted. Check OUTBOX_KEY")
    if (report["oldest_seconds"] or 0) > STUCK_WRITE:
        found.append("A request has waited more than 5 minutes")
    if counts["uncertain"]:
        found.append("The TMS may hold changes we have not confirmed")
    if counts["failed"]:
        found.append("Rejected requests need a review")
    if (report["handoffs"]["oldest_seconds"] or 0) > OLD_HANDOFF:
        found.append("A customer has waited more than 30 minutes for the desk")
    if report["intake"]["sync"] == "Retrying":
        found.append("New shipments cannot be read from the TMS")
    return found
