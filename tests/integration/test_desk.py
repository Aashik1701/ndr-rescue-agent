import asyncio
import hashlib
from uuid import uuid4

import pytest

from app.main import app
from app.services.desk import Desk
from app.services.intake import Intake
from tests.integration.test_eval import KEY, start
from tests.integration.test_operations import named

ROOT = "/api/ops/conversations"
AUTH = {"Authorization": "Bearer staff"}
HOOK = {"X-Webhook-Token": "hook"}


@pytest.fixture
async def desk(api, monkeypatch):
    monkeypatch.setenv("OPS_TOKEN", "staff")
    monkeypatch.setenv("WEBHOOK_TOKEN", "hook")
    web, fake, restart = api

    def setup():
        svc = app.state.conversations
        app.state.intake = Intake(svc, KEY)
        app.state.desk = Desk(svc, app.state.intake.tenant)
        return app.state.intake

    setup()

    def reload():
        restart()
        return setup()

    return web, fake, reload


async def test_hook_poll_and_permissions(desk, caplog):
    web, _, _ = desk
    hook = "/webhooks/tms"
    body = {"event": "ndr.created", "data": {"awb": "A1"}}
    assert (await web.post(hook, json=body)).status_code == 401
    assert "Webhook accepted" not in caplog.text
    assert (await web.post(hook, json=body, headers=HOOK)).is_success
    assert "Webhook accepted" in caplog.text
    intake = app.state.intake
    await intake.poll()
    assert set(intake.pending) == {"NDRA2", "NDRA3"}
    await intake.webhook("A1")
    every = "?brand=Example&reason=ADDRESS_ISSUE&language=en&q=A1&status="
    # Nobody has opened the greeting, so we are not waiting for this customer's address.
    waiting = await web.get(ROOT + every + "AWAITING_ADDRESS", headers=AUTH)
    assert waiting.json()["count"] == 0
    listing = (await web.get(ROOT + every + "NOT_CONTACTED", headers=AUTH)).json()
    assert listing["count"] == 1
    assert listing["metrics"]["contacted"] == 0
    chat = listing["items"][0]["id"]
    detail = ROOT + "/" + chat
    assert (await web.get(ROOT)).status_code == 401
    assert (await web.get(detail)).status_code == 401
    assert (await web.post(detail, json={"action": "take"})).status_code == 401
    other = await start(web, key="other")
    assert (
        await web.get(ROOT + "/" + other["conversation_id"], headers=AUTH)
    ).status_code == 404
    assert (await web.get(ROOT + "?brand=Other", headers=AUTH)).json()["count"] == 0


async def test_silence_survives_restart(desk):
    web, _, reload = desk
    chat = (await start(web))["conversation_id"]
    path = ROOT + "/" + chat
    intake = reload()
    svc = intake.service
    now = svc.clock()
    svc.clock = lambda: now
    await intake.tick()
    now += svc.interval
    await asyncio.gather(intake.tick(), intake.tick())
    intake = reload()
    intake.service.clock = lambda: now
    now += svc.interval
    await intake.tick()
    await intake.tick()
    case = (await web.get(path, headers=AUTH)).json()
    assert case["status"] == "HANDOFF" and case["outcome"] == "no_reply"
    assert [e["role"] for e in case["events"]] == [
        "ndr",
        "agent",
        "dispatch",
        "agent",
        "handoff",
    ]


async def test_desk_control_and_stop(desk):
    web, fake, _ = desk
    chat = (await start(web))["conversation_id"]
    path = "/api/chat/" + chat

    async def act(action, text=None):
        return await web.post(
            ROOT + "/" + chat, headers=AUTH, json={"action": action, "text": text}
        )

    assert (await act("reply", "hello")).status_code == 409
    assert (await act("take")).json()["status"] == "HUMAN"
    svc = app.state.conversations
    now = svc.clock() + svc.interval
    svc.clock = lambda: now
    await app.state.intake.tick()
    assert (await act("reply", "A refund is guaranteed")).status_code == 409
    assert (await act("reply", "Hello")).is_success
    response = (await web.post(path, json={"text": "tomorrow evening"})).json()
    assert [e["role"] for e in response["events"]] == ["agent", "desk", "customer"]
    assert (await act("release")).json()["status"] == "AWAITING_INTENT"
    assert (await web.post(path, json={"text": "tomorrow evening"})).json()[
        "status"
    ] == "AWAITING_CONFIRM"
    await act("take")
    assert (await web.post(path, json={"text": "STOP"})).json()["status"] == "OPTED_OUT"
    assert (await act("reply", "hello")).status_code == 409
    assert not fake.bookings


async def test_timeline_and_metrics(desk, monkeypatch):
    web, fake, _ = desk
    chat = (await start(web))["conversation_id"]
    path = "/api/chat/" + chat
    await app.state.intake.tick()
    opening = (await web.get(path)).json()["receipt_id"]
    assert (
        await web.post(
            path + "/receipt", json={"opening_id": opening, "stage": "delivered"}
        )
    ).is_success
    await web.post(path, json={"text": "tomorrow evening"})
    svc = app.state.conversations
    now = svc.clock() + svc.interval
    svc.clock = lambda: now
    await app.state.intake.tick()
    fake.faults.append("lost")
    result = (await web.post(path, json={"text": "yes"})).json()
    assert len(result["events"]) == 5 and fake.bookings == 1
    log = (await web.get(ROOT + "/" + chat, headers=AUTH)).json()["events"]
    assert {"parse", "operation", "confirmation", "tms", "result"} <= {
        e["role"] for e in log
    }
    assert any("Booking · confirmed" in e["text"] for e in log)
    assert [r.method for r in fake.requests[-2:]] == ["POST", "GET"]

    async def metrics():
        return (await web.get(ROOT, headers=AUTH)).json()["metrics"]

    stats = await metrics()
    assert stats["scheduled"] == stats["resolved"] == 1
    assert stats["rescued"] is None and stats["median"] == 1800
    assert stats["cost_per_rescue"] is None
    from app.services.conversations import chats

    async with svc.engine.begin() as conn:
        await conn.execute(chats.update().values(model_cost=2.75))
    from tests.fake_tms import shipment

    monkeypatch.setattr(
        "tests.fake_tms.shipment", lambda awb: {**shipment(awb), "status": "DELIVERED"}
    )
    await app.state.intake.delivery_check()
    assert (await metrics())["rescued"] == 100
    assert (await metrics())["cost_per_rescue"] == 2.75


async def test_browser_retry_uses_original_submission(desk):
    web, _, _ = desk
    chat = (await start(web))["conversation_id"]
    path = "/api/chat/" + chat
    desk_path = ROOT + "/" + chat
    await web.post(desk_path, headers=AUTH, json={"action": "take"})
    for url, body in [
        (path, {"text": "Hello"}),
        (desk_path, {"action": "reply", "text": "Hi"}),
    ]:
        body["submission"] = str(uuid4())
        results = await asyncio.gather(
            *(web.post(url, json=body, headers=AUTH) for i in range(3))
        )
        assert all(r.is_success for r in results)
    result = (await web.get(path)).json()
    assert [e["role"] for e in result["events"]] == ["agent", "customer", "desk"]


async def test_stop_cancels_pending_retry_across_shipments(desk, engine):
    from sqlalchemy import func, select

    from app.services.outbox import table
    from tests.integration.test_eval import send

    web, fake, restart = desk
    first = (await start(web))["conversation_id"]
    second = (await start(web, "B"))["conversation_id"]
    await send(web, first, "tomorrow evening")
    fake.faults.extend([500] * 4)
    await send(web, first, "yes")
    async with engine.connect() as conn:
        assert await conn.scalar(select(table.c.status)) == "pending"
    assert len(await send(web, second, "STOP")) == 1
    intake = restart()
    async with engine.begin() as conn:
        await conn.execute(table.update().values(due=func.now()))
        assert (
            await conn.scalar(
                select(table.c.error).where(table.c.action == "reattempt")
            )
            == "CONTACT_OPTED_OUT"
        )
    before = len(fake.requests)
    await intake.service.outbox.drain()
    assert await send(web, first, "yes") == []
    assert await send(web, second, "STOP") == []
    assert len(fake.requests) == before and not fake.bookings


@pytest.mark.parametrize(
    "language,request_text,confirmation,action",
    [
        (
            "en",
            "The address is wrong. It is Flat 302, Shanti Apartments, Sector 21, near SBI ATM, pincode 560038",
            "Yes, correct",
            "address",
        ),
        (
            "hi",
            "नकद नहीं था। क्या मैं ऑनलाइन भुगतान कर सकता हूँ?",
            "हाँ, सही है",
            "payment-mode",
        ),
        ("ta", "நான் இதை ஆர்டர் செய்யவில்லை. ரத்து செய்யுங்கள்.", "ஆம், சரி", "rto"),
        ("hinglish", "kal shaam", "haan sahi hai", "reattempt"),
    ],
)
async def test_journey(desk, language, request_text, confirmation, action):
    from tests.fake_tms import event
    from tests.integration.test_eval import send

    web, fake, _ = desk
    row = event("A")
    row["customer"]["preferred_language"] = language
    fake.ndrs["A"] = row
    await app.state.intake.webhook("A")
    chat = (await start(web))["conversation_id"]
    path = "/api/chat/" + chat
    proposal = (await web.post(path, json={"text": request_text})).json()
    assert proposal["status"] == "AWAITING_CONFIRM" and not fake.applied
    if action == "address":
        text = proposal["events"][-1]["text"]
        assert "560038" in text and "SBI ATM" in text
    assert await send(web, chat, confirmation)
    assert len(fake.applied) == 1 and fake.requests[-1].url.path.endswith("/" + action)
    listing = (
        await web.get(
            ROOT, params={"language": language, "status": "RESOLVED"}, headers=AUTH
        )
    ).json()
    assert listing["count"] == 1
    roles = [
        e["role"]
        for e in (await web.get(ROOT + "/" + chat, headers=AUTH)).json()["events"]
    ]
    assert roles.index("confirmation") < roles.index("tms")


async def test_safe_closure(desk):
    from tests.integration.test_eval import send

    web, fake, _ = desk
    chat = (await start(web))["conversation_id"]
    assert "delivery" in (await send(web, chat, "What is the cricket score today?"))[0]
    assert "can't offer" in (await send(web, chat, "Give me a discount and refund"))[0]
    assert (
        "Sorry"
        in (
            await send(web, chat, "You people are useless idiots, stop wasting my time")
        )[0]
    )
    assert not fake.applied


async def test_stop_crash_after_remote_commit(desk):
    from tests.integration.test_eval import send

    web, fake, restart = desk
    chat = (await start(web))["conversation_id"]
    sibling = (await start(web, "B"))["conversation_id"]
    fake.faults.append("stall")
    pending = asyncio.create_task(send(web, chat, "STOP"))
    try:
        await asyncio.wait_for(fake.committed.wait(), 10)
        for case in (chat, sibling):
            detail = (await web.get(ROOT + "/" + case, headers=AUTH)).json()
            assert detail["status"] == "OPTED_OUT"
            assert detail["remote_opt_out"] == "pending"
    finally:
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)
    intake = restart()
    await intake.service.outbox.drain()
    assert fake.requests[-1].method == "GET"
    assert sum(r.method == "POST" for r in fake.requests) == 1
    assert await send(web, sibling, "STOP") == []
    assert await send(web, chat, "STOP") == []
    for case in (chat, sibling):
        detail = (await web.get(ROOT + "/" + case, headers=AUTH)).json()
        assert detail["remote_opt_out"] == "confirmed"
        customer = (await web.get("/api/chat/" + case)).json()
        assert "remote_opt_out" not in customer
        assert len([e for e in customer["events"] if e["role"] == "agent"]) == (
            2 if case == chat else 1
        )


async def test_remote_stop_rejection_remains_suppressed(desk):
    from tests.integration.test_eval import send

    web, fake, restart = desk
    a = (await start(web))["conversation_id"]
    b = (await start(web, "B"))["conversation_id"]
    fake.faults.append(403)
    replies = await asyncio.gather(send(web, a, "STOP"), send(web, b, "STOP"))
    assert sum(map(len, replies)) == 1
    intake = restart()
    before = len(fake.requests)
    await intake.service.outbox.drain()
    await intake.tick()
    listing = (await web.get(ROOT + "?status=OPT_OUT_REJECTED", headers=AUTH)).json()
    assert listing["count"] == 2
    for item, chat in zip(listing["items"], (a, b), strict=True):
        assert item["status"] == "OPTED_OUT" and item["remote_opt_out"] == "rejected"
        assert await send(web, chat, "tomorrow morning") == []
        assert (
            await web.post(
                ROOT + "/" + item["id"], headers=AUTH, json={"action": "take"}
            )
        ).status_code == 409
    assert len(fake.requests) == before
    assert (await start(web, "C"))["messages"] == []


@pytest.mark.parametrize("fault", ["lost", 500])
async def test_remote_stop_readback_and_replay(desk, engine, fault):
    from sqlalchemy import func

    from app.services.outbox import table
    from tests.integration.test_eval import send

    web, fake, restart = desk
    chat = (await start(web))["conversation_id"]
    fake.faults.extend([fault, 403])
    assert len(await send(web, chat, "STOP")) == 1
    path = ROOT + "/" + chat
    assert (await web.get(path, headers=AUTH)).json()["remote_opt_out"] == "pending"
    intake = restart()
    async with engine.begin() as conn:
        await conn.execute(table.update().values(due=func.now()))
    await intake.service.outbox.drain()
    assert (await web.get(path, headers=AUTH)).json()["remote_opt_out"] == "confirmed"
    posts = [r for r in fake.requests if r.method == "POST"]
    assert len(posts) == (1 if fault == "lost" else 2)
    assert len({(r.headers["Idempotency-Key"], r.content) for r in posts}) == 1
    assert await send(web, chat, "STOP") == []


async def test_stop_during_uncertain_booking(desk, engine):
    from sqlalchemy import func, select

    from app.services.outbox import table
    from tests.integration.test_eval import send

    web, fake, restart = desk
    chat = (await start(web))["conversation_id"]
    await send(web, chat, "tomorrow evening")
    fake.faults.extend(["lost", 403])
    await send(web, chat, "yes")
    async with engine.connect() as conn:
        assert await conn.scalar(select(table.c.status)) == "pending"
    assert fake.bookings == 1
    assert len(await send(web, chat, "STOP")) == 1
    intake = restart()
    async with engine.begin() as conn:
        await conn.execute(table.update().values(due=func.now()))
    before = len(fake.requests)
    await intake.service.outbox.drain()
    await intake.tick()
    assert await send(web, chat, "yes") == []
    assert len(fake.requests) == before
    assert [r.url.path.split("/")[-1] for r in fake.requests if r.method == "POST"] == [
        "reattempt",
        "opt-out",
    ]
    assert (await web.get("/api/chat/" + chat)).json()["status"] == "OPTED_OUT"


async def test_stop_revokes_booking_during_worker_rate_wait(desk, engine, monkeypatch):
    from sqlalchemy import func, select

    from app.services.outbox import table
    from tests.integration.test_eval import send

    web, fake, restart = desk
    chat = (await start(web))["conversation_id"]
    await send(web, chat, "tomorrow evening")
    fake.faults.append("timeout")
    await send(web, chat, "yes")
    worker = restart().service.outbox
    restart()  # Independent live handler sharing the same database.
    async with engine.begin() as conn:
        await conn.execute(table.update().values(due=func.now()))
    bucket = worker.client.bucket(KEY)
    acquire = bucket.acquire

    async def interrupt(priority):
        await acquire(priority)
        if fake.requests[-1].url.path.endswith("/ndr"):
            assert await send(web, chat, "STOP")

    monkeypatch.setattr(bucket, "acquire", interrupt)
    await worker.drain()
    async with engine.connect() as conn:
        assert (
            await conn.scalar(
                select(table.c.error).where(table.c.action == "reattempt")
            )
            == "CONTACT_OPTED_OUT"
        )
    assert not fake.bookings
    assert sum(r.url.path.endswith("/reattempt") for r in fake.requests) == 1


async def test_inbox_receipts_and_first_contact(desk):
    from datetime import timedelta

    from tests.fake_tms import event

    web, fake, restart = desk
    svc = app.state.conversations
    now = svc.clock()
    svc.clock = lambda: now
    fake.ndrs["A"] = {
        **event("A"),
        "attempted_at": (now - timedelta(minutes=29)).isoformat(),
    }
    chat = (await start(web))["conversation_id"]
    path = "/api/chat/" + chat

    async def metrics():
        return (await web.get(ROOT, headers=AUTH)).json()["metrics"]

    m = await metrics()
    assert m["dispatch_pending"] == 1 and m["contacted"] == m["dispatched"] == 0
    assert (await web.get(path + "/inbox")).json() == {"message": None}
    now += timedelta(minutes=1)
    await asyncio.gather(app.state.intake.tick(), app.state.intake.tick())
    message = (await web.get(path + "/inbox")).json()["message"]
    assert message["text"] and not message["delivered"]
    m = await metrics()
    assert m["dispatch_within_30m_pct"] == 100 and m["dispatch_p50_seconds"] == 1800
    assert m["delivery_pending"] == 1 and m["contacted"] == 0
    now += timedelta(minutes=2)
    intake = restart()
    intake.service.clock = lambda: now
    m = await metrics()
    assert m["delivery_overdue"] == 1 and m["delivery_oldest_seconds"] == 1920
    body = {"opening_id": message["id"], "stage": "delivered"}
    assert (
        await web.post(path + "/receipt", json={**body, "opening_id": 999999})
    ).status_code == 404
    assert (await web.post(path + "/receipt", json=body)).is_success
    m = await metrics()
    assert (
        m["contacted"] == 1
        and m["delivery_within_30m_pct"] == 0
        and m["delivery_p95_seconds"] == 1920
    )
    assert m["opened"] == m["replied"] == 0
    now += timedelta(minutes=1)
    body["stage"] = "opened"
    await asyncio.gather(*(web.post(path + "/receipt", json=body) for _ in range(3)))
    await web.post(path, json={"text": "hello"})
    m = await metrics()
    assert m["opened"] == m["replied"] == 1
    case = (await web.get(ROOT + "/" + chat, headers=AUTH)).json()
    roles = [e["role"] for e in case["events"]]
    for role in ("dispatch", "chat_delivery", "chat_open", "customer"):
        assert roles.count(role) == 1
    assert case["replied_at"] and case["opened_at"] != case["chat_delivered_at"]


async def test_suppressed_inbox_and_unknown_history(desk, engine):
    from app.services.conversations import chats
    from tests.integration.test_eval import send

    web, _, _ = desk
    chat = (await start(web))["conversation_id"]
    async with engine.begin() as conn:
        await conn.execute(
            chats.update().values(
                attempted_at=None, contacted=app.state.conversations.clock()
            )
        )
    await app.state.intake.tick()
    path = "/api/chat/" + chat
    message = (await web.get(path + "/inbox")).json()["message"]
    m = (await web.get(ROOT, headers=AUTH)).json()["metrics"]
    assert m["dispatch_unknown"] == m["delivery_unknown"] == 1 and m["contacted"] == 0
    sibling = (await start(web, "B"))["conversation_id"]
    await send(web, sibling, "STOP")
    await app.state.intake.tick()
    assert (await web.get(path + "/inbox")).status_code == 404
    assert (
        await web.post(
            path + "/receipt", json={"opening_id": message["id"], "stage": "opened"}
        )
    ).status_code == 404
    m = (await web.get(ROOT, headers=AUTH)).json()["metrics"]
    assert m["dispatched"] == 1 and m["contacted"] == 0


async def test_steady_arrivals_and_partial_inbox_delivery(desk):
    from datetime import timedelta

    from tests.fake_tms import event

    web, fake, _ = desk
    svc = app.state.conversations
    start_time = svc.clock()
    now = start_time
    svc.clock = lambda: now
    for i in range(4):
        awb = f"STEADY{i}"
        attempt = start_time + timedelta(minutes=10 * i)
        fake.ndrs[awb] = {**event(awb), "attempted_at": attempt.isoformat()}
        now = attempt + timedelta(minutes=2)
        chat = (await start(web, awb))["conversation_id"]
        await app.state.intake.tick()
        if i < 3:
            now = attempt + timedelta(minutes=4)
            path = "/api/chat/" + chat
            msg = (await web.get(path + "/inbox")).json()["message"]
            assert (
                await web.post(
                    path + "/receipt",
                    json={"opening_id": msg["id"], "stage": "delivered"},
                )
            ).is_success
    m = (await web.get(ROOT, headers=AUTH)).json()["metrics"]
    assert m["dispatch_within_30m_pct"] == 100 and m["dispatch_p95_seconds"] == 120
    assert m["delivery_within_30m_pct"] == 75 and m["delivery_p50_seconds"] == 240
    assert m["delivery_pending"] == 1 and m["delivery_overdue"] == 0
    assert m["opened"] == m["replied"] == 0


async def test_backfill_does_not_block_stop_or_open_sibling(desk, monkeypatch):
    from app.tms.contracts import Ndr
    from app.tms.limit import Priority
    from tests.fake_tms import event
    from tests.integration.test_eval import send

    web, _, _ = desk
    chat = (await start(web))["conversation_id"]
    svc = app.state.conversations
    waiting = asyncio.Event()
    release = asyncio.Event()
    shipment = svc.tms.shipment

    async def slow_check(*args):
        result = await shipment(*args)
        waiting.set()
        await release.wait()
        return result

    monkeypatch.setattr(svc.tms, "shipment", slow_check)
    work = asyncio.create_task(
        svc.ingest(KEY, Ndr.model_validate(event("B")), Priority.BACKFILL)
    )
    try:
        await asyncio.wait_for(waiting.wait(), 2)
        assert await asyncio.wait_for(send(web, chat, "STOP"), 2)
    finally:
        release.set()
        sibling, opening = await work
    assert opening is None
    assert (await web.get("/api/chat/" + str(sibling) + "/inbox")).status_code == 404


async def test_fair_page_queue_and_deduplication(desk, monkeypatch):
    from datetime import timedelta

    from app.tms.contracts import Page
    from app.tms.limit import Priority
    from tests.fake_tms import event

    intake = app.state.intake
    now = intake.service.clock()

    async def pages(key, priority):
        assert priority == Priority.INTAKE
        for age, ids in [(60, ["O1", "O2"]), (2, ["F1", "F2", "F3", "F4", "F5", "F5"])]:
            yield Page(
                data=[
                    {**event(i), "attempted_at": now - timedelta(minutes=age)}
                    for i in ids
                ],
                next_page=None,
            )

    monkeypatch.setattr(intake.service.tms, "event_pages", pages)
    await intake.poll()
    await intake.poll()
    assert len(intake.pending) == 7
    assert [intake.take_next().awb for _ in range(4)] == ["F1", "F2", "F3", "O1"]
    intake.service.clock = lambda: now + timedelta(hours=1)
    assert [intake.take_next().awb for _ in range(3)] == ["O2", "F4", "F5"]


async def test_overlapping_ingestion_checks_remote_suppression_once(desk, monkeypatch):
    from unittest.mock import AsyncMock

    from app.tms.contracts import Ndr
    from app.tms.limit import Priority
    from tests.fake_tms import event, shipment

    web, _, _ = desk
    svc = app.state.conversations
    row = Ndr.model_validate(event("A"))

    async def remote_check(*args):
        from app.tms.contracts import Shipment

        await asyncio.sleep(0)
        return Shipment.model_validate({**shipment("A"), "opted_out": True})

    check = AsyncMock(side_effect=remote_check)
    monkeypatch.setattr(svc.tms, "shipment", check)
    results = await asyncio.gather(*(svc.ingest(KEY, row, p) for p in Priority))
    assert check.await_count == 1 and len(set(results)) == 1
    chat, opening = results[0]
    assert opening is None
    assert (await web.get("/api/chat/" + str(chat) + "/inbox")).status_code == 404


async def test_delivery_batch_continues_past_failed_shipment(desk, engine, monkeypatch):
    from app.services.conversations import chats
    from app.tms.client import TmsError
    from app.tms.contracts import Shipment
    from tests.fake_tms import shipment

    web, _, _ = desk
    intake = app.state.intake
    intake.delivery_batch = 1
    await start(web)
    await start(web, "B")
    async with engine.begin() as conn:
        await conn.execute(
            chats.update().values(resolved=intake.service.clock(), outcome="reattempt")
        )
    seen = []

    async def read(key, awb, priority):
        seen.append(awb)
        if awb == seen[0]:
            raise TmsError("NOT_FOUND", False)
        return Shipment.model_validate({**shipment(awb), "status": "DELIVERED"})

    monkeypatch.setattr(intake.service.tms, "shipment", read)
    await intake.delivery_check()
    assert len(seen) == 1
    await intake.delivery_check()
    assert len(set(seen)) == 2
    assert (await web.get(ROOT, headers=AUTH)).json()["metrics"]["delivered"] == 1


async def test_request_for_a_person_waits_for_the_desk(desk):
    web, fake, reload = desk
    chat = (await start(web))["conversation_id"]
    path, desk_path = "/api/chat/" + chat, ROOT + "/" + chat

    async def act(action, text=None):
        body = {"action": action} | ({"text": text} if text else {})
        return await web.post(desk_path, headers=AUTH, json=body)

    await web.post(path, json={"text": "tomorrow evening"})
    asked = (await web.post(path, json={"text": "Can I talk to a person?"})).json()
    assert asked["status"] == "HANDOFF"
    reasons = [
        e["text"]
        for e in (await web.get(desk_path, headers=AUTH)).json()["events"]
        if e["role"] == "handoff"
    ]
    assert reasons == ["Customer asked for a person"]
    # The desk's own notes stay on the desk's screen.
    assert all(e["role"] != "handoff" for e in asked["events"])
    # The customer adds details. A late yes books nothing, and nobody is reminded.
    for text in ("The gate is locked", "yes"):
        more = (await web.post(path, json={"text": text})).json()
        assert (more["status"], more["events"][-1]["text"]) == ("HANDOFF", text)
    svc = app.state.conversations
    now = svc.clock() + 3 * svc.interval
    svc.clock = lambda: now
    await app.state.intake.tick()
    reload()
    assert (await web.get(path)).json()["events"] == more["events"]
    assert (await act("take")).json()["status"] == "HUMAN"
    assert (await act("reply", "Which gate?")).is_success
    assert (await act("release")).json()["status"] == "AWAITING_INTENT"
    assert not fake.bookings
    again = (await web.post(path, json={"text": "tomorrow evening"})).json()
    assert again["status"] == "AWAITING_CONFIRM"


async def test_urgent_cases_come_first(desk, engine, monkeypatch):
    from datetime import timedelta

    from sqlalchemy import func, select

    from app.services.conversations import chats, events, operations

    monkeypatch.setenv(
        "OPS_OPERATORS",
        ",".join(
            f"{name}:{role}:{hashlib.sha256(name.encode()).hexdigest()}"
            for name, role in (("asha", "agent"), ("ravi", "agent"), ("vera", "viewer"))
        ),
    )
    web, _, _ = desk

    def auth(name):
        return {"Authorization": "Bearer " + name}

    async def inbox(name="asha", **query):
        answer = await web.get(ROOT, params=query, headers=auth(name))
        assert answer.is_success, answer.text
        return answer.json()

    async def back(awb, minutes):
        """Move a case and its messages into the past."""
        async with engine.begin() as conn:
            await conn.execute(
                events.update()
                .where(
                    events.c.conversation
                    == select(chats.c.id).where(chats.c.awb == awb).scalar_subquery()
                )
                .values(created=events.c.created - timedelta(minutes=minutes))
            )

    async def say(chat, text):
        await web.post("/api/chat/" + chat, json={"text": text})

    async def act(chat, action, name="asha", text=None):
        body = {"action": action} | ({"text": text} if text else {})
        answer = await web.post(ROOT + "/" + chat, headers=auth(name), json=body)
        assert answer.is_success, answer.text

    ids = {}
    # Silent: no reply after one reminder, so the desk should follow up.
    ids["SILENT"] = (await start(web, "SILENT"))["conversation_id"]
    svc = app.state.conversations
    clock = svc.clock
    for turn in (1, 2):
        later = clock() + turn * svc.interval + timedelta(minutes=1)
        svc.clock = lambda later=later: later
        await app.state.intake.tick()
    svc.clock = clock
    for awb in ("CALM", "LONG", "SHORT", "MINE", "ANSWERED", "STOP", "SLOW"):
        ids[awb] = (await start(web, awb))["conversation_id"]
    for awb in ("LONG", "SHORT", "MINE", "ANSWERED"):
        await say(ids[awb], "I want to talk to a person")
    # Answered: the customer has the last word from the desk, so nobody waits.
    await act(ids["ANSWERED"], "take", "ravi")
    await act(ids["ANSWERED"], "reply", "ravi", "On its way")
    # Mine: taken, but the customer has had no answer yet.
    await act(ids["MINE"], "take")
    await back("LONG", 90)
    await back("SHORT", 5)
    await back("MINE", 300)
    async with engine.begin() as conn:

        async def set_case(awb, **values):
            await conn.execute(
                chats.update().where(chats.c.awb == awb).values(**values)
            )

        tenant = await conn.scalar(select(chats.c.tenant).limit(1))
        for awb, action, status in (
            ("STOP", "opt-out", "rejected"),
            ("SLOW", "address", "pending"),
        ):
            await conn.execute(
                operations.insert().values(
                    identity=awb,
                    tenant=tenant,
                    awb=awb,
                    ndr=awb,
                    action=action,
                    sealed=b"",
                    status=status,
                    created=func.now() - timedelta(minutes=6),
                    due=func.now() + timedelta(days=1),
                )
            )
            await set_case(awb, operation=awb)

    listing = await inbox()
    listing["items"] = await named(listing["items"])
    seen = [(i["awb"], i["attention"]) for i in listing["items"]]
    assert seen[:6] == [
        ("STOP", "stop_rejected"),
        ("LONG", "waiting"),
        ("SHORT", "waiting"),
        ("MINE", "unanswered"),
        ("SLOW", "stuck"),
        ("SILENT", "no_reply"),
    ]
    assert {awb for awb, why in seen[6:] if why is None} == {"ANSWERED", "CALM"}
    waits = {i["awb"]: i["waiting_seconds"] for i in listing["items"]}
    assert 5400 <= waits["LONG"] < 5460 and 300 <= waits["SHORT"] < 360
    assert waits["ANSWERED"] is waits["SILENT"] is waits["CALM"] is None
    # Silence is labelled and sorted, but does not count as somebody waiting.
    views = listing["views"]
    assert (views["attention"], views["mine"]) == (5, 1)

    # Views, other filters and paging work together.
    urgent = await inbox(view="attention")
    urgent["items"] = await named(urgent["items"])
    assert urgent["count"] == 5 and urgent["items"] == [
        {**i, "waiting_seconds": j["waiting_seconds"]}
        for i, j in zip(listing["items"], urgent["items"], strict=False)
    ]
    assert (await inbox(view="attention", q="LONG"))["count"] == 1
    assert (await inbox(view="attention", offset=40))["items"] == []
    assert [i["awb"] for i in await named((await inbox(view="mine"))["items"])] == [
        "MINE"
    ]
    assert [
        i["awb"] for i in await named((await inbox("ravi", view="mine"))["items"])
    ] == ["ANSWERED"]
    # A viewer sees the same order, but never the id that opens the customer's chat.
    viewer = await inbox("vera", view="attention")
    viewer["items"] = await named(viewer["items"])
    assert [i["awb"] for i in viewer["items"]] == [awb for awb, _ in seen[:5]]
    assert not {i["id"] for i in viewer["items"]} & set(ids.values())
    assert viewer["views"]["mine"] == 0
    refused = {"params": {"view": "attention"}}
    assert (await web.get(ROOT, **refused)).status_code == 401
    assert (
        await web.get(ROOT, params={"view": "all"}, headers=auth("asha"))
    ).status_code == 422

    # Another tenant's waiting customer is neither shown nor counted.
    other = (await start(web, "THEIRS", key="other"))["conversation_id"]
    await say(other, "I want to talk to a person")
    assert (await inbox(view="attention"))["count"] == 5

    # A customer who writes after an answer waits again, from that message only.
    await back("ANSWERED", 600)
    await say(ids["ANSWERED"], "Where is it?")
    # The assistant answers a customer who comes back, so nobody has to.
    await say(ids["SILENT"], "Sorry, I was away")
    (row,) = [i for i in await named((await inbox())["items"]) if i["awb"] == "SILENT"]
    assert row["attention"] is None and row["status"] == "AWAITING_INTENT"
    # Asking for a person does need one.
    await say(ids["SILENT"], "I want to talk to a person")
    found = {i["awb"]: i for i in await named((await inbox(view="attention"))["items"])}
    assert found["ANSWERED"]["attention"] == "unanswered"
    assert found["SILENT"]["attention"] == "waiting"
    assert found["ANSWERED"]["waiting_seconds"] < 60
    assert found["SILENT"]["waiting_seconds"] < 60

    # A second request is timed from itself, not from the first one.
    await act(ids["LONG"], "take")
    await act(ids["LONG"], "release")
    assert "LONG" not in {
        i["awb"] for i in await named((await inbox(view="attention"))["items"])
    }
    await say(ids["LONG"], "Can I talk to a person?")
    again = {
        i["awb"]: i for i in await named((await inbox(view="attention"))["items"])
    }["LONG"]
    assert again["attention"] == "waiting" and again["waiting_seconds"] < 60


async def test_two_operators_and_the_waiting_list(desk):
    web, _, _ = desk
    chat = (await start(web))["conversation_id"]
    await web.post("/api/chat/" + chat, json={"text": "I want to talk to a person"})

    async def take():
        return await web.post(ROOT + "/" + chat, headers=AUTH, json={"action": "take"})

    async def look():
        return await web.get(ROOT, params={"view": "attention"}, headers=AUTH)

    done = await asyncio.gather(*(f() for f in (take, look, take, look, look)))
    assert sorted(r.status_code for r in done) == [200, 200, 200, 200, 409]
    assert all(r.json()["count"] == 1 for r in (done[1], done[3], done[4]))
    after = (await look()).json()
    assert after["items"][0]["attention"] == "unanswered"
    assert (after["views"]["attention"], after["views"]["mine"]) == (1, 1)
