import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import create_async_engine

from app.agent.slots import IST
from app.services.outbox import Outbox, table
from app.tms.client import TmsClient
from app.tms.identity import operation_id, tenant_hash
from tests.clock import Clock
from tests.fake_tms import FakeTms

KEY = "private-tenant"
ARGS = KEY, "AWB1", "NDRAWB1", "reattempt"
BODY = {"slot": "morning", "date": "2026-12-24", "note": "private-note"}


@asynccontextmanager
async def dispatcher(engine, fake, secret=None, attempts=4):
    clock = Clock()
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http:
        client = TmsClient(http, attempts=attempts, sleep=clock.sleep, clock=clock)
        outbox = Outbox(engine, client, secret or Fernet.generate_key().decode())
        outbox.clock = lambda: datetime(2026, 12, 24, 11, 59, tzinfo=IST)
        yield outbox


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
        committed = fault in {"lost", "malformed", "wrong"}
        if not committed:
            assert result.status == "pending"
            await make_due(engine)
            outbox.client.clock.now += 60
            await asyncio.gather(outbox.drain(), outbox.drain())
        assert (await stored(engine)).status == "confirmed"
    posts = [r for r in fake.requests if r.method == "POST"]
    assert len(posts) == (1 if committed else 2)
    assert fake.requests[1].method == "GET"
    assert fake.bookings == 1
    for request in posts:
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
    assert first.headers["Idempotency-Key"] == operation_id(*ARGS, BODY)
    assert second.method == "GET" and second.url.path == "/v1/shipments/AWB1"


async def test_exhausted_retry_budget_backoff_then_worker(engine):
    fake = FakeTms(500, 500, 500)
    async with dispatcher(engine, fake, attempts=2) as outbox:
        result = await outbox.submit(*ARGS, BODY)
        assert result.status == "pending"
        await outbox.drain()
        assert len(fake.requests) == 3
        outbox.client.clock.now += 60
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


WRITES = [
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
]


class VisibleTms(FakeTms):
    """Like the sandbox, a read shows address, payment and return changes."""

    async def __call__(self, request):
        response = await super().__call__(request)
        awb = request.url.path.split("/")[-1]
        if request.method == "GET" and response.is_success and awb == "A":
            state = response.json()
            for saved in self.applied.values():
                if saved["awb"] == awb:
                    state |= {
                        k: saved[k] for k in ("address", "payment_mode", "status")
                    }
            return httpx.Response(200, json=state)
        return response


async def due_now(engine, outbox):
    """Make pending rows due and let the quota refill on the test clock."""
    outbox.client.clock.now += 60
    async with engine.begin() as conn:
        await conn.execute(update(table).values(due=func.now()))


@pytest.mark.parametrize(("action", "body"), WRITES)
async def test_landed_write_is_not_resent_after_the_tms_forgets_its_key(
    engine, action, body
):
    fake = VisibleTms("lost", "lost", "lost", "lost")
    async with dispatcher(engine, fake) as outbox:
        result = await outbox.submit(KEY, "A", "N", action, body)
        assert result.status == "pending"
        # The change stays on the shipment. Only the remembered key is gone.
        fake.applied = {
            (auth, "forgotten"): saved for (auth, _), saved in fake.applied.items()
        }
        sent = len(fake.requests)
        fake.faults.append(500)
        await due_now(engine, outbox)
        await outbox.drain()
        await due_now(engine, outbox)
        await outbox.drain()
    assert (await stored(engine)).status == "confirmed"
    later = [r.method for r in fake.requests[sent:]]
    assert set(later) == {"GET"} and len(fake.applied) == 1


@pytest.mark.parametrize(("action", "body"), WRITES)
async def test_write_that_never_landed_is_sent_after_the_read(engine, action, body):
    fake = VisibleTms(*["connection"] * 4)
    async with dispatcher(engine, fake) as outbox:
        assert (
            await outbox.submit(KEY, "A", "N", action, body)
        ).status == "pending" and not fake.applied
        sent = len(fake.requests)
        await due_now(engine, outbox)
        await outbox.drain()
    assert (await stored(engine)).status == "confirmed"
    assert [r.method for r in fake.requests[sent:]] == ["GET", "POST"]
    keys = {r.headers["Idempotency-Key"] for r in fake.requests if r.method == "POST"}
    assert len(keys) == 1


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
        outbox.clock = lambda: datetime(2026, 12, 24, 11, tzinfo=IST)
        result = await outbox.submit(*ARGS, BODY, deadline=0.25)
        assert result.status == "pending"
        row = await stored(engine)
        assert (row.due - row.created).total_seconds() >= 3
        assert row.error == "RATE_LIMIT"
        assert len(fake.requests) == 1


async def make_due(engine):
    async with engine.begin() as conn:
        await conn.execute(update(table).values(due=func.now()))


@pytest.mark.parametrize("committed", [False, True])
async def test_expired_booking_after_outage(engine, committed):
    fake = FakeTms("lost" if committed else "timeout", 403)
    secret = Fernet.generate_key().decode()
    async with dispatcher(engine, fake, secret) as original:
        result = await original.submit(*ARGS, BODY)
        assert result.status == "pending" and result.error == "BOOKING_UNVERIFIED"
    before = await stored(engine)
    await make_due(engine)
    async with dispatcher(engine, fake, secret) as worker:
        worker.clock = lambda: datetime(2026, 12, 24, 12, tzinfo=IST)
        await asyncio.gather(worker.drain(), worker.drain())
        await worker.drain()
    row = await stored(engine)
    assert row.identity == before.identity and row.sealed == before.sealed
    assert row.status == ("confirmed" if committed else "rejected")
    assert row.error == (None if committed else "SLOT_EXPIRED")
    assert [r.method for r in fake.requests] == ["POST", "GET", "GET"]
    assert fake.bookings == int(committed)


async def test_expiry_during_limiter_wait(engine, monkeypatch):
    fake = FakeTms()
    async with dispatcher(engine, fake) as outbox:
        bucket = outbox.client.bucket(KEY)
        acquire = bucket.acquire

        async def delayed(priority):
            await acquire(priority)
            outbox.clock = lambda: datetime(2026, 12, 24, 12, tzinfo=IST)

        monkeypatch.setattr(bucket, "acquire", delayed)
        result = await outbox.submit(*ARGS, BODY)
        assert result.error == "SLOT_EXPIRED" and not fake.requests


@pytest.mark.parametrize("changed", ["ndr", "booking"])
async def test_conflict_during_recovery(engine, changed):
    fake = FakeTms("timeout")
    async with dispatcher(engine, fake) as outbox:
        assert (await outbox.submit(*ARGS, BODY)).status == "pending"
        if changed == "ndr":
            from tests.fake_tms import event

            fake.ndrs["AWB1"] = {**event("AWB1"), "ndr_id": "NEW"}
        else:
            fake.applied[("Bearer " + KEY, "external")] = {
                "awb": "AWB1",
                "status": "REATTEMPT_SCHEDULED",
                "next_attempt": {"date": BODY["date"], "slot": "evening"},
                "opted_out": False,
            }
        outbox.client.clock.now += 60
        await make_due(engine)
        await outbox.drain()
        assert (await stored(engine)).error == (
            "NDR_CHANGED" if changed == "ndr" else "BOOKING_CONFLICT"
        )
        assert sum(r.method == "POST" for r in fake.requests) == 1


async def test_distinct_workers_claim_one_replay(engine):
    secret = Fernet.generate_key().decode()
    fake = FakeTms()
    async with (
        dispatcher(engine, fake, secret) as first,
        dispatcher(engine, fake, secret) as second,
    ):
        assert (await first.submit(*ARGS, BODY, deadline=0)).status == "pending"
        await asyncio.gather(first.drain(), second.drain())
        assert (await stored(engine)).status == "confirmed"
    assert [r.method for r in fake.requests] == ["GET", "GET", "POST"]
    assert fake.bookings == 1


async def test_recovery_after_an_outage_runs_in_turn_and_sends_stop_first(engine):
    fake = FakeTms(*["connection"] * 6)
    active = most = 0
    async with dispatcher(engine, fake, attempts=1) as outbox:
        for i in range(6):
            action, body = (
                ("opt-out", {}) if i == 5 else ("payment-mode", {"mode": "prepaid"})
            )
            result = await outbox.submit(KEY, f"A{i}", f"N{i}", action, body)
            assert result.status == "pending"
            outbox.client.clock.now += 60
        fake.faults.clear()
        sent = len(fake.requests)
        resume = outbox._resume

        async def counted(row):
            nonlocal active, most
            active += 1
            most = max(most, active)
            await asyncio.sleep(0)
            outbox.client.clock.now += 60
            await resume(row)
            active -= 1

        outbox._resume = counted
        await due_now(engine, outbox)
        await outbox.drain()
    async with engine.connect() as conn:
        assert set(await conn.scalars(select(table.c.status))) == {"confirmed"}
    assert most == 1
    first = next(r for r in fake.requests[sent:] if r.method == "POST")
    assert first.url.path.endswith("/opt-out")
