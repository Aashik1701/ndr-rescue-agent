"""Run the pilot backlog against a simulated TMS and accelerated limiter clock."""

import asyncio
import json
import time
from collections import deque
from pathlib import Path

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import create_async_engine

from app.services.conversations import Conversations, chats
from app.services.intake import Intake
from app.services.outbox import Outbox
from app.tms.client import TmsClient
from tests.clock import Clock
from tests.fake_tms import FakeTms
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

    async def transport(request):
        nonlocal total, peak, pages
        total += 1
        while window and window[0] <= clock() - 60:
            window.popleft()
        window.append(clock())
        peak = max(peak, len(window))
        assert peak <= 30
        if total == 100:
            return httpx.Response(
                429,
                headers={"Retry-After": "3"},
                json={"error": {"code": "RATE_LIMIT"}},
            )
        if request.url.path.endswith("/ndr"):
            pages += 1
            page = int(request.url.params["page"])
            size = int(request.url.params["per_page"])
            end = page * size
            return httpx.Response(
                200,
                json={
                    "data": rows[end - size : end],
                    "next_page": page + 1 if end < len(rows) else None,
                },
            )
        return await fake(request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        client = TmsClient(http, clock=clock, sleep=clock.sleep)
        secret = Fernet.generate_key().decode()
        svc = Conversations(Outbox(engine, client, secret), secret)
        key = "local-backlog"
        intake = Intake(svc, key)
        bucket = client.bucket(key)

        async def advance():
            while True:
                await asyncio.sleep(0.001)
                async with bucket.changed:
                    if any(bucket.queues):
                        clock.now += bucket.seconds_per_token
                        bucket.changed.notify_all()

        async def count():
            async with engine.connect() as conn:
                return await conn.scalar(select(func.count()).select_from(chats))

        async with asyncio.TaskGroup() as group:
            timer = group.create_task(advance())
            worker = group.create_task(intake.backfill())
            await intake.poll()
            print("pages", pages, "persisted after poll", await count(), flush=True)
            async with asyncio.timeout(240):
                for threshold in range(100, 2000, 100):
                    while await count() < threshold:
                        await asyncio.sleep(0.05)
                    async with engine.connect() as conn:
                        chat = await conn.scalar(
                            select(chats.c.id)
                            .order_by(chats.c.received)
                            .offset(threshold - 1)
                            .limit(1)
                        )
                    start = time.perf_counter()
                    assert await svc.receive(chat, "pay online")
                    assert await svc.receive(chat, "yes")
                    samples.append(round((time.perf_counter() - start) * 1000, 1))
                    print(threshold, clock(), samples[-1], flush=True)
                while await count() < 2000:
                    await asyncio.sleep(0.05)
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
            "max pair ms",
            max(samples),
        )
        assert pages == 40 and len(fake.applied) == len(samples)


async def main(url):
    engine = create_async_engine(url)
    try:
        await run(engine)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    with temporary_postgres() as url:
        asyncio.run(main(url))
