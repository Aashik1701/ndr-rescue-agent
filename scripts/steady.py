"""Steady NDR arrivals on an accelerated clock, a TMS double and scripted customers.

Nothing here contacts anyone. Receipts, replies and DELIVERED statuses are scripted,
so only quota, throughput and dispatch timing say anything about the app.
"""

import argparse
import asyncio
import json
import multiprocessing
import random
import time
from collections import deque
from datetime import datetime, timedelta
from itertools import pairwise
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import func, insert, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from app.agent.machine import IST
from app.config.operators import SHARED
from app.services.channel import receipt
from app.services.conversations import Conversations, chats
from app.services.desk import Desk
from app.services.intake import Intake
from app.services.outbox import Outbox
from app.services.outbox import table as operations
from app.services.pilot import measures
from app.tms.client import TmsClient
from tests.fake_tms import FakeTms, event
from tests.postgres import temporary_postgres

SPEED = 60  # virtual seconds per real second
ARRIVE = 2400  # virtual seconds of arrivals
DRAIN = 1860  # then long enough for every arrival to pass 30 minutes
LATENCY = 0.3  # virtual seconds per TMS call
LOST_WEBHOOKS = 0.2
EPOCH = datetime(2026, 12, 22, 9, tzinfo=IST)
KEY = "steady-double"
# Arrivals per minute, shipments already open in the TMS list.
CASES = [(0.28, 0), (0.28, 2000), (0.7, 2000), (5, 0), (5, 2000), (10, 0), (20, 0)]


def percentile(values, share):
    ordered = sorted(values)
    return round(ordered[int(share * (len(ordered) - 1))], 1) if ordered else None


async def simulate(engine, rate, standing):
    began = time.monotonic()

    def clock():
        return (time.monotonic() - began) * SPEED

    async def until(moment):
        await asyncio.sleep(max(0, moment - clock()) / SPEED)

    rng = random.Random(f"{rate}/{standing}")
    fake, sent, delivered = FakeTms(), [], set()
    listing = [event(f"OLD{i}") for i in range(standing)]

    async def transport(request):
        sent.append(clock())
        await asyncio.sleep(LATENCY / SPEED)
        params = request.url.params
        if request.url.path.endswith("/ndr") and "page" in params:
            size = int(params["per_page"])
            end = int(params["page"]) * size
            more = int(params["page"]) + 1 if end < len(listing) else None
            return httpx.Response(
                200, json={"data": listing[end - size : end], "next_page": more}
            )
        response = await fake(request)
        awb = request.url.path.split("/")[-1]
        if request.method == "GET" and awb in delivered:
            return httpx.Response(200, json={**response.json(), "status": "DELIVERED"})
        return response

    def now():
        return EPOCH + timedelta(seconds=clock())

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        client = TmsClient(http, clock=clock, sleep=lambda s: asyncio.sleep(s / SPEED))
        secret = Fernet.generate_key().decode()
        svc = Conversations(Outbox(engine, client, secret), secret, now)
        intake = Intake(svc, KEY)
        if standing:
            async with engine.begin() as conn:
                await conn.execute(
                    insert(chats),
                    [
                        {
                            "id": uuid4(),
                            "tenant": intake.tenant,
                            "contact": row["awb"],
                            "awb": row["awb"],
                            "ndr": row["ndr_id"],
                            "brand": "Example",
                            "reason": "ADDRESS_ISSUE",
                            "language": "en",
                            "status": "HANDOFF",
                            "received": EPOCH - timedelta(days=1),
                            "updated": EPOCH - timedelta(days=1),
                            "handoff": EPOCH - timedelta(days=1),
                            "sealed": b"",
                        }
                        for row in listing
                    ],
                )
        fresh = chats.c.awb.startswith("NEW")
        bucket = client.bucket(KEY)
        lag, waits, errors, published = [0.0], [], [], {}

        async def tick_quota():
            while True:
                start = time.monotonic()
                async with bucket.changed:
                    bucket.changed.notify_all()
                await asyncio.sleep(0.005)
                lag.append((time.monotonic() - start - 0.005) * SPEED)

        async def watch_inbox():
            """One reader for everybody, so customers never hold a connection."""
            query = select(chats.c.awb, chats.c.id, chats.c.opening_id).where(
                fresh, chats.c.dispatched_at.is_not(None)
            )
            async with engine.connect() as conn:
                rows = (await conn.execute(query)).all()
            for row in rows:
                seen = published.setdefault(row.awb, asyncio.Future())
                if not seen.done():
                    seen.set_result(row)

        async def every(task, seconds):
            while True:
                await task()
                await asyncio.sleep(seconds / SPEED)

        async def customer(awb):
            """Scripted shares. They are inputs, not findings about customers."""
            own = random.Random(awb + str(rate))
            row = await published.setdefault(awb, asyncio.Future())
            await asyncio.sleep(own.uniform(30, 600) / SPEED)
            if own.random() > 0.75:
                return
            await receipt(svc, row.id, row.opening_id, "delivered")
            if own.random() > 0.6:
                return
            await receipt(svc, row.id, row.opening_id, "opened")
            if own.random() > 0.5:
                return
            for words in (
                ("I will pay online", "yes")
                if own.random() < 0.3
                else (
                    "tomorrow evening",
                    "yes",
                )
            ):
                start = clock()
                await svc.receive(row.id, words, web_reply=True)
                waits.append(clock() - start)
            if own.random() < 0.5:
                delivered.add(awb)

        async def notify(awb):
            try:
                await intake.webhook(awb)
            except Exception as exc:  # noqa: BLE001 - reported, and polling recovers it
                errors.append(type(exc).__name__)

        moments, at = [], 0.0
        while (at := at + rng.expovariate(rate / 60)) < ARRIVE:
            moments.append(at)
        loops = [
            asyncio.create_task(t)
            for t in (
                tick_quota(),
                every(intake.tick, 3),
                every(watch_inbox, 10),
                every(intake.poll, 180),
                every(intake.delivery_check, 600),
                intake.backfill(),
            )
        ]
        people, dropped = [], 0
        for i, moment in enumerate(moments):
            await until(moment)
            awb = f"NEW{i}"
            row = event(awb)
            row["reason_code"] = "CUSTOMER_NOT_REACHABLE"
            row["attempted_at"] = now().isoformat()
            row["customer"]["phone"] = str(9100000000 + i)
            row["customer"]["preferred_language"] = "en"
            fake.ndrs[awb] = row
            listing.append(row)
            people.append(asyncio.create_task(customer(awb)))
            if rng.random() < LOST_WEBHOOKS:
                dropped += 1
            else:
                people.append(asyncio.create_task(notify(awb)))
        await until(ARRIVE)
        async with engine.connect() as conn:
            by_end = await conn.scalar(select(func.count()).where(fresh))
        await until(ARRIVE + DRAIN)
        for task in loops:
            if task.done():
                task.result()
        for task in (*people, *loops):
            task.cancel()
        results = await asyncio.gather(*people, *loops, return_exceptions=True)
        failed = [
            r
            for r in results
            if isinstance(r, Exception) and not isinstance(r, asyncio.CancelledError)
        ]
        assert not failed, failed[:3]
        elapsed = clock()
        await intake.delivery_check()
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    select(
                        chats.c.attempted_at,
                        chats.c.received,
                        chats.c.dispatched_at,
                        chats.c.chat_delivered_at,
                        chats.c.opened_at,
                        chats.c.replied_at,
                        chats.c.outcome,
                        chats.c.delivered,
                    ).where(fresh)
                )
            ).all()
            pending = await conn.scalar(
                select(func.count()).where(operations.c.status == "pending")
            )
        desk = (await Desk(svc, intake.tenant).list_cases({}, "", 0, SHARED))["metrics"]
        pilot = await measures(svc, intake.tenant)

    def stage(name):
        ages = [
            (getattr(r, name) - r.attempted_at).total_seconds()
            for r in rows
            if getattr(r, name)
        ]
        return {
            "count": len(ages),
            "within_30m": sum(a <= 1800 for a in ages),
            "p50_s": percentile(ages, 0.5),
            "p95_s": percentile(ages, 0.95),
        }

    window, peak = deque(), 0
    for moment in sent:
        window.append(moment)
        while window[0] <= moment - 60:
            window.popleft()
        peak = max(peak, len(window))
    assert all(b >= a for a, b in pairwise(sent)) and peak <= 30
    # A rescue is a DELIVERED status only. A booked attempt is counted on its own.
    booked = sum(r.outcome == "reattempt" for r in rows)
    landed = sum(r.delivered is not None for r in rows)
    assert desk["delivered"] == landed and desk["scheduled"] == booked
    assert pilot["measures"][0]["value"] is None
    assert pilot["cost"]["operating_inr"] is None
    never = len(moments) - len(rows)
    return {
        "arrivals_per_min": rate,
        "already_open": standing,
        "arrived": len(moments),
        "webhooks_lost": dropped,
        "webhook_errors": len(errors),
        "ingested_by_end_of_arrivals": by_end,
        "ingested": len(rows),
        "not_ingested": never,
        "created": stage("received"),
        "dispatched": stage("dispatched_at"),
        "scripted_delivered": stage("chat_delivered_at"),
        "scripted_opened": stage("opened_at"),
        "scripted_replied": stage("replied_at"),
        # Everything has had 30 minutes by now, so all that is missing is overdue.
        "dispatch_overdue": len(moments) - stage("dispatched_at")["count"],
        "desk_receipts_overdue": desk["delivery_overdue"],
        "desk_receipts_unknown": desk["delivery_unknown"],
        "requests": len(sent),
        "requests_per_min": round(len(sent) / elapsed * 60, 1),
        "peak_60s": peak,
        "customer_wait_p50_s": percentile(waits, 0.5),
        "customer_wait_p95_s": percentile(waits, 0.95),
        "scheduled": booked,
        "scripted_tms_delivered": landed,
        "writes_pending": pending,
        "clock_lag_max_s": round(max(lag), 1),
    }


async def child(url, rate, standing, results):
    engine = create_async_engine(url)
    try:
        results.put(await simulate(engine, rate, standing))
    finally:
        await engine.dispose()


def work(url, rate, standing, results):
    asyncio.run(child(url, rate, standing, results))


async def split(url, names):
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    async with engine.connect() as conn:
        # A template must have no other connection, so leave the original first.
        await conn.execute(text("SELECT 1"))
    await engine.dispose()
    admin = create_async_engine(
        make_url(url).set(database="template1"), isolation_level="AUTOCOMMIT"
    )
    async with admin.connect() as conn:
        for name in names:
            await conn.execute(text(f"CREATE DATABASE {name} TEMPLATE postgres"))
    await admin.dispose()


def main():
    names = [f"steady{i}" for i in range(len(CASES))]
    print(
        f"clock {SPEED}x accelerated, {ARRIVE // 60} virtual minutes of arrivals then "
        f"{DRAIN // 60} to drain, TMS double with {LATENCY}s per call, "
        f"{LOST_WEBHOOKS:.0%} of webhooks lost, disposable PostgreSQL"
    )
    with temporary_postgres() as url:
        asyncio.run(split(url, names))
        spawn = multiprocessing.get_context("spawn")
        results = spawn.Queue()
        running = [
            spawn.Process(
                target=work,
                args=(
                    make_url(url).set(database=name).render_as_string(False),
                    *case,
                    results,
                ),
            )
            for name, case in zip(names, CASES, strict=True)
        ]
        for process in running:
            process.start()
        for process in running:
            process.join()
        if any(process.exitcode for process in running):
            raise SystemExit("A scenario failed")
        found = [results.get(timeout=5) for _ in running]
    for result in sorted(
        found, key=lambda r: (r["arrivals_per_min"], r["already_open"])
    ):
        print(json.dumps(result))


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    main()
