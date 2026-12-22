import asyncio
from uuid import uuid4

import pytest

from app.main import app
from app.services.desk import Desk
from app.services.intake import Intake
from tests.integration.test_eval import KEY, start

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


async def test_hook_poll_and_permissions(desk):
    web, _, _ = desk
    hook = "/webhooks/tms"
    body = {"event": "ndr.created", "data": {"awb": "A1"}}
    assert (await web.post(hook, json=body)).status_code == 401
    assert (await web.post(hook, json=body, headers=HOOK)).is_success
    intake = app.state.intake
    await intake.poll()
    assert set(intake.pending) == {"NDRA2", "NDRA3"}
    await intake.webhook("A1")
    listing = (
        await web.get(
            ROOT
            + "?brand=Example&reason=ADDRESS_ISSUE&language=en&status=AWAITING_ADDRESS&q=A1",
            headers=AUTH,
        )
    ).json()
    assert listing["count"] == listing["metrics"]["contacted"] == 1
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
    assert [e["role"] for e in case["events"]] == ["ndr", "agent", "agent", "handoff"]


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
    assert any("Retry" in e["text"] for e in log)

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
