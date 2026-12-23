import asyncio
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest
from pydantic import ValidationError

from app.tms.client import TmsClient, TmsError, retry_seconds
from app.tms.limit import Bucket, Priority
from tests.clock import Clock
from tests.fake_tms import FakeTms


async def test_pagination_and_lookup():
    fake = FakeTms()
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http:
        client = TmsClient(http)
        assert [x.awb async for x in client.events("a")] == ["A1", "A2", "A3"]
        assert [r.url.params["page"] for r in fake.requests] == ["1", "2", "3"]
        assert (await client.lookup("a", "AWB1")).awb == "AWB1"
        assert (await client.shipment("b", "AWB1")).status == "NDR"
        assert fake.requests[-1].headers["Authorization"] == "Bearer b"
        with pytest.raises(ValidationError):
            await client.shipment("b", "../bad")


async def test_duplicate_and_negative_pincode_cache_by_tenant(caplog):
    fake = FakeTms()
    clock = Clock()
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http:
        client = TmsClient(http, clock=clock)
        pins = await asyncio.gather(
            *(client.pincode("private", "600001") for _ in range(10))
        )
        assert all(p.serviceable for p in pins)
        assert len(fake.requests) == 1
        assert not (await client.pincode("private", "999999")).serviceable
        assert not (await client.pincode("private", "999999")).serviceable
        await client.pincode("other", "600001")
        clock.now += 901
        await client.pincode("private", "600001")
        with pytest.raises(ValidationError):
            await client.pincode("private", "12345")
        assert len(fake.requests) == 4
        assert "private" not in caplog.text and "600001" not in caplog.text


async def test_retry_after_backoff_and_token_accounting():
    fake = FakeTms(429, 500, "connection")
    clock = Clock()
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http:
        client = TmsClient(http, sleep=clock.sleep, clock=clock)
        await client.shipment("a", "A")
        assert clock.sleeps[0] == 3
        assert 0.5 <= clock.sleeps[1] <= 0.7
        assert 1 <= clock.sleeps[2] <= 1.2
        assert client.bucket("a").tokens == pytest.approx(
            1 + sum(clock.sleeps[1:]) / 2.5
        )
        assert client.bucket("b").tokens == 4
        assert len(fake.requests) == 4
    assert (
        2
        < retry_seconds(format_datetime(datetime.now(UTC) + timedelta(seconds=4)))
        <= 4
    )


@pytest.mark.parametrize("status", [400, 401, 403, 404, 408, 409, 422])
async def test_non_rate_limit_client_errors_are_terminal(status):
    fake = FakeTms(status)
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http:
        with pytest.raises(TmsError) as caught:
            await TmsClient(http).shipment("a", "A")
        assert not caught.value.retryable
        assert len(fake.requests) == 1


async def test_priority_reserve_and_cancelled_waiter():
    clock = Clock()
    bucket = Bucket(clock)
    for _ in range(3):
        await bucket.acquire(Priority.BACKFILL)
    order = []

    async def wait(priority):
        await bucket.acquire(priority)
        order.append(priority)

    low = asyncio.create_task(wait(Priority.BACKFILL))
    mid = asyncio.create_task(wait(Priority.INTAKE))
    await asyncio.sleep(0)
    await asyncio.wait_for(wait(Priority.LIVE), 0.5)
    assert order == [Priority.LIVE]
    cancelled = asyncio.create_task(wait(Priority.LIVE))
    await asyncio.sleep(0)
    cancelled.cancel()
    with pytest.raises(asyncio.CancelledError):
        await cancelled
    clock.now += 5
    await bucket.cooldown(0)
    await asyncio.wait_for(mid, 0.5)
    assert not low.done()
    clock.now += 2.5
    await bucket.cooldown(0)
    await asyncio.wait_for(low, 0.5)
    assert order == [Priority.LIVE, Priority.INTAKE, Priority.BACKFILL]


async def test_burst_and_sustained_rate_below_limit():
    clock = Clock()
    bucket = Bucket(clock)
    for _ in range(4):
        await bucket.acquire(Priority.LIVE)
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(bucket.acquire(Priority.LIVE), 0.01)
    for _ in range(24):
        clock.now += 2.5
        await bucket.acquire(Priority.LIVE)
    assert clock.now == 60 and bucket.tokens == 0


async def test_contended_bucket_guarantees_progress_and_cooldown():
    clock = Clock()
    bucket = Bucket(clock)
    await bucket.cooldown(3)
    order = []

    async def wait(priority):
        await bucket.acquire(priority)
        order.append(priority)

    levels = (Priority.LIVE, Priority.INTAKE, Priority.BACKFILL)
    tasks = [asyncio.create_task(wait(level)) for level in levels for _ in range(24)]
    await asyncio.sleep(0)
    assert not order
    for i in range(80):
        clock.now += 2.5
        await bucket.cooldown(0)
        await asyncio.sleep(0)
        if i == 0:
            assert not order
    await asyncio.wait_for(asyncio.gather(*tasks), 1)
    assert order[:5] == [Priority.LIVE] * 4 + [Priority.INTAKE]
    assert order.index(Priority.BACKFILL) < 20
    assert len(order) == 72


async def test_pagination_rejects_repeated_page():
    async def repeat(request):
        assert request.url.params["per_page"] == "50"
        return httpx.Response(200, json={"data": [], "next_page": 1})

    async with httpx.AsyncClient(transport=httpx.MockTransport(repeat)) as http:
        with pytest.raises(TmsError, match="INVALID_PAGE"):
            _ = [page async for page in TmsClient(http).event_pages("key")]


async def test_recovered_writes_overtake_intake_without_starving_it():
    clock = Clock()
    bucket = Bucket(clock)
    await bucket.cooldown(3)
    order = []

    async def wait(priority):
        await bucket.acquire(priority)
        order.append(priority)

    # Intake was there first. Requests a customer confirmed still go ahead of it.
    crowd = [Priority.INTAKE] * 12 + [Priority.BACKFILL] * 12
    crowd += [Priority.RECOVERY] * 9 + [Priority.LIVE]
    tasks = [asyncio.create_task(wait(level)) for level in crowd]
    await asyncio.sleep(0)
    assert not order
    for _ in range(40):
        clock.now += 2.5
        await bucket.cooldown(0)
        await asyncio.sleep(0)
    await asyncio.wait_for(asyncio.gather(*tasks), 1)
    assert order[:4] == [Priority.LIVE] + [Priority.RECOVERY] * 3
    assert order[4] in (Priority.INTAKE, Priority.BACKFILL)
    last = max(i for i, level in enumerate(order) if level == Priority.RECOVERY)
    assert last <= 12
