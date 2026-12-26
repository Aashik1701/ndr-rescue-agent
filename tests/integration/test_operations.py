"""Operator access, takeover ownership, recovery, retention and pilot measures."""

import asyncio
import hashlib
import logging
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import create_async_engine

from app.db import roles
from app.main import app, supervise
from app.nlu.privacy import private_logs
from app.services import startup
from app.services.conversations import chats, events, stops
from app.services.desk import Desk
from app.services.intake import Intake
from app.services.outbox import table
from app.services.recovery import Recovery
from app.services.retention import purge
from tests.fake_tms import event, shipment
from tests.integration.test_eval import KEY, send, start

ROOT = "/api/ops/conversations"
QUEUE = "/api/ops/queue"


def auth(name):
    return {"Authorization": f"Bearer {name}-token"}


def entry(name, role):
    return f"{name}:{role}:{hashlib.sha256((name + '-token').encode()).hexdigest()}"


STAFF = ",".join(
    [
        entry("vik", "viewer"),
        entry("asha", "agent"),
        entry("ben", "agent"),
        entry("lee", "lead"),
    ]
)


@pytest.fixture
async def ops(api, monkeypatch):
    monkeypatch.setenv("OPS_OPERATORS", STAFF)
    monkeypatch.setenv("OPS_TOKEN", "shared-token")
    web, fake, restart = api

    def setup():
        svc = app.state.conversations
        app.state.intake = Intake(svc, KEY)
        app.state.desk = Desk(svc, app.state.intake.tenant)
        app.state.recovery = Recovery(svc, app.state.intake.tenant)
        return app.state.intake

    setup()

    def reload():
        restart()
        return setup()

    return web, fake, reload


async def act(web, who, chat, action, text=None):
    return await web.post(
        f"{ROOT}/{chat}", headers=auth(who), json={"action": action, "text": text}
    )


async def recover(web, identity, action, note=None, who="lee"):
    return await web.post(
        f"{QUEUE}/{identity}", headers=auth(who), json={"action": action, "note": note}
    )


async def queue(web, who="vik"):
    res = await web.get(QUEUE, headers=auth(who))
    assert res.is_success
    return res.json()


async def make_due(engine):
    async with engine.begin() as conn:
        await conn.execute(update(table).values(due=func.now()))


async def named(rows):
    """The desk hides order numbers. Put them back to say which case is which."""
    async with app.state.conversations.engine.connect() as conn:
        awbs = dict((await conn.execute(select(chats.c.ref, chats.c.awb))).all())
    return [
        {**row, "awb": awbs[UUID(row.get("ref") or row["conversation"])]}
        for row in rows
    ]


def posts(fake):
    return [r for r in fake.requests if r.method == "POST"]


async def test_every_ops_route_rejects_strangers_and_low_roles(ops):
    web, fake, _ = ops
    chat = (await start(web))["conversation_id"]
    before = len(fake.requests)
    # Read from the app itself so a new route cannot be missed.
    routes = {p: v for p, v in app.openapi()["paths"].items() if "/api/ops" in p}
    assert sum(map(len, routes.values())) == 7
    for template, methods in routes.items():
        path = template.replace("{chat}", chat).replace("{identity}", "0" * 64)
        for method in map(str.upper, methods):
            body = {"action": "take"} if "chat" in template else {"action": "retry"}
            call = {"json": body} if method == "POST" else {}
            for header in (
                {},
                {"Authorization": "Bearer "},
                {"Authorization": "Bearer wrong"},
                {"Authorization": "asha-token"},
                # The shared token ends once people have their own.
                {"Authorization": "Bearer shared-token"},
                # A digest from the configuration is not a token.
                {"Authorization": "Bearer " + STAFF.split(":")[-1]},
                {"Cookie": "ops=asha-token"},
            ):
                res = await web.request(method, path, headers=header, **call)
                assert res.status_code == 401, (path, header)
            if method == "POST":
                res = await web.post(path, headers=auth("vik"), json=body)
                assert res.status_code == 403
    assert (await recover(web, "0" * 64, "retry", who="asha")).status_code == 403
    assert len(fake.requests) == before
    async with app.state.conversations.engine.connect() as conn:
        assert await conn.scalar(select(chats.c.owner)) is None


async def test_the_desk_never_receives_the_customer_link_unasked(ops):
    web, _, _ = ops
    chat = (await start(web))["conversation_id"]
    page = await web.get(ROOT, headers=auth("vik"))
    assert chat not in page.text
    ref = page.json()["items"][0]["id"]
    detail = await web.get(f"{ROOT}/{ref}", headers=auth("vik"))
    assert detail.is_success and chat not in detail.text
    assert (await web.get("/api/chat/" + ref)).status_code == 404
    assert (await web.post("/api/chat/" + ref, json={"text": "yes"})).status_code == 404
    # Nor does anybody else, until a lead asks for it and the case records that.
    for who in ("asha", "lee"):
        page = await web.get(ROOT, headers=auth(who))
        detail = await web.get(f"{ROOT}/{ref}", headers=auth(who))
        assert chat not in page.text + detail.text
    shown = await web.post(f"{ROOT}/{ref}/reveal", headers=auth("lee"))
    assert (shown.json()["id"], shown.json()["ref"]) == (chat, ref)
    # The customer's own page never learns the reference.
    assert ref not in (await web.get("/api/chat/" + chat)).text


async def test_a_shared_link_opens_only_on_its_own_desk(ops):
    web, fake, _ = ops
    chat = (await start(web))["conversation_id"]
    other = (await start(web, key="other"))["conversation_id"]
    async with app.state.conversations.engine.connect() as conn:
        refs = dict((await conn.execute(select(chats.c.id, chats.c.ref))).all())
    refs = {str(k): str(v) for k, v in refs.items()}
    for who in ("vik", "asha", "lee"):
        found = await web.get(f"{ROOT}/{refs[chat]}", headers=auth(who))
        assert found.is_success
        hidden = await web.get(f"{ROOT}/{refs[other]}", headers=auth(who))
        missing = await web.get(f"{ROOT}/{uuid4()}", headers=auth(who))
        assert hidden.status_code == missing.status_code == 404
        assert hidden.json() == missing.json()
    assert (await web.get(f"{ROOT}/{refs[chat]}")).status_code == 401
    # The TMS queue points to cases the same way.
    fake.faults.extend([500] * 2)
    await send(web, chat, "STOP")
    for who in ("vik", "asha", "lee"):
        page = await web.get("/api/ops/queue", headers=auth(who))
        assert page.json()["items"][0]["conversation"] == refs[chat]
        assert chat not in page.text


async def test_other_tenants_stay_invisible(ops):
    web, fake, _ = ops
    other = (await start(web, key="other"))["conversation_id"]
    fake.faults.extend([500] * 2)
    await send(web, other, "STOP")
    async with app.state.conversations.engine.connect() as conn:
        identity = await conn.scalar(select(table.c.identity))
    report = await queue(web)
    assert report["items"] == [] and report["total"] == 0
    assert report["other_tenants_pending"] == 1
    before = len(fake.requests)
    for action in ("retry", "check", "resolve"):
        assert (await recover(web, identity, action, "x")).status_code == 404
    assert (await act(web, "lee", other, "take")).status_code == 404
    assert (await web.get(f"{ROOT}/{other}", headers=auth("lee"))).status_code == 404
    pilot = (await web.get("/api/ops/pilot", headers=auth("vik"))).json()
    assert pilot["shipments"] == 0 and len(fake.requests) == before


async def test_concurrent_takeover_has_one_owner(ops):
    web, fake, reload = ops
    chat = (await start(web))["conversation_id"]
    results = await asyncio.gather(
        *(act(web, who, chat, "take") for who in ("asha", "ben", "asha", "ben"))
    )
    assert sorted(r.status_code for r in results) == [200, 409, 409, 409]
    winner = next(r for r in results if r.is_success).json()["owner"]
    loser = "ben" if winner == "asha" else "asha"
    reload()
    for action, text in (("take", None), ("reply", "Hello"), ("release", None)):
        res = await act(web, loser, chat, action, text)
        assert res.status_code == 409 and winner in res.json()["detail"]
    assert (await act(web, winner, chat, "reply", "Hello")).is_success
    # A lead can move the case, after which the first owner loses control.
    assert (await act(web, "lee", chat, "reply", "Hi")).status_code == 409
    assert (await act(web, "lee", chat, "take")).json()["owner"] == "lee"
    assert (await act(web, winner, chat, "reply", "Again")).status_code == 409
    case = (await act(web, "lee", chat, "release")).json()
    assert case["owner"] is None and case["status"] == "AWAITING_INTENT"
    trail = [(e["role"], e["actor"]) for e in case["events"] if e["actor"]]
    assert trail == [
        ("takeover", winner),
        ("desk", winner),
        ("takeover", "lee"),
        ("release", "lee"),
    ]
    customer = await web.get("/api/chat/" + chat)
    assert "actor" not in customer.text and winner not in customer.text
    assert not fake.applied


async def test_stop_after_lost_booking_surfaces_the_live_attempt(ops, engine):
    web, fake, reload = ops
    chat = (await start(web))["conversation_id"]
    await send(web, chat, "tomorrow evening")
    # The TMS books it, the response is lost and the read-back fails too.
    fake.faults.extend(["lost", 403])
    await send(web, chat, "yes")
    item = (await queue(web))["items"][0]
    assert item["state"] == "uncertain" and item["sent_at"]
    assert len(await send(web, chat, "STOP")) == 1
    intake = reload()
    await make_due(engine)
    await intake.service.outbox.drain()
    report = await queue(web)
    [item] = report["items"]
    assert item["state"] == "uncertain" and item["error"] == "CONTACT_OPTED_OUT"
    assert "The TMS may hold changes we have not confirmed" in report["alerts"]
    key = item["identity"]
    writes = len(posts(fake))
    assert (await recover(web, key, "retry")).status_code == 409
    assert (await recover(web, key, "resolve", "done")).status_code == 409
    checked = (await recover(web, key, "check")).json()["items"][0]
    assert checked["finding"].startswith("Applied · TMS shows REATTEMPT_SCHEDULED")
    assert (await recover(web, key, "resolve")).status_code == 409
    done = await recover(web, key, "resolve", "Asked TMS team to cancel")
    assert done.json()["total"] == 0
    assert (await recover(web, key, "check")).status_code == 409
    assert len(posts(fake)) == writes == 2 and fake.bookings == 1
    log = (await web.get(f"{ROOT}/{chat}", headers=auth("vik"))).json()["events"]
    assert [e["actor"] for e in log if e["role"] in ("recovery", "review")] == [
        "lee"
    ] * 2


async def test_stop_before_dispatch_is_not_reported_as_failure(ops, engine):
    web, fake, _ = ops
    chat = (await start(web))["conversation_id"]
    svc = app.state.conversations
    await send(web, chat, "tomorrow evening")
    bucket = svc.tms.bucket(KEY)
    release = asyncio.Event()
    acquire = bucket.acquire

    async def hold(priority):
        await release.wait()
        await acquire(priority)

    bucket.acquire = hold
    task = asyncio.create_task(send(web, chat, "yes"))
    while True:
        async with engine.connect() as conn:
            if await conn.scalar(select(table.c.identity)):
                break
        await asyncio.sleep(0.01)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    release.set()
    bucket.acquire = acquire
    await send(web, chat, "STOP")
    assert (await queue(web))["total"] == 0
    assert not fake.bookings


@pytest.mark.parametrize("fault", ["lost", "timeout"])
async def test_repeated_retries_never_duplicate_a_booking(ops, engine, fault):
    web, fake, reload = ops
    chat = (await start(web))["conversation_id"]
    await send(web, chat, "tomorrow evening")
    fake.faults.extend([fault, 500, 500, 500, 500])
    await send(web, chat, "yes")
    intake = reload()
    key = (await queue(web))["items"][0]["identity"]
    results = await asyncio.gather(*(recover(web, key, "retry") for _ in range(5)))
    assert {r.status_code for r in results} <= {200, 409}
    assert any(r.is_success for r in results)
    outbox = intake.service.outbox
    await asyncio.gather(*(outbox.drain() for _ in range(3)))
    async with engine.connect() as conn:
        assert await conn.scalar(select(table.c.status)) == "confirmed"
    assert fake.bookings == 1
    assert len(posts(fake)) == (1 if fault == "lost" else 2)
    assert len({(r.headers["Idempotency-Key"], r.content) for r in posts(fake)}) == 1
    assert (await queue(web))["total"] == 0
    assert (await recover(web, key, "retry")).status_code == 409


async def test_retry_waits_for_the_request_in_progress(ops):
    web, fake, _ = ops
    chat = (await start(web))["conversation_id"]
    await send(web, chat, "tomorrow evening")
    fake.faults.append("stall")
    task = asyncio.create_task(send(web, chat, "yes"))
    await asyncio.wait_for(fake.committed.wait(), 5)
    key = (await queue(web))["items"][0]["identity"]
    for action in ("retry", "check"):
        assert (await recover(web, key, action)).status_code == 409
    fake.release.set()
    await task
    assert fake.bookings == 1 and len(posts(fake)) == 1


async def test_queue_reports_age_failures_and_alerts(ops, engine):
    web, fake, _ = ops
    a = (await start(web))["conversation_id"]
    await send(web, a, "tomorrow evening")
    fake.faults.append(403)
    await send(web, a, "yes")
    b = (await start(web, "B"))["conversation_id"]
    await send(web, b, "tomorrow evening")
    fake.faults.append(429)
    await send(web, b, "yes")
    async with engine.begin() as conn:
        await conn.execute(
            update(table)
            .where(table.c.awb == "B")
            .values(created=func.now() - timedelta(minutes=10))
        )
        await conn.execute(
            update(chats)
            .where(chats.c.awb == "A")
            .values(handoff=app.state.conversations.clock() - timedelta(hours=1))
        )
    app.state.intake.sync = "Retrying"
    app.state.intake.beat -= 100
    report = await queue(web)
    assert report["counts"] == {
        "queued": 0,
        "retrying": 1,
        "uncertain": 0,
        "blocked": 0,
        "failed": 1,
    }
    assert [i["awb"] for i in await named(report["items"])] == ["B", "A"]
    assert 595 < report["oldest_seconds"] < 660
    assert report["handoffs"] == {"waiting": 1, "oldest_seconds": 3600}
    assert len(report["alerts"]) == 5
    failed = report["items"][1]["identity"]
    assert (await recover(web, failed, "retry")).status_code == 409
    fake.faults.append(403)
    assert (await recover(web, failed, "check")).status_code == 503
    assert (await recover(web, failed, "resolve", "Called customer")).is_success
    assert not fake.bookings


async def test_damaged_case_does_not_stop_other_reminders(ops, engine):
    web, _, _ = ops
    a = (await start(web))["conversation_id"]
    fake_b = event("B")
    fake_b["customer"]["phone"] = "9000000001"
    ops[1].ndrs["B"] = fake_b
    b = (await start(web, "B"))["conversation_id"]
    svc = app.state.conversations
    async with engine.begin() as conn:
        await conn.execute(
            update(chats)
            .where(chats.c.awb == "A")
            .values(sealed=b"damaged", due=svc.clock() - timedelta(days=1))
        )
    now = svc.clock() + svc.interval
    svc.clock = lambda: now
    await app.state.intake.tick()
    said = (await web.get("/api/chat/" + b)).json()["events"]
    assert [e["role"] for e in said] == ["agent", "agent"]
    assert a != b


async def test_retention_removes_text_but_keeps_opt_out_and_history(ops, engine):
    web, fake, _ = ops
    done = (await start(web))["conversation_id"]
    secret = "Flat 77, Rose Villa, Lake Road, near City Hall, 600001"
    await send(web, done, secret)
    await send(web, done, "yes, correct")
    row = event("B")
    row["customer"]["phone"] = "9000000002"
    fake.ndrs["B"] = row
    waiting = (await start(web, "B"))["conversation_id"]
    await send(web, waiting, "tomorrow evening")
    fake.faults.extend(["timeout", 403])
    await send(web, waiting, "yes")
    svc = app.state.conversations
    base = svc.clock()
    svc.clock = lambda: base + timedelta(days=89)
    assert await purge(svc, timedelta(days=90)) == 0
    svc.clock = lambda: base + timedelta(days=91)
    # The other case still has a request in flight, so it is left alone.
    assert await purge(svc, timedelta(days=90)) == 1
    assert await purge(svc, timedelta(days=90)) == 0
    for case, cleared in ((done, True), (waiting, False)):
        assert (await web.get("/api/chat/" + case)).json()["cleared"] is cleared
    async with engine.connect() as conn:
        kept = (
            await conn.execute(
                select(events.c.role, events.c.sealed)
                .join(chats)
                .where(chats.c.awb == "A")
            )
        ).all()
        sealed = await conn.scalar(select(chats.c.sealed).where(chats.c.awb == "A"))
        assert (
            await conn.scalar(select(table.c.sealed).where(table.c.awb == "A")) == b""
        )
        assert (
            await conn.scalar(select(table.c.sealed).where(table.c.awb == "B")) != b""
        )
    text = " ".join(svc.cipher.decrypt(e.sealed).decode() for e in kept)
    assert "Rose Villa" not in text + svc.cipher.decrypt(sealed).decode()
    assert {"operation", "confirmation", "tms", "result", "retention"} == {
        e.role for e in kept
    } - {"parse", "dispatch"}
    # The same NDR cannot open again, and STOP still works from the old link.
    assert (await start(web))["messages"] == []
    assert len(await send(web, done, "STOP")) == 1
    async with engine.connect() as conn:
        assert await conn.scalar(select(func.count()).select_from(stops)) == 1


async def test_logs_hold_no_customer_data_or_tokens(ops, caplog):
    web, fake, reload = ops
    with private_logs(), caplog.at_level(logging.DEBUG):
        chat = (await start(web))["conversation_id"]
        await send(web, chat, "House 9, Hidden Street, near Old Fort, 600001")
        fake.faults.append(500)
        await send(web, chat, "yes, correct")
        await web.get(ROOT, headers={"Authorization": "Bearer leaked-token"})
        await web.post("/webhooks/tms", json={"awb": "A"})
        await act(web, "asha", chat, "take")
        await reload().tick()
    assert "Operations sign-in rejected" in caplog.text
    assert "Webhook rejected" in caplog.text
    for private in (
        "Hidden Street",
        "Old Fort",
        "600001",
        "9000000000",
        KEY,
        "leaked-token",
        "asha-token",
        chat,
    ):
        assert private not in caplog.text


async def test_pilot_measures_match_timeline_events(ops, engine):
    web, fake, _ = ops
    svc = app.state.conversations
    now = svc.clock()
    svc.clock = lambda: now
    for n, awb in enumerate("PQR"):
        row = event(awb)
        row["customer"]["phone"] = f"900000010{n}"
        row["attempted_at"] = (now - timedelta(minutes=10)).isoformat()
        fake.ndrs[awb] = row
        chat = (await start(web, awb))["conversation_id"]
        await app.state.intake.tick()
        if awb == "R":
            continue
        opening = (await web.get("/api/chat/" + chat)).json()["receipt_id"]
        await web.post(
            f"/api/chat/{chat}/receipt",
            json={"opening_id": opening, "stage": "delivered"},
        )
        await web.post("/api/chat/" + chat, json={"text": "tomorrow evening"})
        assert await send(web, chat, "yes")

    async def pilot(**params):
        res = await web.get("/api/ops/pilot", params=params, headers=auth("vik"))
        return {m["name"].split()[0]: m for m in res.json()["measures"]}, res.json()

    m, report = await pilot()
    # A scheduled attempt is never reported as delivered.
    assert m["Delivered"]["value"] is None and m["Delivered"]["pending"] == 2
    assert m["Returned"]["value"] is None and m["Returned"]["denominator"] is None
    assert m["Median"]["value"] == 600 and m["Median"]["pending"] == 1
    assert m["Reached"]["value"] == pytest.approx(200 / 3)
    assert m["Reached"]["pending"] == 1
    assert report["cost"]["model_inr_per_delivered"] is None
    assert report["cost"]["operating_inr"] is None
    async with engine.connect() as conn:
        logged = dict(
            (
                await conn.execute(
                    select(events.c.role, func.count()).group_by(events.c.role)
                )
            ).all()
        )
    assert logged["chat_delivery"] == m["Reached"]["numerator"] == 2
    assert logged["confirmation"] == m["Delivered"]["pending"]
    now += timedelta(days=8)
    assert (await pilot())[0]["Delivered"]["value"] == 0
    real = shipment
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "tests.fake_tms.shipment",
            lambda awb: {**real(awb), "status": "DELIVERED" if awb == "P" else "NDR"},
        )
        await app.state.intake.delivery_check()
    m, report = await pilot()
    assert m["Delivered"]["value"] == 50 and m["Delivered"]["unknown"] == 1
    assert report["cost"]["model_inr_per_delivered"] == 0
    assert (await pilot(brand="Nobody"))[1]["shipments"] == 0


async def test_restricted_login_runs_the_app_without_owner_rights(
    ops, engine, postgres
):
    web, fake, _ = ops
    password = uuid4().hex
    await roles.restrict(engine, password)
    await roles.restrict(engine, password)
    host = postgres.split("@")[1]
    limited = create_async_engine(
        f"postgresql+asyncpg://{roles.ROLE}:{password}@{host}", hide_parameters=True
    )
    svc = app.state.conversations
    try:
        svc.engine = svc.outbox.engine = limited
        chat = (await start(web))["conversation_id"]
        await app.state.intake.tick()
        await send(web, chat, "tomorrow evening")
        assert await send(web, chat, "yes") and fake.bookings == 1
        assert (await queue(web))["total"] == 0
        await send(web, chat, "STOP")
        later = svc.clock() + timedelta(days=91)
        svc.clock = lambda: later
        assert await purge(svc, timedelta(days=90)) == 1
        for sql in (
            "DELETE FROM suppressions",
            "UPDATE conversation_events SET role = 'x'",
            "DELETE FROM conversations",
            "DELETE FROM tms_outbox",
            "DROP TABLE suppressions",
            "CREATE ROLE intruder",
        ):
            with pytest.raises(ProgrammingError):
                async with limited.begin() as conn:
                    await conn.exec_driver_sql(sql)
    finally:
        await limited.dispose()


async def test_wrong_key_refuses_to_start(ops, engine):
    from cryptography.fernet import Fernet

    web, _, _ = ops
    await start(web)
    stranger = Fernet.generate_key().decode()
    with pytest.raises(RuntimeError, match="OUTBOX_KEY"):
        await startup.verify_key(engine, stranger)
    async with engine.begin() as conn:
        for name in (events, chats):
            await conn.execute(name.delete())
    await startup.verify_key(engine, stranger)
    await startup.verify_key(engine, stranger)
    with pytest.raises(RuntimeError, match="OUTBOX_KEY"):
        await startup.verify_key(engine, Fernet.generate_key().decode())


async def test_second_worker_is_refused_until_the_first_stops(engine):
    first = startup.SingleWorker(engine, wait=1)
    await first.acquire()
    with pytest.raises(RuntimeError, match="Another worker"):
        await startup.SingleWorker(engine, wait=1).acquire()
    await first.release()
    second = startup.SingleWorker(engine, wait=3)
    await second.acquire()
    assert second.held
    await second.release()


async def test_failed_worker_is_restarted(monkeypatch):
    calls = []
    pause = asyncio.sleep
    monkeypatch.setattr("app.main.asyncio.sleep", lambda _: pause(0))
    app.state.restarts = 0

    async def work():
        calls.append(1)
        if len(calls) < 3:
            raise KeyError("private")
        await asyncio.Event().wait()

    task = asyncio.create_task(supervise(app, work))
    async with asyncio.timeout(2):
        while len(calls) < 3:
            await pause(0)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert app.state.restarts == 2
