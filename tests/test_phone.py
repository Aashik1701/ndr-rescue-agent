"""A phone number is not a PIN. The rest of the message still counts."""

from unittest.mock import AsyncMock

import pytest

from app.agent.machine import State
from app.nlu.rules import address_parts, without_phone
from tests.test_multilingual import NOW, fresh
from tests.test_places import pin

NEVER = AsyncMock(side_effect=AssertionError("A phone number was checked as a PIN"))


@pytest.mark.parametrize(
    "text",
    [
        "Tomorrow evening please, call 98765 43210",
        "Tomorrow evening please, call +91-98765-43210",
        "Tomorrow evening please, call 044 2345 6789",
        "kal shaam ko bhejo, mera number 9876543210 hai",
        "कल शाम को भेजिए, मेरा नंबर ९८७६५ ४३२१० है",
        "நாளை மாலை வாங்க, என் நம்பர் 98765 43210",
    ],
)
async def test_the_day_is_kept_beside_a_phone_number(text):
    c = fresh()
    c.state = State.AWAITING_DATE_SLOT
    await c.receive(text, NOW, NEVER)
    assert (c.state, c.action) == (State.AWAITING_CONFIRM, "reattempt")
    assert c.fields["slot"] == "evening"


@pytest.mark.parametrize(
    "text",
    [
        "Flat 302, Lake Road, 560038, phone 98765 43210",
        "Flat 302, Lake Road, phone no. 98765 43210, 560038",
        "My number is 98765 43210, Flat 302, Lake Road, 560038",
    ],
)
async def test_an_address_never_holds_the_phone_number(text):
    c = fresh()
    c.state = State.AWAITING_ADDRESS
    await c.receive(text, NOW, pin("560038"))
    assert c.state == State.AWAITING_CONFIRM
    assert (c.fields["line1"], c.fields["pincode"]) == ("Flat 302, Lake Road", "560038")


@pytest.mark.parametrize(
    "text", ["9876543210", "call me on 98765 43210", "मेरा नया नंबर 98765 43210 है"]
)
async def test_only_a_person_can_use_a_phone_number(text):
    c = fresh()
    c.state = State.AWAITING_DATE_SLOT
    await c.receive(text, NOW, NEVER)
    assert c.state == State.HANDOFF


async def test_a_phone_number_beside_yes_is_not_consent():
    c = fresh()
    c.state = State.AWAITING_DATE_SLOT
    card = await c.receive("tomorrow evening", NOW, NEVER)
    assert await c.receive("yes, call 98765 43210", NOW, NEVER) == card
    assert c.state == State.AWAITING_CONFIRM
    await c.receive("yes", NOW, NEVER)
    assert c.state == State.EXECUTING


async def test_stop_still_wins():
    c = fresh()
    await c.receive("No more messages to 98765 43210", NOW, NEVER)
    assert (c.state, c.action) == (State.EXECUTING, "opt-out")


@pytest.mark.parametrize("state", [State.AWAITING_ADDRESS, State.AWAITING_PINCODE])
async def test_a_mistyped_pin_is_still_called_wrong(state):
    c = fresh()
    c.state, c.action = state, "address"
    text = "9876543210" if state == State.AWAITING_PINCODE else "pincode 9876543210"
    await c.receive(text, NOW, NEVER)
    assert c.state == State.AWAITING_PINCODE


@pytest.mark.parametrize(
    "text", ["Plot 98, 600 017", "Flat 7, 600017", "29 December", "House 98, 560038"]
)
def test_other_numbers_are_left_alone(text):
    assert without_phone(text) == text
    assert (
        "pincode" not in address_parts(text) or len(address_parts(text)["pincode"]) == 6
    )
