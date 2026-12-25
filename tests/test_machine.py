from datetime import datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from app.agent.machine import IST, Session, State
from app.agent.templates import OPENINGS, day_name, opening
from app.tms.contracts import Serviceability

NOW = datetime(2026, 12, 22, 10, tzinfo=IST)


def session(state=State.AWAITING_DATE_SLOT):
    return Session(key="pilot", city="Delhi", state=state, lang="en")


@pytest.mark.parametrize(
    "text,offset,slot",
    [
        ("Main ghar pe nahi tha, parso subah theek hai", 2, "morning"),
        ("not tomorrow, day after in the evening", 2, "evening"),
        ("day after tomorrow afternoon", 2, "afternoon"),
        ("kal dopahar", 1, "afternoon"),
        ("useless people, come tomorrow evening", 1, "evening"),
        ("cricket score? Deliver tomorrow morning", 1, "morning"),
        ("aaj shaam", 0, "evening"),
    ],
)
async def test_date_and_intent_precedence(text, offset, slot):
    c = session()
    reply = await c.receive(text, NOW, AsyncMock())
    assert c.state == State.AWAITING_CONFIRM
    assert c.fields["date"] == (NOW.date() + timedelta(days=offset)).isoformat()
    assert c.fields["slot"] == slot
    assert day_name(c.lang, c.fields["date"]) in reply


@pytest.mark.parametrize(
    "text", ["Sorry phone band tha", "Don't stop my delivery", "phone band tha kal"]
)
async def test_not_stop(text):
    c = session()
    await c.receive(text, NOW, AsyncMock())
    assert c.action != "opt-out"


@pytest.mark.parametrize(
    "text", ["STOP", "stop bhejna band karo", "Please stop sending messages"]
)
async def test_stop_during_takeover(text):
    c = session()
    c.human = True
    await c.receive("kal shaam", NOW, AsyncMock())
    assert c.action is None
    await c.receive(text, NOW, AsyncMock())
    assert c.action == "opt-out" and c.state == State.EXECUTING


@pytest.mark.parametrize(
    "text",
    [
        "parso subah",
        "sunday evening",
        "2026-12-24 evening",
        "in 4 days morning",
        "2026-02-31 afternoon",
    ],
)
async def test_friday_invalid_dates(text):
    c = session()
    reply = await c.receive(text, datetime(2026, 12, 25, 10, tzinfo=IST), AsyncMock())
    assert c.state == State.AWAITING_DATE_SLOT
    assert "26 December" in reply and "27 December" not in reply
    assert "date" not in c.fields


async def test_partial_slot_and_expiry_at_confirmation():
    c = session()
    assert "slot" in await c.receive("today", NOW, AsyncMock())
    await c.receive("morning", NOW, AsyncMock())
    assert c.state == State.AWAITING_CONFIRM
    reply = await c.receive("yes", NOW.replace(hour=13), AsyncMock())
    assert c.state == State.AWAITING_DATE_SLOT and "morning" not in reply
    reply = await c.receive("evening", NOW.replace(hour=13), AsyncMock())
    assert "evening" in reply


async def test_no_correction_and_handoff():
    c = session()
    await c.receive("kal shaam", NOW, AsyncMock())
    assert "subah" in await c.receive("actually subah", NOW, AsyncMock())
    await c.receive("no", NOW, AsyncMock())
    assert c.state == State.AWAITING_INTENT and not c.action
    for text in ("Who won cricket today?", "Recommend a phone"):
        await c.receive(text, NOW, AsyncMock())
    assert c.state == State.HANDOFF


async def test_three_bad_pins_then_handoff():
    c = session(State.AWAITING_ADDRESS)
    check = AsyncMock(
        return_value=Serviceability(pincode="999999", valid=True, serviceable=False)
    )
    for text in ("House 3, East Road, near SBI Bank, 12345", "999999", "12345"):
        await c.receive(text, NOW, check)
    assert c.state == State.HANDOFF
    check.assert_awaited_once_with("999999")


async def test_address_correction_preserves_landmark():
    c = session(State.AWAITING_ADDRESS)
    check = AsyncMock(
        return_value=Serviceability(
            pincode="411021", valid=True, serviceable=True, city="Pune"
        )
    )
    await c.receive(
        "Address galat hai. B-17, Green Park, Mandir ke paas, pincode 41102", NOW, check
    )
    assert c.state == State.AWAITING_PINCODE
    await c.receive("Sorry, 411021 hai", NOW, check)
    assert c.fields == {
        "line1": "B-17, Green Park",
        "landmark": "Mandir",
        "pincode": "411021",
        "city": "Pune",
    }
    assert c.state == State.AWAITING_CONFIRM


def test_bilingual_openings():
    for reason, (en, _, hi) in OPENINGS.items():
        reply = opening(reason, "Example", None)
        assert en in reply and hi in reply


@pytest.mark.parametrize(
    "correction", ["not tomorrow", "tomorrow or day after", "morning or afternoon"]
)
async def test_ambiguous_change_drops_prior_confirmation(correction):
    c = session()
    await c.receive("tomorrow morning", NOW, AsyncMock())
    await c.receive(correction, NOW, AsyncMock())
    await c.receive("yes", NOW, AsyncMock())
    assert c.state != State.EXECUTING


async def test_incomplete_pin_cannot_reuse_previous_value():
    c = session()
    check = AsyncMock(
        return_value=Serviceability(pincode="600001", valid=True, serviceable=True)
    )
    await c.receive("House 5, Lake Road, near Park, 600001", NOW, check)
    await c.receive("pincode 1234", NOW, check)
    assert c.state == State.AWAITING_PINCODE and "pincode" not in c.fields


async def test_human_requested():
    c = session()
    await c.receive("Can I speak to a human?", NOW, AsyncMock())
    assert c.state == State.HANDOFF
