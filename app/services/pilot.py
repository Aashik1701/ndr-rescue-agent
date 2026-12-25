"""Pilot measures over deduplicated shipments. Missing evidence stays unknown."""

from datetime import datetime, timedelta

from sqlalchemy import func, select

from app.agent.machine import State
from app.services.conversations import Conversations, chats
from app.services.desk import heard, silent, uncontacted

# A scheduled attempt has this long to show DELIVERED before it counts against us.
OBSERVE = timedelta(days=7)


def share(part: int, whole: int) -> float | None:
    return 100 * part / whole if whole else None


async def measures(
    svc: Conversations,
    tenant: str,
    start: datetime | None = None,
    end: datetime | None = None,
    brand: str = "",
) -> dict:
    now = svc.clock()
    where = [chats.c.tenant == tenant]
    if start:
        where.append(chats.c.received >= start)
    if end:
        where.append(chats.c.received < end)
    if brand:
        where.append(chats.c.brand == brand)
    booked = chats.c.outcome == "reattempt"
    accepted = chats.c.resolved.is_not(None)
    # One row per shipment. A repeat NDR on the same AWB is not a new shipment.
    s = (
        select(
            chats.c.awb,
            func.min(chats.c.attempted_at).label("failed"),
            func.min(chats.c.resolved).label("resolved"),
            func.min(chats.c.resolved).filter(booked).label("booked"),
            func.min(chats.c.delivered).label("delivered"),
            func.min(chats.c.chat_delivered_at).label("reached"),
            func.min(chats.c.replied_at).label("replied"),
            func.bool_or(accepted & (chats.c.outcome == "address_update")).label(
                "address"
            ),
            func.bool_or(accepted & (chats.c.outcome == "prepaid")).label("prepaid"),
            func.bool_or(accepted & (chats.c.outcome == "rto")).label("sent_back"),
            func.bool_or(chats.c.handoff.is_not(None) & ~silent).label("person"),
            func.bool_and(silent).label("silent"),
            func.bool_or(heard).label("heard"),
            func.bool_and(uncontacted).label("uncontacted"),
            func.min(chats.c.received).label("received"),
            func.count(chats.c.opening_id).label("openings"),
            func.bool_or(chats.c.outcome == "rto").label("returned"),
            func.bool_and(chats.c.status == State.OPTED_OUT).label("stopped"),
            func.sum(chats.c.model_cost).label("cost"),
        )
        .where(*where)
        .group_by(chats.c.awb)
        .subquery()
    )
    c = s.c
    n = func.count()
    known = c.failed.is_not(None)
    delivered = c.booked.is_not(None) & c.delivered.is_not(None)
    mature = c.booked <= now - OBSERVE
    eligible = c.openings > 0
    wait = func.extract("epoch", c.reached - c.failed)
    took = func.extract("epoch", c.resolved - c.failed)
    timed = c.resolved.is_not(None) & known & (took >= 0)
    async with svc.engine.connect() as conn:
        r = (
            await conn.execute(
                select(
                    n.label("shipments"),
                    n.filter(c.returned).label("returns"),
                    n.filter(c.booked.is_not(None)).label("booked"),
                    n.filter(delivered).label("delivered"),
                    n.filter(delivered & mature).label("mature_delivered"),
                    n.filter(mature).label("mature"),
                    n.filter(timed).label("timed"),
                    n.filter(c.resolved.is_not(None) & ~timed).label("untimed"),
                    n.filter(c.resolved.is_(None)).label("unresolved"),
                    func.percentile_cont(0.5)
                    .within_group(took)
                    .filter(timed)
                    .label("median"),
                    n.filter(eligible).label("eligible"),
                    n.filter(eligible & known & wait.between(0, 1800)).label("quick"),
                    n.filter(eligible & known & c.reached.is_(None)).label("unreached"),
                    n.filter(eligible & (~known | (wait < 0))).label("undated"),
                    n.filter(c.heard).label("reached"),
                    n.filter(eligible & c.replied.is_not(None)).label("replied"),
                    n.filter(c.resolved.is_not(None)).label("resolved"),
                    n.filter(c.address).label("address"),
                    n.filter(c.prepaid).label("prepaid"),
                    n.filter(c.sent_back).label("sent_back"),
                    n.filter(c.person).label("person"),
                    n.filter(c.silent & ~c.uncontacted).label("silent"),
                    n.filter(c.uncontacted).label("uncontacted"),
                    n.filter(c.stopped).label("stopped"),
                    func.min(c.received).label("first"),
                    func.max(c.received).label("last"),
                    n.filter(c.delivered.is_not(None)).label("all_delivered"),
                    func.coalesce(func.sum(c.cost), 0).label("cost"),
                ).select_from(s)
            )
        ).one()
    return {
        "shipments": r.shipments,
        "as_of": now,
        "first": r.first,
        "last": r.last,
        # Counts of shipments. None of them is a rate or a promise.
        "summary": {
            "greeted": r.eligible,
            "reached": r.reached,
            "replied": r.replied,
            "resolved": r.resolved,
            "booked": r.booked,
            "address": r.address,
            "prepaid": r.prepaid,
            "sent_back": r.sent_back,
            "delivered": r.delivered,
            "mature": r.mature,
            "mature_delivered": r.mature_delivered,
            "median_seconds": float(r.median) if r.median is not None else None,
            "timed": r.timed,
            "person": r.person,
            "silent": r.silent,
            "uncontacted": r.uncontacted,
            "stopped": r.stopped,
            "model": svc.model is not None,
        },
        "observation_days": OBSERVE.days,
        "measures": [
            {
                "name": "Returned / dispatched shipments",
                "unit": "%",
                "value": None,
                "target": "below 24 (baseline 31, unverified)",
                "numerator": r.returns,
                "denominator": None,
                "pending": r.unresolved,
                "unknown": r.shipments - r.returns,
                "note": "The TMS gives no dispatched count. Only returns asked for in chat are seen.",
            },
            {
                "name": "Delivered / scheduled re-attempts",
                "unit": "%",
                "value": share(r.mature_delivered, r.mature),
                "target": "above 70",
                "numerator": r.mature_delivered,
                "denominator": r.mature,
                "pending": r.booked - r.mature,
                "unknown": r.mature - r.mature_delivered,
                "note": f"Counts bookings at least {OBSERVE.days} days old. Unknown means no DELIVERED status was seen.",
            },
            {
                "name": "Median time from failed attempt to resolution",
                "unit": "s",
                "value": float(r.median) if r.median is not None else None,
                "target": "below 7200",
                "numerator": None,
                "denominator": r.timed,
                "pending": r.unresolved,
                "unknown": r.untimed,
                "note": "Resolved means the TMS accepted the request, not that a parcel arrived.",
            },
            {
                "name": "Reached within 30 minutes",
                "unit": "%",
                "value": share(r.quick, r.eligible),
                "target": "every eligible customer",
                "numerator": r.quick,
                "denominator": r.eligible,
                "pending": r.unreached,
                "unknown": r.undated,
                "note": "Browser receipt in the simulated inbox, not a real messaging channel.",
            },
        ],
        "cost": {
            "model_inr": float(r.cost),
            "delivered_shipments": r.all_delivered,
            "model_inr_per_delivered": float(r.cost) / r.all_delivered
            if r.all_delivered
            else None,
            "operating_inr": None,
        },
    }
