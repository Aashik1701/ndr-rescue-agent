from datetime import datetime
from unittest.mock import AsyncMock

import pytest

from app.agent.machine import IST, Session, State
from app.agent.templates import OPENINGS, TEXT, opening, say
from app.tms.contracts import Serviceability

NOW = datetime(2026, 12, 22, 10, tzinfo=IST)


def fresh():
    return Session(key="test", city="Pune", lang="en", state=State.AWAITING_DATE_SLOT)


@pytest.mark.parametrize(
    ("phrase", "lang", "day", "slot", "yes"),
    [
        ("कल सुबह आना", "hi", 23, "morning", "जी हाँ"),
        ("परसों दोपहर", "hi", 24, "afternoon", "हाँ, सही है"),
        ("कल शाम भेजो", "hi", 23, "evening", "ठीक है"),
        ("நாளை காலை", "ta", 23, "morning", "ஆம்"),
        ("நாளை மறுநாள் மதியம்", "ta", 24, "afternoon", "ஆம், சரி"),
        ("நாளை மறுநாள் மாலை", "ta", 24, "evening", "சரி"),
    ],
)
async def test_delivery_and_consent(phrase, lang, day, slot, yes):
    c = fresh()
    reply = await c.receive(phrase, NOW, AsyncMock())
    assert c.lang == lang
    assert c.fields["date"] == f"2026-12-{day}"
    assert c.fields["slot"] == slot
    assert say(lang, "confirm") in reply
    assert c.state == State.AWAITING_CONFIRM
    await c.receive(yes, NOW, AsyncMock())
    assert c.state == State.EXECUTING
    assert c.complete("confirmed", None) == say(lang, "done")


@pytest.mark.parametrize(
    "lang,phrase,line,landmark",
    [
        (
            "hi",
            "पता गलत है। मकान 7, फूल गली, बैंक के पास, पिनकोड ४११०२१",
            "मकान 7, फूल गली",
            "बैंक",
        ),
        (
            "ta",
            "முகவரி தவறு. வீடு 8, காந்தி தெரு, பள்ளி அருகில், பின்கோடு 411021",
            "வீடு 8, காந்தி தெரு",
            "பள்ளி",
        ),
    ],
)
async def test_address_in_script(lang, phrase, line, landmark):
    c = fresh()
    check = AsyncMock(
        return_value=Serviceability(pincode="411021", valid=True, serviceable=True)
    )
    model = AsyncMock()
    await c.receive(phrase, NOW, check, model)
    model.classify.assert_not_awaited()
    assert c.lang == lang and c.state == State.AWAITING_CONFIRM
    assert c.fields == {
        "line1": line,
        "landmark": landmark,
        "pincode": "411021",
        "city": "Pune",
    }


@pytest.mark.parametrize("lang,low,high", [("hi", "ऀ", "ॿ"), ("ta", "஀", "௿")])
def test_every_message_uses_requested_script(lang, low, high):
    messages = [say(lang, k) for k in TEXT] + [
        opening(k, "Test", lang) for k in OPENINGS
    ]
    for message in messages:
        assert any(low <= ch <= high for ch in message)


@pytest.mark.parametrize("phrase", ["कल शाम", "நாளை மறுநாள் மாலை"])
async def test_reminder_cancelled_and_no_sunday(phrase):
    c = fresh()
    await c.receive(phrase, NOW.replace(day=26 if "कल" in phrase else 25), AsyncMock())
    assert "date" not in c.fields
    assert c.on_silence() is None


def test_no_reply_state_advances_only_once():
    c = fresh()
    assert c.on_silence() == say("en", "reminder")
    assert c.on_silence() is None
    assert c.state == State.HANDOFF and c.outcome == "no_reply"
    assert c.on_silence() is None


@pytest.mark.parametrize(
    "message,action",
    [
        ("संदेश बंद करो", "opt-out"),
        ("இனி செய்தி அனுப்பாதீர்கள்", "opt-out"),
        ("मुझे ऑनलाइन देना है", "payment-mode"),
        ("ஆன்லைனில் கட்டுகிறேன்", "payment-mode"),
        ("मेरा ऑर्डर रद्द करें", "rto"),
        ("ஆர்டர் வேண்டாம்", "rto"),
    ],
)
async def test_multilingual_actions(message, action):
    c = fresh()
    await c.receive(message, NOW, AsyncMock())
    assert c.action == action
    assert c.state == (
        State.EXECUTING if action == "opt-out" else State.AWAITING_CONFIRM
    )


@pytest.mark.parametrize(
    "message",
    ["रद्द मत करना", "திருப்பி அனுப்பாதீர்கள்", "मुझे छूट चाहिए", "இலவச டெலிவரி வேண்டும்"],
)
async def test_negation_or_offer_never_authorizes(message):
    c = fresh()
    await c.receive(message, NOW, AsyncMock())
    assert not c.action and c.state != State.EXECUTING


@pytest.mark.parametrize("lang", ["en", "hi", "ta", "hinglish"])
async def test_stop_and_silence_respect_preference(lang):
    c = fresh()
    c.lang = lang
    assert c.on_silence() == say(lang, "reminder")
    await c.receive("STOP", NOW, AsyncMock())
    assert c.complete("confirmed", None) == say(lang, "stop")


@pytest.mark.parametrize("lang", ["en", "hi", "hinglish", "ta"])
async def test_no_signal_uses_configured_fallback_after_reload(lang):
    c = fresh()
    c.missing_preference = True
    policy = c.policy.model_copy(update={"no_signal_language": lang})
    saved = c.model_dump_json()

    # Intake and conversation workers reapply the current brand policy on load.
    silent = Session.model_validate_json(saved)
    silent.restrict(policy)
    assert silent.on_silence() == say(lang, "reminder")
    assert silent.on_silence() is None
    assert silent.state == State.HANDOFF

    stopped = Session.model_validate_json(saved)
    stopped.restrict(policy)
    await stopped.receive("STOP", NOW, AsyncMock())
    assert stopped.action == "opt-out"
    assert stopped.complete("confirmed", None) == say(lang, "stop")
    assert stopped.on_silence() is None


@pytest.mark.parametrize(
    ("message", "lang"),
    [
        ("Please stop", "en"),
        ("STOP बंद करो", "hi"),
        ("stop bhejna band karo", "hinglish"),
        ("STOP வேண்டாம்", "ta"),
    ],
)
async def test_stop_language_signal_overrides_fallback(message, lang):
    c = fresh()
    c.missing_preference = True
    fallback = "ta" if lang != "ta" else "en"
    c.restrict(c.policy.model_copy(update={"no_signal_language": fallback}))
    await c.receive(message, NOW, AsyncMock())
    assert c.action == "opt-out"
    assert c.complete("confirmed", None) == say(lang, "stop")


async def test_missing_preference_fallback():
    c = fresh()
    c.missing_preference = True
    assert c.on_silence() == say("hinglish", "reminder")
    await c.receive("Please stop sending messages", NOW, AsyncMock())
    assert c.lang == "en"
    c = fresh()
    c.missing_preference = True
    c.restrict(c.policy.model_copy(update={"languages": ("ta",)}))
    assert c.on_silence() == say("ta", "reminder")


@pytest.mark.parametrize(
    "text",
    [
        "Cancel or reschedule",
        "cancel ya online payment karo",
        "रद्द या ऑनलाइन",
        "ரத்து அல்லது ஆன்லைனில்",
    ],
)
async def test_conflicting_request_clears_pending_confirmation(text):
    c = fresh()
    await c.receive("tomorrow evening", NOW, AsyncMock())
    assert c.state == State.AWAITING_CONFIRM
    await c.receive(text, NOW, AsyncMock())
    assert c.state == State.AWAITING_INTENT and c.action is None
    await c.receive("yes", NOW, AsyncMock())
    assert c.state != State.EXECUTING
