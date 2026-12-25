"""Silence sends a case to the desk. The customer may still come back."""

import pytest

from app.main import app
from tests.integration.test_eval import send, start
from tests.integration.test_operations import act, ops  # noqa: F401
from tests.integration.test_takeover import case


async def silent(web, **k):
    chat = (await start(web, **k))["conversation_id"]
    svc = app.state.conversations
    for _ in range(2):
        later = svc.clock() + svc.interval
        svc.clock = lambda later=later: later
        await app.state.intake.tick()
    found = await case(web, chat)
    assert (found["status"], found["outcome"]) == ("HANDOFF", "no_reply")
    return chat


async def test_the_assistant_answers_a_late_customer(ops):  # noqa: F811
    web, fake, _ = ops
    chat = await silent(web)
    shown = (await web.get("/api/chat/" + chat)).json()
    # No promise of a person, and the choices are there.
    assert shown["status"] == "AWAITING_INTENT" and shown["options"]
    await send(web, chat, "tomorrow evening")
    assert not fake.bookings
    await send(web, chat, "yes")
    assert fake.bookings == 1
    found = await case(web, chat)
    assert (found["status"], found["outcome"]) == ("RESOLVED", "reattempt")
    roles = [e["role"] for e in found["events"]]
    assert roles.count("resume") == 1 and roles.index("resume") > roles.index("handoff")
    # The one reminder is still the only one.
    sent = [e for e in found["events"] if e["role"] == "agent"]
    svc = app.state.conversations
    later = svc.clock() + 3 * svc.interval
    svc.clock = lambda: later
    await app.state.intake.tick()
    after = await case(web, chat)
    assert [e for e in after["events"] if e["role"] == "agent"] == sent


async def test_a_person_who_took_the_case_keeps_it(ops):  # noqa: F811
    web, fake, _ = ops
    chat = await silent(web)
    assert (await act(web, "asha", chat, "take")).is_success
    assert not await send(web, chat, "tomorrow evening")
    found = await case(web, chat)
    assert found["owner"] == "asha" and not fake.applied


async def test_asking_for_a_person_still_waits_for_one(ops):  # noqa: F811
    web, _, _ = ops
    chat = await silent(web)
    assert await send(web, chat, "I want to talk to a person")
    assert not await send(web, chat, "tomorrow evening")
    found = await case(web, chat)
    assert found["status"] == "HANDOFF" and found["outcome"] is None
    shown = (await web.get("/api/chat/" + chat)).json()
    assert shown["status"] == "HANDOFF"


async def test_a_late_stop_is_still_a_stop(ops):  # noqa: F811
    web, fake, _ = ops
    chat = await silent(web)
    await send(web, chat, "STOP")
    found = await case(web, chat)
    assert found["status"] == "OPTED_OUT"
    assert "resume" not in [e["role"] for e in found["events"]]
    assert not fake.bookings


@pytest.mark.parametrize("text", ["Flat 4B, Hill Road, Mumbai 600001"])
async def test_an_address_without_a_landmark_reaches_the_tms(ops, text):  # noqa: F811
    web, _, _ = ops
    chat = await silent(web)
    await send(web, chat, text)
    await send(web, chat, "yes")
    found = await case(web, chat)
    assert (found["status"], found["outcome"]) == ("RESOLVED", "address_update")
    assert found["changes"][0]["state"] == "confirmed"


async def test_stop_in_one_demo_company_leaves_another_alone(ops):  # noqa: F811
    web, _, _ = ops
    first = (await start(web, key="demo-one"))["conversation_id"]
    other = (await start(web, key="demo-two"))["conversation_id"]
    await send(web, first, "STOP")
    await send(web, other, "tomorrow evening")
    await send(web, other, "yes")
    assert (await web.get("/api/chat/" + first)).json()["status"] == "OPTED_OUT"
    assert (await web.get("/api/chat/" + other)).json()["status"] == "RESOLVED"
