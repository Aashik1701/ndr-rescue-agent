"""Choosing a new delivery time: never a passed slot, never one nobody agreed to."""

import asyncio
from datetime import datetime, timedelta

from app.agent.slots import IST
from app.main import app
from tests.integration.test_address import post, sent
from tests.integration.test_chat_choices import roles
from tests.integration.test_desk import desk  # noqa: F401
from tests.integration.test_eval import start


def at(hour, days=0):
    """Set India time for the assistant and for the last check before sending."""
    svc = app.state.conversations
    today = svc.clock().astimezone(IST).date() + timedelta(days=days)
    now = datetime(today.year, today.month, today.day, hour, tzinfo=IST)
    svc.clock = svc.outbox.clock = lambda: now


async def test_a_slot_that_passes_before_the_yes_is_not_booked(desk):  # noqa: F811
    web, fake, _ = desk
    at(9)
    chat = (await start(web))["conversation_id"]
    case = await post(web, chat, "another day")
    today = case["options"][0]
    assert [s["id"] for s in today["slots"]] == ["morning", "afternoon", "evening"]
    case = await post(web, chat, f"{today['text']} morning", case)
    assert case["status"] == "AWAITING_CONFIRM"
    at(13)
    # The screen can see that the offered slot is gone.
    case = (await web.get(f"/api/chat/{chat}")).json()
    assert [s["id"] for s in case["options"][0]["slots"]] == ["afternoon", "evening"]
    assert (case["proposal"]["date"], case["proposal"]["slot"]) == (
        today["date"],
        "morning",
    )
    case = await post(web, chat, "Yes", case)
    assert case["status"] == "AWAITING_DATE_SLOT" and not sent(fake)
    # It asks for another slot and picks none by itself.
    assert roles(case, "agent")[-1].endswith("afternoon, evening")
    case = await post(web, chat, "evening", case)
    assert case["proposal"]["slot"] == "evening" and not sent(fake)
    assert (await post(web, chat, "Yes", case))["status"] == "RESOLVED"
    assert [(b["date"], b["slot"]) for b in sent(fake)] == [(today["date"], "evening")]


async def test_two_screens_choosing_different_slots(desk):  # noqa: F811
    web, fake, _ = desk
    chat = (await start(web))["conversation_id"]
    case = await post(web, chat, "another day")
    day = case["options"][-1]["text"]
    first = await post(web, chat, f"{day} morning", case)
    second = await post(web, chat, f"{day} evening", case)
    # The first screen still offers the morning.
    case = await post(web, chat, "Yes", first)
    assert case["status"] == "AWAITING_CONFIRM" and not fake.bookings
    assert case["proposal"]["slot"] == "evening"
    # The question was repeated after the second screen was drawn, so it asks again
    # too. Only a yes to the latest question books, and only once.
    assert (await post(web, chat, "Yes", second))["status"] == "AWAITING_CONFIRM"
    assert not fake.bookings
    case = (await web.get(f"/api/chat/{chat}")).json()
    done = await asyncio.gather(*(post(web, chat, "Yes", case) for _ in range(3)))
    assert {c["status"] for c in done} == {"RESOLVED"} and fake.bookings == 1
    assert [b["slot"] for b in sent(fake)] == ["evening"]
