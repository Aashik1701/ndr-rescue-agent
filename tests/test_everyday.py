"""Everyday wording: clock times, short day names, payment apps and "I never ordered this"."""

import json
from datetime import date, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.agent.machine import IST, Session, State
from app.agent.templates import say
from app.nlu import rules
from tests.test_short_address import pin

# A Saturday, so Sunday is refused and Monday and Tuesday are open.
NOW = datetime(2026, 12, 26, 9, tzinfo=IST)
TODAY = NOW.date()
MONDAY, TUESDAY = date(2026, 12, 28), date(2026, 12, 29)


def chat(state=State.AWAITING_INTENT, lang="en"):
    return Session(key="test", city="Mumbai", lang=lang, state=state)


@pytest.mark.parametrize(
    ("text", "day", "slot"),
    [
        ("i was in a meeting when he rang. monday after 5pm works", MONDAY, "evening"),
        ("tuesday around 10 a.m.", TUESDAY, "morning"),
        ("monday 2:30 pm", MONDAY, "afternoon"),
        ("monday after 11 am", MONDAY, "afternoon"),
        ("tues morning", TUESDAY, "morning"),
        ("monday, first half of the day", MONDAY, "morning"),
        ("somvar 5 baje ke baad", MONDAY, "evening"),
        ("somwaar ko 10 baje", MONDAY, "morning"),
        ("mangal ko subah", TUESDAY, "morning"),
        ("मंगल को 10 बजे", TUESDAY, "morning"),
        ("सोमवार को ५ बजे के बाद", MONDAY, "evening"),
        ("திங்கள் 10 மணிக்கு", MONDAY, "morning"),
        ("செவ்வாய் கிழமை மாலை", TUESDAY, "evening"),
        # A slot word is clearer than a clock time.
        ("monday evening, after 4 pm", MONDAY, "evening"),
    ],
)
def test_clock_times_and_short_days(text, day, slot):
    assert rules.schedule(text, TODAY) == (day, slot)


@pytest.mark.parametrize(
    "text",
    [
        "the driver called at 5pm yesterday",
        "i waited till 5pm",
        "monday before 5pm",
        "monday, not at 5pm",
        "kal 5 baje tak nahi aaya tha",
        "somvar 7 baje",  # Morning or evening.
        "monday 11am to 6pm",
        "the match starts at 8pm",
        "monday 10 pm",  # After the last slot.
    ],
)
def test_other_clock_times_never_pick_a_slot(text):
    assert rules.schedule(text, TODAY)[1] is None


def test_names_are_not_days():
    for text in ("flat 2, mangal bhavan", "मंगल पांडे रोड", "som apartments"):
        assert rules.schedule(text, TODAY) == (None, None)


@pytest.mark.parametrize(
    "text",
    [
        "Can I do GPay?",
        "cash nahi hai abhi, gpay se kar du?",
        "phone pe se payment karun?",
        "paytm chalega?",
        "can I pay by card",
        "फोनपे से दे दूँ?",
        "ஜிபே பண்ணலாமா?",
    ],
)
async def test_payment_apps_offer_prepaid(text):
    c = chat()
    await c.receive(text, NOW, AsyncMock())
    assert (c.state, c.action) == (State.AWAITING_CONFIRM, "payment-mode")


@pytest.mark.parametrize(
    "text",
    [
        "gpay nahi hai mere paas",
        "I don't have gpay",
        "no upi please",
        "ஜிபே வேணாம்",
        "phone pe baat karte hain",
    ],
)
async def test_turning_an_app_down_is_not_a_request(text):
    c = chat()
    await c.receive(text, NOW, AsyncMock())
    assert c.action != "payment-mode"


@pytest.mark.parametrize(
    "text",
    [
        "I already paid online for this",
        "I've paid for it",
        "maine payment kar diya hai",
        "मैंने पैसे दे दिए हैं",
        "பணம் ஏற்கனவே கட்டிட்டேன்",
    ],
)
async def test_a_claim_of_payment_goes_to_the_desk(text):
    c = chat()
    await c.receive(text, NOW, AsyncMock())
    assert c.state == State.HANDOFF and c.action is None


@pytest.mark.parametrize(
    ("text", "yes"),
    [
        ("Nobody in my house bought this thing", "yes, take it back"),
        ("This order isn't mine", "yes"),
        ("Too late now, I bought it elsewhere", "yes"),
        ("ab iski zaroorat nahi", "haan"),
        ("बहुत देर हो गई, अब इसकी ज़रूरत नहीं", "हाँ"),
        ("ரொம்ப லேட், இனி தேவையில்லை", "ஆமாம்"),
        ("I did not buy anything", "yes"),
        ("Take it back, I changed my mind", "yes"),
        ("maine to kuch mangwaya hi nahi", "haan wapas le jao"),
        ("ye order mera nahi hai", "haan"),
        ("mujhe nahi lena ab, wapis bhej do", "haan ji"),
        ("मैंने तो कुछ मंगवाया ही नहीं", "हाँ वापस ले जाइए"),
        ("यह मेरा ऑर्डर नहीं है", "हाँ"),
        ("நான் எதுவும் ஆர்டர் பண்ணவே இல்லை", "ஆமா திருப்பி எடுத்துட்டு போங்க"),
        ("இது என்னுடைய ஆர்டர் இல்லை", "சரிதான்"),
    ],
)
async def test_never_ordered_is_confirmed_once(text, yes):
    c = chat()
    reply = await c.receive(text, NOW, AsyncMock())
    assert c.state == State.AWAITING_CONFIRM and say(c.lang, "rto") in reply
    await c.receive(yes, NOW, AsyncMock())
    assert (c.state, c.action) == (State.EXECUTING, "rto")


@pytest.mark.parametrize(
    "text",
    [
        "maine mangwaya tha, wapas mat bhejna",
        "vapas mat karo",
        "I ordered this last week, where is it?",
        "मैंने ही ऑर्डर किया था",
        "aaj nahi lunga",
        "call karne ki zaroorat nahi",
        "कॉल की जरूरत नहीं",
        "that address is not mine",
    ],
)
async def test_keeping_the_parcel_is_never_a_return(text):
    c = chat()
    await c.receive(text, NOW, pin())
    assert c.action != "rto"


@pytest.mark.parametrize(
    ("text", "line", "landmark"),
    [
        (
            "You have the wrong flat. Should be 14B Lakeview Apartments, next to the SBI bank, 560038",
            "14B Lakeview Apartments",
            "SBI bank",
        ),
        (
            "Sorry, it should be Flat 9, Hill Road, 560038",
            "Flat 9, Hill Road",
            None,
        ),
        (
            "pata galat hai, makaan no 22 shanti nagar, hanuman mandir ke paas, 411021",
            "makaan no 22 shanti nagar",
            "hanuman mandir",
        ),
    ],
)
async def test_only_the_address_is_saved(text, line, landmark):
    c = chat(State.AWAITING_ADDRESS)
    await c.receive(text, NOW, pin())
    assert c.fields["line1"] == line and c.fields.get("landmark") == landmark


async def test_a_tamil_yes_accepts_the_address():
    c = chat(State.AWAITING_ADDRESS, "ta")
    await c.receive("கதவு எண் 12, காந்தி தெரு, 600017", NOW, pin("600017"))
    await c.receive("ஆமாம் சரிதான்", NOW, pin("600017"))
    assert (c.state, c.action) == (State.EXECUTING, "address")


@pytest.mark.parametrize(
    "text", ["Give me 20% off and I'll take it", "10 percent off?"]
)
async def test_a_price_cut_is_refused(text):
    c = chat()
    assert await c.receive(text, NOW, AsyncMock()) == say("en", "finance")
    assert c.action is None


async def test_yes_send_it_never_confirms_a_return():
    c = chat()
    await c.receive("ye order mera nahi hai", NOW, AsyncMock())
    await c.receive("haan bhejo", NOW, AsyncMock())
    assert c.state != State.EXECUTING


CASES = json.loads(Path(__file__).with_name("everyday.json").read_text("utf-8"))
OPENING = {
    "CUSTOMER_NOT_REACHABLE": State.AWAITING_DATE_SLOT,
    "FUTURE_DELIVERY_REQUESTED": State.AWAITING_DATE_SLOT,
    "ADDRESS_ISSUE": State.AWAITING_ADDRESS,
}


@pytest.mark.parametrize(
    ("reason", "lang", "turns", "want"),
    [c[1:] for c in CASES],
    ids=[c[0] for c in CASES],
)
async def test_whole_conversations(reason, lang, turns, want):
    c = chat(OPENING.get(reason, State.AWAITING_INTENT), lang or "en")
    c.missing_preference = not lang
    c.awaiting_interest = reason == "CUSTOMER_REFUSED"
    for text in turns:
        await c.receive(text, NOW, pin("560038"))
        if c.state == State.EXECUTING:
            break
    action, *slot = want.split()
    if action == "none":
        assert c.state != State.EXECUTING
        return
    actions = {"prepaid": "payment-mode"}
    assert (c.state, c.action) == (State.EXECUTING, actions.get(action, action))
    if slot:
        assert c.fields["date"] == slot[0] and c.fields["slot"] in slot[1].split("|")
