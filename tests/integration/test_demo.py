"""The demo chat on the first page: open to everyone, so limited and kept apart."""

import json
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select

from app.api import demo
from app.main import app
from app.services.conversations import chats
from tests.fake_tms import event
from tests.integration.test_eval import send
from tests.integration.test_operations import auth, ops  # noqa: F401

CHOICE = {"reason": "CUSTOMER_NOT_REACHABLE", "language": "en"}


@pytest.fixture
async def sandbox(ops, monkeypatch):  # noqa: F811
    """The TMS double, with the two calls that make a tenant and a parcel."""
    web, fake, _ = ops
    monkeypatch.setenv("EVAL_HOOKS", "true")
    monkeypatch.setattr(demo.asyncio, "sleep", no_wait)
    demo.made.clear()
    calls, faults = [], []

    async def answer(request):
        name = request.url.path.split("/")[-1]
        if "/sandbox/" not in request.url.path:
            return await fake(request)
        calls.append((name, request.headers.get("Authorization")))
        if faults:
            return httpx.Response(faults.pop(0), json={})
        if name == "tenants":
            return httpx.Response(201, json={"api_key": "key-" + uuid4().hex})
        body = json.loads(request.content)
        row = event(f"D{len(fake.ndrs)}")
        row["reason_code"] = body["reason_code"]
        row["customer"]["preferred_language"] = body["language"]
        fake.ndrs[row["awb"]] = row
        return httpx.Response(201, json={"awb": row["awb"]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as http:
        monkeypatch.setattr(app.state.conversations.tms, "http", http)
        yield web, calls, faults
    demo.made.clear()


async def no_wait(_):
    pass


async def begin(web, **change):
    return await web.post("/api/demo", json=CHOICE | change)


async def test_a_visitor_gets_a_chat_without_a_link_or_token(sandbox):
    web, calls, _ = sandbox
    assert (await web.get("/api/demo")).json() == {"open": True}
    made = await begin(web, reason="ADDRESS_ISSUE")
    # Only the chat link comes back, never the tenant key.
    assert made.is_success and list(made.json()) == ["conversation_id"]
    page = (await web.get("/api/chat/" + made.json()["conversation_id"])).json()
    first = page["events"][0]["text"]
    assert "street and six-digit pincode" in first and "if there is one" in first
    assert [name for name, _ in calls] == ["tenants", "ndr"]
    assert calls[0][1] is None and calls[1][1].startswith("Bearer key-")
    # The page says that the desk does not have this parcel, and it does not.
    assert page["demo"] is True and "tenant" not in page
    desk = (await web.get("/api/ops/conversations", headers=auth("vik"))).json()
    assert desk["count"] == 0


async def test_stop_ends_only_the_visitors_own_chat(sandbox):
    web, _, _ = sandbox
    one, two = [(await begin(web)).json()["conversation_id"] for _ in range(2)]
    await send(web, one, "STOP")
    states = [(await web.get("/api/chat/" + id)).json()["status"] for id in (one, two)]
    assert states[0] == "OPTED_OUT" and states[1] != "OPTED_OUT"
    assert await send(web, two, "tomorrow evening")


async def test_demo_chats_never_reach_the_desk(sandbox):
    web, _, _ = sandbox
    await begin(web)
    desk = await web.get("/api/ops/conversations", headers=auth("vik"))
    assert desk.json()["count"] == 0
    assert (await web.get("/api/ops/pilot", headers=auth("vik"))).json()[
        "shipments"
    ] == 0


async def test_the_demo_is_limited_for_everyone_together(sandbox, monkeypatch):
    web, calls, _ = sandbox
    now = 1000.0
    monkeypatch.setattr(demo.time, "monotonic", lambda: now)
    for _ in range(10):
        assert (await begin(web)).is_success
    made = len(calls)
    refused = await begin(web)
    assert refused.status_code == 429 and "Wait a minute" in refused.json()["detail"]
    assert len(calls) == made
    now += 60
    assert (await begin(web)).is_success
    # Then the limit for the hour.
    demo.made.clear()
    demo.made.extend([now] * 120)
    now += 3599
    assert (await begin(web)).status_code == 429
    now += 1
    assert (await begin(web)).is_success


async def test_sandbox_errors_are_repeated_then_explained(sandbox):
    web, _, faults = sandbox
    faults[:] = [500, 429, 503]
    assert (await begin(web)).is_success
    faults[:] = [500] * 4
    failed = await begin(web)
    assert failed.status_code == 503 and "try again" in failed.json()["detail"]
    faults[:] = [400]
    assert (await begin(web)).status_code == 503
    async with app.state.conversations.engine.connect() as conn:
        assert await conn.scalar(select(func.count()).select_from(chats)) == 1


async def test_only_listed_choices_and_only_when_enabled(sandbox, monkeypatch):
    web, calls, _ = sandbox
    for bad in ({"reason": "OTHER"}, {"language": "fr"}, {"awb": "X"}):
        assert (await begin(web, **bad)).status_code == 422
    monkeypatch.setenv("EVAL_HOOKS", "false")
    assert (await web.get("/api/demo")).json() == {"open": False}
    assert (await begin(web)).status_code == 404
    assert not calls
