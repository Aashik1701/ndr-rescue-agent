import asyncio
import json
from contextlib import asynccontextmanager

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import create_async_engine

from app.services.outbox import Outbox, table
from app.tms.client import TmsClient
from app.tms.identity import operation_id, tenant_hash
from tests.clock import Clock
from tests.fake_tms import FakeTms

KEY = "private-tenant"
ARGS = KEY, "AWB1", "NDR1", "reattempt"
BODY = {"slot": "morning", "date": "2026-12-24", "note": "private-note"}


@asynccontextmanager
async def dispatcher(engine, fake, secret=None, attempts=4):
    clock = Clock()
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http:
        client = TmsClient(http, attempts=attempts, sleep=clock.sleep, clock=clock)
        yield Outbox(engine, client, secret or Fernet.generate_key().decode())


async def stored(engine):
    async with engine.connect() as conn:
        return (await conn.execute(select(table))).one()


@pytest.mark.parametrize(
    "fault", [500, 429, "connection", "timeout", "lost", "malformed", "wrong"]
)
async def test_retry_durable_and_exactly_one_booking(engine, fault):
    fake = FakeTms(fault)
    expected = operation_id(*ARGS, BODY)

    async def check_before_request():
        row = await stored(engine)
        assert row.identity == expected and row.status == "pending"
        assert row.tenant == tenant_hash(KEY)
        assert KEY.encode() not in row.sealed and b"private-note" not in row.sealed

    fake.before_write = check_before_request
    async with dispatcher(engine, fake) as outbox:
        result = await outbox.submit(*ARGS, BODY)
        assert result.status == "confirmed"
        assert (await stored(engine)).status == "confirmed"
    assert len(fake.requests) == 2
    assert fake.bookings == 1
    for request in fake.requests:
        assert request.headers["Idempotency-Key"] == expected
        assert json.loads(request.content) == BODY


async def test_duplicate_messages_and_changed_slot(engine):
    fake = FakeTms()
    async with dispatcher(engine, fake) as outbox:
        results = await asyncio.gather(*(outbox.submit(*ARGS, BODY) for _ in range(20)))
        assert all(r.status == "confirmed" for r in results)
        changed = await outbox.submit(*ARGS, {**BODY, "slot": "evening"})
        assert changed.status == "handoff" and "desk" in changed.notice
    assert fake.bookings == len(fake.requests) == 1


async def test_conflicting_simultaneous_reschedules(engine):
    fake = FakeTms()
    async with dispatcher(engine, fake) as outbox:
        results = await asyncio.gather(
            outbox.submit(*ARGS, BODY),
            outbox.submit(*ARGS, {**BODY, "slot": "evening"}),
        )
    assert {r.status for r in results} == {"confirmed", "handoff"}
    assert fake.bookings == len(fake.requests) == 1


async def test_request_deadline_then_recovery_with_fresh_pool(engine, postgres):
    fake = FakeTms("stall")
    secret = Fernet.generate_key().decode()
    async with dispatcher(engine, fake, secret) as outbox:
        result = await outbox.submit(*ARGS, BODY, deadline=0.4)
        assert fake.committed.is_set()
        assert result.status == "pending" and "not yet been confirmed" in result.notice
        assert (await stored(engine)).status == "pending"
    await engine.dispose()
    restarted = create_async_engine(postgres, hide_parameters=True)
    try:
        async with dispatcher(restarted, fake, secret) as worker:
            await worker.drain()
            await worker.drain()
            assert (await stored(restarted)).status == "confirmed"
    finally:
        await restarted.dispose()
    assert len(fake.requests) == 2 and fake.bookings == 1
    first, second = fake.requests
    assert first.headers["Idempotency-Key"] == second.headers["Idempotency-Key"]
    assert first.content == second.content


async def test_exhausted_retry_budget_backoff_then_worker(engine):
    fake = FakeTms(500, 500)
    async with dispatcher(engine, fake, attempts=2) as outbox:
        result = await outbox.submit(*ARGS, BODY)
        assert result.status == "pending"
        await outbox.drain()
        assert len(fake.requests) == 2
        async with engine.begin() as conn:
            await conn.execute(update(table).values(due=func.now()))
        await outbox.drain()
        assert (await stored(engine)).status == "confirmed"
        assert fake.bookings == 1


async def test_permanent_rejection_never_retried(engine):
    fake = FakeTms(422)
    async with dispatcher(engine, fake) as outbox:
        for _ in range(2):
            result = await outbox.submit(
                KEY,
                "A",
                "N",
                "address",
                {
                    "line1": "House 2",
                    "city": "Chennai",
                    "landmark": "Park",
                    "pincode": "999999",
                },
            )
            assert result.status == "rejected" and result.error == "NOT_SERVICEABLE"
        await outbox.drain()
        assert len(fake.requests) == 1
        assert not fake.applied


async def test_tenant_and_ndr_isolation(engine):
    fake = FakeTms()
    async with dispatcher(engine, fake) as outbox:
        results = await asyncio.gather(
            *(
                outbox.submit(key, "A", ndr, "reattempt", BODY)
                for key, ndr in [(KEY, "N"), ("other", "N"), (KEY, "N2")]
            )
        )
        assert len({r.identity for r in results}) == 3
        assert fake.bookings == 3


@pytest.mark.parametrize(
    ("action", "body"),
    [
        (
            "address",
            {
                "line1": "House 1",
                "landmark": "Park",
                "pincode": "600001",
                "city": "Chennai",
            },
        ),
        ("payment-mode", {"mode": "prepaid"}),
        ("rto", {"reason": "Customer refused"}),
        ("opt-out", {}),
    ],
)
async def test_other_writes_lost_response(engine, action, body):
    fake = FakeTms("lost")
    async with dispatcher(engine, fake) as outbox:
        result = await outbox.submit(KEY, "A", "N", action, body)
        assert result.status == "confirmed"
        assert len(fake.applied) == 1 and len(fake.requests) == 2


async def test_application_lifespan_recovers_pending_operation(
    engine, postgres, monkeypatch
):
    from app.main import app
    from app.tms import client as module

    fake = FakeTms("stall")
    secret = Fernet.generate_key().decode()
    async with dispatcher(engine, fake, secret) as outbox:
        task = asyncio.create_task(outbox.submit(*ARGS, BODY))
        await asyncio.wait_for(fake.committed.wait(), 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert (await stored(engine)).status == "pending"
    monkeypatch.setenv("DATABASE_URL", postgres)
    monkeypatch.setenv("OUTBOX_KEY", secret)
    # Install the transport before entering the actual FastAPI startup path.
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake))
    monkeypatch.setattr(module.httpx, "AsyncClient", lambda: http)
    async with app.router.lifespan_context(app):
        async with asyncio.timeout(4):
            while (await stored(engine)).status != "confirmed":
                await asyncio.sleep(0.02)
    assert http.is_closed
    assert len(fake.requests) == 2 and fake.bookings == 1


async def test_wrong_encryption_key_never_dispatches(engine, caplog):
    fake = FakeTms()
    async with dispatcher(engine, fake) as outbox:
        assert (await outbox.submit(*ARGS, BODY, deadline=0)).status == "pending"
    async with dispatcher(engine, fake) as worker:
        await worker.drain()
    row = await stored(engine)
    assert row.status == "pending" and row.error == "DECRYPTION_FAILED"
    assert not fake.requests
    assert KEY not in caplog.text and BODY["note"] not in caplog.text


async def test_retry_after_persists_when_request_budget_expires(engine):
    fake = FakeTms(429)
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http:
        outbox = Outbox(engine, TmsClient(http), Fernet.generate_key().decode())
        result = await outbox.submit(*ARGS, BODY, deadline=0.25)
        assert result.status == "pending"
        row = await stored(engine)
        assert (row.due - row.created).total_seconds() >= 3
        assert row.error == "RATE_LIMIT"
        assert len(fake.requests) == 1
