"""The city follows the PIN code, and people write addresses in many orders."""

from unittest.mock import AsyncMock

import pytest

from app.agent.machine import State
from app.nlu.rules import _CITY_PINS, address_parts, city_for, named_city
from app.tms.contracts import Serviceability
from tests.test_multilingual import NOW, fresh


def pin(code, city=None):
    return AsyncMock(
        return_value=Serviceability(
            pincode=code, valid=True, serviceable=True, city=city
        )
    )


@pytest.mark.parametrize(
    ("code", "names", "city"),
    [
        ("560038", ("Mumbai",), "Bengaluru"),
        ("560038", ("Mumbai", "Chennai"), "Bengaluru"),
        ("500003", ("Secunderabad", "Mumbai"), "Secunderabad"),
        ("110016", (None, "New Delhi"), "New Delhi"),
        # Not in the list, but near the city on the order.
        ("226201", (None, "Lucknow"), "Lucknow"),
        ("421302", ("Bhiwandi", "Pune"), "Bhiwandi"),
        # Far from it. Nobody told us the city, so do not guess.
        ("226201", (None, "Bengaluru"), None),
    ],
)
def test_the_city_for_a_pin(code, names, city):
    assert city_for(code, *names) == city


def test_no_two_cities_claim_the_same_pins_by_accident():
    same = {"Delhi", "New Delhi", "Noida", "Greater Noida", "Gurugram", "Gurgaon"}
    same |= {"Bengaluru", "Bangalore", "Mysuru", "Mysore", "Tiruchirappalli", "Trichy"}
    same |= {"Hyderabad", "Secunderabad"}
    found = [p for c, starts in _CITY_PINS.items() if c not in same for p in starts]
    assert len(found) == len(set(found)) and all(len(p) == 4 for p in found)


async def test_the_card_never_shows_the_old_city_with_a_new_pin():
    c = fresh()
    c.city, c.state = "Mumbai", State.AWAITING_ADDRESS
    reply = await c.receive("Flat 302, Lake Road, 560038", NOW, pin("560038"))
    assert reply.endswith("Flat 302, Lake Road, Bengaluru, 560038?")
    # A corrected PIN moves the city too.
    reply = await c.receive("Sorry, the pincode is 400058", NOW, pin("400058"))
    assert reply.endswith("Flat 302, Lake Road, Mumbai, 400058?")


async def test_an_unknown_city_goes_to_a_person():
    c = fresh()
    c.city, c.state = "Bengaluru", State.AWAITING_ADDRESS
    await c.receive("House 21, Rampur Road, 226201", NOW, pin("226201"))
    assert c.state == State.HANDOFF
    # The TMS answer wins whenever it gives one.
    c = fresh()
    c.city, c.state = "Bengaluru", State.AWAITING_ADDRESS
    reply = await c.receive(
        "House 21, Rampur Road, 226201", NOW, pin("226201", "Rampur")
    )
    assert "Rampur, 226201?" in reply and c.state == State.AWAITING_CONFIRM


@pytest.mark.parametrize(
    ("raw", "line", "landmark"),
    [
        ("पिन कोड 560038, मकान 45, गांधी नगर", "मकान 45, गांधी नगर", None),
        ("पिन 560038 है और मकान 45, गांधी नगर", "मकान 45, गांधी नगर", None),
        ("560038, ghar 45, gandhi nagar", "ghar 45, gandhi nagar", None),
        ("560038 - 45 Gandhi Nagar", "45 Gandhi Nagar", None),
        ("ब्लॉक सी, 45, गांधी नगर, 560 038", "ब्लॉक सी, 45, गांधी नगर", None),
        ("४५ गांधी नगर, ५६००३८", "45 गांधी नगर", None),
        ("मकान नंबर पैंतालीस, गांधी नगर, 560038", "मकान नंबर पैंतालीस, गांधी नगर", None),
        ("शिव मंदिर के पास, गांधी चौक, 560038", "गांधी चौक", "शिव मंदिर"),
        (
            "एसबीआई बैंक के सामने, मकान 45, गांधी नगर, 560038",
            "मकान 45, गांधी नगर",
            "एसबीआई बैंक",
        ),
        ("शांति अपार्टमेंट, फ्लैट नंबर 302, 560038", "शांति अपार्टमेंट, फ्लैट नंबर 302", None),
        ("मकान नं. 45, गांधी नगर, पिन- 560038", "मकान नं. 45, गांधी नगर", None),
        ("जी हाँ, नया पता है प्लॉट 9, अशोक विहार, 560038", "प्लॉट 9, अशोक विहार", None),
        ("मकान 45, गांधी नगर है, पिन कोड है 560038", "मकान 45, गांधी नगर", None),
        ("முகவரி: 45, காந்தி நகர், 560 038", "45, காந்தி நகர்", None),
    ],
)
def test_many_ways_to_write_an_address(raw, line, landmark):
    want = {"pincode": "560038", "line1": line}
    assert address_parts(raw) == want | ({"landmark": landmark} if landmark else {})


@pytest.mark.parametrize(
    "raw",
    [
        "560038 hai, kal 5 baje aana",
        "560038. मेरा नंबर 9876543210 है",
        "मकान नंबर नहीं है, 560038",
        "House number is wrong, 560038",
    ],
)
def test_other_words_beside_a_pin_are_not_a_street(raw):
    assert address_parts(raw) == {"pincode": "560038"}


async def test_the_same_question_is_not_asked_forever():
    c = fresh()
    c.state, check = State.AWAITING_ADDRESS, pin("560038")
    first = await c.receive("My address is wrong", NOW, check)
    assert await c.receive("The address is near", NOW, check) == first
    await c.receive("The address is wrong", NOW, check)
    assert c.state == State.HANDOFF
    # Each new detail counts as progress.
    c = fresh()
    c.state = State.AWAITING_ADDRESS
    await c.receive("My address is wrong", NOW, check)
    await c.receive("My address is wrong", NOW, check)
    await c.receive("Flat 302, Lake Road", NOW, check)
    await c.receive("560038", NOW, check)
    assert c.state == State.AWAITING_CONFIRM


async def test_one_unclear_word_after_the_question_does_not_need_a_person():
    c = fresh()
    c.state, check = State.AWAITING_ADDRESS, pin("560038")
    await c.receive("The address is correct, your driver is lazy", NOW, check)
    await c.receive("ok", NOW, check)
    assert c.state == State.AWAITING_ADDRESS


@pytest.mark.parametrize(
    ("text", "line", "city"),
    [
        (
            "फ्लैट 302, सेक्टर 12, द्वारका, नई दिल्ली, मेट्रो स्टेशन के पास, 110075",
            "फ्लैट 302, सेक्टर 12, द्वारका",
            "New Delhi",
        ),
        (
            "Flat 5, MG Road, Pune, opposite the temple, 412105",
            "Flat 5, MG Road",
            "Pune",
        ),
        ("फ्लैट 302, लेक रोड, एसबीआई एटीएम के पास, 560038", "फ्लैट 302, लेक रोड", None),
    ],
)
def test_a_city_before_the_landmark_is_not_part_of_the_street(text, line, city):
    assert address_parts(text)["line1"] == line
    assert named_city(text) == city
