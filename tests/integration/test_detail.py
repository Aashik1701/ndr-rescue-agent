"""What the desk is told about a shipment. It must never claim more than we know."""

import json
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.main import app
from app.services.conversations import chats
from app.services.outbox import table
from app.services.retention import purge
from tests.integration.test_eval import KEY, send, start
from tests.integration.test_operations import (  # noqa: F401
    QUEUE,
    ROOT,
    act,
    auth,
    ops,
    recover,
)

ADDRESS = "Flat 302, Lake Road, near SBI ATM, 560038"


async def detail(web, chat, who="vik"):
    if who == "vik":
        # A viewer only ever has the desk's reference.
        async with app.state.conversations.engine.connect() as conn:
            chat = await conn.scalar(select(chats.c.ref).where(chats.c.id == chat))
    res = await web.get(f"{ROOT}/{chat}", headers=auth(who))
    assert res.is_success
    return res.json()


async def change(**values):
    async with app.state.conversations.engine.begin() as conn:
        await conn.execute(update(table).values(**values))


async def test_a_booking_from_nothing_to_confirmed(ops):  # noqa: F811
    web, fake, _ = ops
    chat = (await start(web))["conversation_id"]
    assert (await detail(web, chat))["changes"] == []
    await send(web, chat, "tomorrow evening")
    # Proposed is not requested.
    assert (await detail(web, chat))["changes"] == []
    await send(web, chat, "yes")
    before = len(fake.requests)
    for who in ("vik", "asha", "lee"):
        case = await detail(web, chat, who)
        (found,) = case["changes"]
        assert (found["action"], found["state"]) == ("reattempt", "confirmed")
        assert (found["date"], found["slot"]) == ("2026-12-23", "evening")
        assert found["sent_at"] and not found["error"]
        assert case["delivered"] is None, "a booking is not a delivery"
        # The stored request also holds the TMS key and a note.
        text = json.dumps(case)
        assert KEY not in text and "sealed" not in text
        assert "identity" not in found
    assert len(fake.requests) == before, "reading a case never calls the TMS"
    assert "changes" not in (await web.get("/api/chat/" + chat)).json()


async def test_an_address_is_not_repeated_in_the_facts(ops):  # noqa: F811
    web, _, _ = ops
    chat = (await start(web))["conversation_id"]
    await send(web, chat, ADDRESS)
    await send(web, chat, "yes")
    case = await detail(web, chat, "asha")
    assert case["changes"][0]["action"] == "address"
    assert "Lake Road" not in json.dumps(case["changes"])
    facts = {k: v for k, v in case.items() if k != "events"}
    assert "9000000000" not in json.dumps(case) and "Lake Road" not in json.dumps(facts)


async def test_uncertain_until_the_tms_is_read_back(ops):  # noqa: F811
    web, fake, _ = ops
    chat = (await start(web))["conversation_id"]
    await send(web, chat, "tomorrow evening")
    fake.faults.extend(["lost"] + [500] * 20)
    await send(web, chat, "yes")
    (found,) = (await detail(web, chat))["changes"]
    assert found["state"] == "uncertain" and found["error"]
    assert found["finding"] is None
    fake.faults.clear()
    async with app.state.conversations.engine.connect() as conn:
        identity = await conn.scalar(select(table.c.identity))
    assert (await recover(web, identity, "check")).is_success
    (found,) = (await detail(web, chat))["changes"]
    # A person looked, and the TMS had it. Our own record is still open.
    assert found["finding"].startswith("Applied") and found["checked_at"]
    assert found["state"] == "uncertain"


@pytest.mark.parametrize(
    ("values", "state"),
    [
        ({"status": "pending", "sent_at": None, "attempts": 0}, "queued"),
        ({"status": "pending", "sent_at": None, "attempts": 2}, "retrying"),
        ({"status": "pending", "attempts": 2, "error": "HTTP_500"}, "uncertain"),
        ({"status": "pending", "error": "DECRYPTION_FAILED"}, "blocked"),
        ({"status": "rejected", "error": "NDR_CLOSED"}, "failed"),
        ({"status": "rejected", "error": "CONTACT_OPTED_OUT"}, "uncertain"),
        (
            {"status": "rejected", "error": "CONTACT_OPTED_OUT", "sent_at": None},
            "cancelled",
        ),
    ],
)
async def test_every_state_has_its_own_name(ops, values, state):  # noqa: F811
    web, _, _ = ops
    chat = (await start(web))["conversation_id"]
    await send(web, chat, "tomorrow evening")
    await send(web, chat, "yes")
    await change(**values)
    (found,) = (await detail(web, chat))["changes"]
    assert found["state"] == state


async def test_order_and_missing_parts(ops):  # noqa: F811
    web, _, _ = ops
    chat = (await start(web))["conversation_id"]
    await send(web, chat, "tomorrow evening")
    await send(web, chat, "yes")
    await send(web, chat, "STOP")
    case = await detail(web, chat)
    assert [c["action"] for c in case["changes"]] == ["reattempt", "opt-out"]
    assert [e["id"] for e in case["events"]] == sorted(e["id"] for e in case["events"])
    # A request sealed with another key still shows, without its slot.
    await change(sealed=b"unreadable")
    (booking, _) = (await detail(web, chat))["changes"]
    assert booking["state"] == "confirmed" and booking["slot"] is None
    # After scheduled deletion the outcome stays and the details are gone.
    svc = app.state.conversations
    clock = svc.clock
    svc.clock = lambda: clock() + timedelta(days=400)
    assert await purge(svc, timedelta(days=90))
    case = await detail(web, chat)
    assert case["purged"] and len(case["changes"]) == 2
    assert case["changes"][0]["slot"] is None
    assert not [e for e in case["events"] if e["role"] == "ndr"]


async def test_another_company_with_the_same_parcel(ops):  # noqa: F811
    web, _, _ = ops
    mine = (await start(web))["conversation_id"]
    other = (await start(web, key="other"))["conversation_id"]
    await send(web, other, "tomorrow evening")
    await send(web, other, "yes")
    assert (await detail(web, mine))["changes"] == []
    assert (await web.get(f"{ROOT}/{other}", headers=auth("lee"))).status_code == 404
