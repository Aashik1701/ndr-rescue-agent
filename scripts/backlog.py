"""Run the pilot backlog against a simulated TMS and accelerated limiter clock."""

import asyncio
import json
import time
from collections import Counter, deque
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import create_async_engine

from app.services.channel import dispatch, stage_metrics
from app.services.conversations import Conversations, chats
from app.services.intake import Intake
from app.services.outbox import Outbox
from app.tms.client import TmsClient
from app.tms.limit import Bucket, Priority
from tests.clock import Clock
from tests.fake_tms import FakeTms, event
from tests.postgres import temporary_postgres


async def run(engine):
    rows = [
        json.loads(line)
        for line in Path("data/pack/ndr_events.jsonl").read_text().splitlines()
    ]
    assert len(rows) == 2000
    clock = Clock()
    fake = FakeTms()
    window = deque()
    total = peak = pages = 0
    samples = []
    quota_waits = []
    checks = Counter()
    failures = {}
    fresh = chats.c.awb.startswith("SIMFRESH")
    mixed = rows.copy()

    async def transport(request):
        nonlocal total, peak, pages
        total += 1
        while window and window[0] <= clock() - 60:
            window.popleft()
        window.append(clock())
        peak = max(peak, len(window))
        assert peak <= 30
        if total in (100, 600, 1200):
            failures[total] = (request.method, request.url, clock())
        if total == 600:
            return httpx.Response(500)
        if total == 1200:
            raise httpx.ReadTimeout("controlled timeout")
        if total == 100:
            return httpx.Response(
                429,
                headers={"Retry-After": "3"},
                json={"error": {"code": "RATE_LIMIT"}},
            )
        for number, (method, url, at) in list(failures.items()):
            if method == request.method and url == request.url:
                print(
                    "recovered request",
                    number,
                    "after virtual seconds",
                    round(clock() - at, 2),
                    flush=True,
                )
                del failures[number]
        if request.url.path.endswith("/ndr"):
            pages += 1
            page = int(request.url.params["page"])
            size = int(request.url.params["per_page"])
            end = page * size
            return httpx.Response(
                200,
                json={
                    "data": mixed[end - size : end],
                    "next_page": page + 1 if end < len(mixed) else None,
                },
            )
        if request.method == "GET":
            checks[request.url.path.split("/")[-1]] += 1
        return await fake(request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        client = TmsClient(http, clock=clock, sleep=clock.sleep)
        secret = Fernet.generate_key().decode()
        epoch = max(datetime.fromisoformat(row["attempted_at"]) for row in rows)
        svc = Conversations(
            Outbox(engine, client, secret),
            secret,
            lambda: epoch + timedelta(seconds=clock()),
        )
        key = "local-backlog"
        intake = Intake(svc, key)

        class TimedBucket(Bucket):
            async def acquire(self, priority):
                before = clock()
                await super().acquire(priority)
                if priority == Priority.LIVE:
                    quota_waits.append(clock() - before)

        bucket = TimedBucket(clock)
        client.buckets[intake.tenant] = bucket

        async def advance():
            while True:
                await asyncio.sleep(0.001)
                async with bucket.changed:
                    if any(bucket.queues):
                        clock.now += bucket.seconds_per_token
                        bucket.changed.notify_all()

        async def publish():
            while True:
                due = clock() + 3
                while clock() < due:
                    await asyncio.sleep(0.01)
                await dispatch(svc)

        async def count():
            async with engine.connect() as conn:
                return await conn.scalar(
                    select(func.count()).select_from(chats).where(~fresh)
                )

        async with asyncio.TaskGroup() as group:
            timer = group.create_task(advance())
            publisher = group.create_task(publish())
            worker = group.create_task(intake.backfill())
            await intake.poll()
            print("pages", pages, "persisted after poll", await count(), flush=True)
            async with asyncio.timeout(240):
                for threshold in range(100, 2000, 100):
                    while await count() < threshold:
                        await asyncio.sleep(0.05)
                    scan = None
                    if threshold % 200 == 0:
                        # New event on the last page exercises discovery during recovery.
                        item = event(f"SIMFRESH{threshold}")
                        item["attempted_at"] = svc.clock().isoformat()
                        mixed.append(item)
                        scan = group.create_task(intake.poll())
                    async with engine.connect() as conn:
                        chat = await conn.scalar(
                            select(chats.c.id)
                            .where(~fresh)
                            .order_by(chats.c.received, chats.c.id)
                            .offset(threshold - 1)
                            .limit(1)
                        )
                    start = time.perf_counter()
                    assert await svc.receive(chat, "pay online")
                    assert await svc.receive(chat, "yes")
                    samples.append(round((time.perf_counter() - start) * 1000, 1))
                    print(
                        "backlog",
                        threshold,
                        "virtual s",
                        round(clock(), 2),
                        "live wall ms",
                        samples[-1],
                        "last live quota wait (virtual s)",
                        quota_waits[-1],
                        flush=True,
                    )
                    if scan:
                        await scan
                while await count() < 2000:
                    await asyncio.sleep(0.05)
            publisher.cancel()
            timer.cancel()
            worker.cancel()
        print(
            "persisted",
            await count(),
            "virtual seconds",
            clock(),
            "requests",
            total,
            "peak",
            peak,
            "confirmed",
            len(fake.applied),
            "pages",
            pages,
            "median pair ms",
            median(samples),
            "live quota samples",
            len(quota_waits),
            "max live virtual quota seconds",
            max(quota_waits),
            "max pair ms",
            max(samples),
        )
        await dispatch(svc)
        async with engine.connect() as conn:
            for label, scope, size in (
                ("historical", ~fresh, 2000),
                ("fresh", fresh, 9),
            ):
                result = (
                    (
                        await conn.execute(
                            select(
                                func.count(chats.c.opening_id).label("eligible"),
                                func.count(chats.c.dispatched_at).label("dispatched"),
                                func.count(chats.c.chat_delivered_at).label("receipts"),
                                *stage_metrics(
                                    chats.c.dispatched_at, "dispatch", svc.clock()
                                ),
                                *stage_metrics(
                                    chats.c.chat_delivered_at, "delivery", svc.clock()
                                ),
                            ).where(scope)
                        )
                    )
                    .mappings()
                    .one()
                )
                print("Simulated inbox", label, dict(result))
                assert (
                    result["eligible"] == result["dispatched"] == size
                    and result["receipts"] == 0
                )
        print("opt-out checks", sum(checks.values()), "distinct AWBs", len(checks))
        assert len(quota_waits) >= len(samples)
        assert checks == Counter(row["awb"] for row in mixed)
        assert (
            not failures
            and pages == 40 + 9 * 41
            and len(fake.applied) == len(samples) == 19
        )


async def main(url):
    engine = create_async_engine(url)
    try:
        await run(engine)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    with temporary_postgres() as url:
        asyncio.run(main(url))
