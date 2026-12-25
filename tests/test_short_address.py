"""Most people give no landmark. A house number and a PIN are enough."""

from unittest.mock import AsyncMock

import pytest

from app.agent.machine import State
from app.nlu.rules import named_city
from app.tms.contracts import AddressChange, Serviceability
from tests.test_multilingual import NOW, fresh


def pin(code="400058"):
    return AsyncMock(
        return_value=Serviceability(pincode=code, valid=True, serviceable=True)
    )


@pytest.mark.parametrize(
    ("raw", "line", "city"),
    [
        (
            "Flat 4B, Sunrise Apartments, Andheri West, Mumbai 400058",
            "Flat 4B, Sunrise Apartments, Andheri West",
            "Mumbai",
        ),
        ("12 MG Road, Bengaluru, Karnataka - 560001", "12 MG Road", "Bengaluru"),
        (
            "House 7, Lake View Road, chennai pin 600001",
            "House 7, Lake View Road",
            "Chennai",
        ),
        ("मकान 5, गांधी रोड, मुंबई 400058", "मकान 5, गांधी रोड", "Mumbai"),
        ("எண் 5, காந்தி சாலை, சென்னை 600001", "எண் 5, காந்தி சாலை", "Chennai"),
    ],
)
async def test_an_address_without_a_landmark_is_offered_back(raw, line, city):
    c = fresh()
    c.city, c.state = "Delhi", State.AWAITING_ADDRESS
    reply = await c.receive(raw, NOW, pin())
    assert c.state == State.AWAITING_CONFIRM and line in reply and city in reply
    assert reply.count(city) == 1 and "None" not in reply and "Delhi" not in reply
    body = AddressChange.model_validate(c.fields).model_dump(mode="json")
    assert body["line1"] == line and body["city"] == city and body["landmark"] is None


async def test_the_old_city_stays_when_none_is_named():
    c = fresh()
    c.city, c.state = "Mumbai", State.AWAITING_ADDRESS
    # An area is never taken for a city.
    await c.receive("Flat 4B, Andheri West 400058", NOW, pin())
    assert c.fields["city"] == "Mumbai"
    assert c.fields["line1"] == "Flat 4B, Andheri West"


async def test_a_new_address_forgets_the_city_of_the_last_one():
    c = fresh()
    c.city, c.state = "Delhi", State.AWAITING_ADDRESS
    await c.receive("Flat 4B, Hill Road, Mumbai 400058", NOW, pin())
    await c.receive("address is Flat 9, Ring Road 110001", NOW, pin())
    assert c.fields["city"] == "Delhi" and "Mumbai" not in str(c.fields)


@pytest.mark.parametrize(
    "raw", ["Sunrise Apartments, Andheri West 400058", "Flat 4B, Andheri West"]
)
async def test_the_house_number_and_pin_are_still_needed(raw):
    c = fresh()
    c.state = State.AWAITING_ADDRESS
    await c.receive(raw, NOW, pin())
    assert c.state == State.AWAITING_ADDRESS
    await c.receive("yes", NOW, pin())
    assert c.state != State.EXECUTING


async def test_the_pin_may_follow_in_its_own_message():
    c = fresh()
    c.state = State.AWAITING_ADDRESS
    await c.receive("Flat 4B, Andheri West", NOW, pin())
    await c.receive("400058", NOW, pin())
    assert c.state == State.AWAITING_CONFIRM
    assert c.fields["line1"] == "Flat 4B, Andheri West"


async def test_a_pin_outside_the_service_area_is_still_refused():
    c = fresh()
    c.state = State.AWAITING_ADDRESS
    check = AsyncMock(
        return_value=Serviceability(pincode="999999", valid=True, serviceable=False)
    )
    await c.receive("Flat 4B, Hill Road, Mumbai 999999", NOW, check)
    assert c.state == State.AWAITING_PINCODE and "pincode" not in c.fields


def test_a_city_counts_only_at_the_end():
    assert named_city("Flat 2, Pune Road, Satara 415001") is None
    assert named_city("Flat 2, Delhi Darbar Lane 400001") is None
