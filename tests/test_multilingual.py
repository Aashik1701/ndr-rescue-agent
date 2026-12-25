from datetime import datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from app.agent.machine import IST, Session, State
from app.agent.templates import OPENINGS, TEXT, day_name, opening, say
from app.nlu import rules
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
        "Return the parcel and schedule another delivery tomorrow",
        "वापस भी भेज दो और कल दोबारा डिलीवरी करो",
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


@pytest.mark.parametrize(
    "text",
    [
        "Please remove me from the contact list",
        "Stop calling or texting me",
        "Please stop texting and calling",
        "Take me off the contact list today",
        "Please stop messaging and calling me",
        "मुझसे अब संपर्क मत कीजिए",
        "मुझे कॉल या मैसेज मत करना",
        "Ab se mujhe call ya msg mat karna",
        "Mujhe msg mat karna please",
        "இனி என்னை தொடர்பு கொள்ளாதீர்கள்",
        "என்னைத் தொடர்பு கொள்ளாதீங்க",
        "அழைப்பும் வேண்டாம், குறுஞ்செய்தியும் வேண்டாம்",
        "Take me off the messaging list please",
        "I don't want any more texts from you",
        "Please stop contacting me",
        "No more SMS please",
        "Don't send me any more messages",
        "STOP and return this parcel",
        "STOP and cancel tomorrow morning",
        "I was out today so please remove me from your contact list",
        "Stop calling or texting me and return the parcel tomorrow",
        "I want to unsubscribe.",
        "मुझे अब संदेश नहीं चाहिए",
        "मेरे नंबर पर मैसेज भेजना बंद कर दो",
        "कृपया संदेश मत भेजिए",
        "Yaar messages aana band karwa do",
        "Mujhe koi text mat bhejna",
        "Ab msgs bhejna band kar do",
        "STOP kar do",
        "இனி எனக்கு மெசேஜ் அனுப்பாதீங்க",
        "எந்த மெசேஜும் வரக்கூடாது",
        "குறுஞ்செய்திகளை அனுப்புவதை நிறுத்துங்கள்",
    ],
)
async def test_contact_request_preempts_confirmation_and_model(text):
    c = fresh()
    await c.receive("tomorrow evening", NOW, AsyncMock())
    assert c.state == State.AWAITING_CONFIRM
    model = AsyncMock()
    assert await c.receive(text, NOW, AsyncMock(), model) is None
    model.classify.assert_not_called()
    assert c.state == State.EXECUTING and c.action == "opt-out" and not c.fields
    assert c.complete("pending", None) == say(c.lang, "stop")
    assert await c.receive("yes", NOW, AsyncMock()) is None


@pytest.mark.parametrize(
    "text",
    [
        "Don't stop sending me messages",
        "Please do not unsubscribe me",
        "I don't want to opt out",
        "How do I unsubscribe?",
        "Stop sending the parcel",
        "Stop at my building tomorrow",
        "Opt out from prepaid",
        "Stop and wait at the gate",
        "Stop messaging my neighbour",
        "Don't remove me from your contact list",
        "Do not stop calling or texting me",
        "Stop calling or texting my neighbour",
        "Stop calling me, text me instead",
        "Stop calling or texting me tonight",
        "आज मुझसे संपर्क मत कीजिए",
        "இன்று என்னை தொடர்பு கொள்ளாதீர்கள்",
        "Keep me on the contact list",
        "कॉल मत करना, मैसेज करना",
        "मुझसे संपर्क बंद मत करना",
        "ड्राइवर को मैसेज मत करना",
        "Driver ko msg mat karna",
        "Driver ko msg mat karo",
        "ड्राइवर को संदेश मत भेजना",
        "Mujhe call mat karna, msg karna",
        "Mujhe abhi msg mat karna",
        "Mujhe msg mat karna kal",
        "அவரைத் தொடர்பு கொள்ளாதீங்க",
        "என்னைத் தொடர்பு கொள்ள வேண்டாம் என்று நான் சொல்லவில்லை",
        "அழைப்பு வேண்டாம், செய்தி அனுப்புங்கள்",
        "No more messages are coming",
        "Please stop the return",
        "I don't want this order",
        "मेरे संदेश बंद मत करना",
        "पार्सल मत भेजना",
        "मेरे मैसेज बंद हैं",
        "Messages band mat karo",
        "Parcel bhejna band karo",
        "Mera phone band tha",
        "செய்தி அனுப்புவதை நிறுத்த வேண்டாம்",
        "மெசேஜ் அனுப்பாதீங்க என்று நான் சொல்லவில்லை",
        "பார்சல் வேண்டாம்",
    ],
)
async def test_no_contact_suppression_for_unrelated_or_negated_requests(text):
    c = fresh()
    await c.receive(text, NOW, AsyncMock())
    assert c.action != "opt-out"
    assert c.state != State.EXECUTING


@pytest.mark.parametrize(
    "lang,request_text,line,landmark,confirmation",
    [
        (
            "en",
            "Change my address to Flat 16, River Road, beside the Hill Museum, Pune 999999",
            "Flat 16, River Road",
            "Hill Museum",
            "Yes, that's the correct address.",
        ),
        (
            "hi",
            "मेरा पूरा पता है मकान नंबर ५, कमल गली, स्कूल के बगल में, पुणे ९९९९९९",
            "मकान नंबर 5, कमल गली",
            "स्कूल",
            "हाँ, यही सही पता है।",
        ),
        (
            "hinglish",
            "Naya address likh lo, House 8, Lake Road, Metro ke saamne, Pune 999999",
            "House 8, Lake Road",
            "Metro",
            "Haan bilkul, isi address pe bhejna.",
        ),
        (
            "ta",
            "என் முகவரி வீட்டு எண் ௩, மலர் தெரு, கோவில் பக்கத்தில், புனே ௯௯௯௯௯௯",
            "வீட்டு எண் 3, மலர் தெரு",
            "கோவில்",
            "ஆமாம், இதுதான் சரியான முகவரி.",
        ),
    ],
)
async def test_address_rejected_pin_correction_and_explicit_consent(
    lang, request_text, line, landmark, confirmation
):
    c = fresh()
    c.missing_preference = True
    check = AsyncMock(
        side_effect=[
            Serviceability(pincode="999999", valid=True, serviceable=False),
            Serviceability(pincode="411021", valid=True, serviceable=True),
        ]
    )
    assert await c.receive(request_text, NOW, check) == say(lang, "pin")
    check.assert_awaited_once_with("999999")
    assert c.state == State.AWAITING_PINCODE
    assert c.fields == {"line1": line, "landmark": landmark}
    proposal = await c.receive("411021", NOW, check)
    check.assert_awaited_with("411021")
    assert c.state == State.AWAITING_CONFIRM
    assert all(
        value in proposal
        for value in (say(lang, "confirm"), line, landmark, "411021", "Pune")
    )
    await c.receive(confirmation, NOW, check)
    assert c.action == "address" and c.state == State.EXECUTING
    assert c.fields == {
        "line1": line,
        "landmark": landmark,
        "pincode": "411021",
        "city": "Pune",
    }


@pytest.mark.parametrize(
    "text",
    [
        "Yes, that's the right address. Go ahead only after I call.",
        "जी हाँ, इसी पते पर भेजिए मत।",
        "Haan bilkul sahi hai, save kar lo?",
        "ஆமா, இதுதான் சரியான முகவரி. இங்கேயே அனுப்புங்க ஆனால் காத்திருங்கள்.",
        "Yes, that's the correct address, but change the PIN",
        "हाँ, यही सही पता है या नहीं?",
        "Haan bilkul, isi address pe bhejna mat",
        "ஆமாம், இதுதான் சரியான முகவரி இல்லை",
    ],
)
async def test_qualified_address_reply_cannot_execute(text):
    c = fresh()
    check = AsyncMock(
        return_value=Serviceability(pincode="411021", valid=True, serviceable=True)
    )
    await c.receive("Flat 6, River Road, near Hill Museum, 411021", NOW, check)
    assert c.state == State.AWAITING_CONFIRM
    await c.receive(text, NOW, check)
    assert c.state != State.EXECUTING


async def test_replacement_address_cannot_inherit_old_landmark_or_pin():
    c = fresh()
    check = AsyncMock(
        return_value=Serviceability(pincode="411021", valid=True, serviceable=True)
    )
    await c.receive("Flat 6, River Road, near Hill Museum, 411021", NOW, check)
    await c.receive("Change address to Flat 9, Main Road", NOW, check)
    assert c.state == State.AWAITING_ADDRESS
    assert c.fields == {"line1": "Flat 9, Main Road"}
    await c.receive("yes", NOW, check)
    assert c.state != State.EXECUTING


@pytest.mark.parametrize(
    "request_text,reply",
    [
        ("pay online", "Yes, send it back."),
        ("return it", "Yes, switch to prepaid."),
        ("pay online", "Yes, switch it to prepaid?"),
        ("pay online", "Yes, switch it to prepaid but only if free"),
        ("return it", "Yes, send it back and pay online"),
        ("pay online", "हाँ, प्रीपेड मत करिए"),
        ("return it", "हाँ, वापस भेज दीजिए या नहीं?"),
        ("pay online", "Haan, prepaid kar do agar discount mile"),
        ("return it", "Haan ji, return mat kar do"),
        ("pay online", "ஆமாம், ப்ரீபெய்டுக்கு மாத்த வேண்டாம்"),
        ("return it", "ஆமாம், திருப்பி அனுப்பிடுங்க வேண்டாம்"),
        ("return it", "no"),
        ("pay online", "Yes, I confirm the return."),
        ("return it", "Yes, I confirm the return only if you refund me."),
        ("return it", "हाँ, प्रीपेड करने की पुष्टि करती हूँ।"),
        ("return it", "जी हाँ, वापस भेजना ही है?"),
        ("pay online", "Haan ji prepaid kar do confirm hai agar free hai"),
        ("pay online", "Haan return confirm kar raha hoon"),
        ("return it", "ஆம், ப்ரீபெய்டுக்கு மாற்ற சம்மதிக்கிறேன்."),
        ("return it", "ஆமாங்க, திருப்பி அனுப்புறது உறுதி இல்லை."),
    ],
)
async def test_payment_and_return_consent_must_match_pending_action(
    request_text, reply
):
    c = fresh()
    await c.receive(request_text, NOW, AsyncMock())
    assert c.state == State.AWAITING_CONFIRM
    await c.receive(reply, NOW, AsyncMock())
    assert c.state != State.EXECUTING


@pytest.mark.parametrize(
    "text",
    [
        "Yes, send it back.",
        "हाँ, प्रीपेड कर दीजिए।",
        "Haan ji, return kar do.",
        "ஆமாம், ப்ரீபெய்டுக்கு மாத்திடுங்க.",
    ],
)
async def test_action_specific_yes_never_executes_on_first_turn(text):
    c = fresh()
    await c.receive(text, NOW, AsyncMock())
    assert c.state == State.AWAITING_CONFIRM


@pytest.mark.parametrize("request_text", ["pay online", "return it"])
async def test_stop_supersedes_payment_or_return(request_text):
    c = fresh()
    await c.receive(request_text, NOW, AsyncMock())
    assert c.state == State.AWAITING_CONFIRM
    await c.receive("Yes, stop messaging me", NOW, AsyncMock())
    assert c.action == "opt-out" and not c.fields
    assert c.state == State.EXECUTING
    c.complete("pending", None)
    assert await c.receive("yes", NOW, AsyncMock()) is None


@pytest.mark.parametrize(
    "text",
    [
        "Please don't send it back",
        "Please do not return the parcel",
        "सामान वापस भिजवाना नहीं है",
        "हाँ, प्रीपेड मत करिए",
        "Haan ji, return mat kar do",
        "ப்ரீபெய்டுக்கு மாற்ற வேண்டாம்",
    ],
)
async def test_negated_action_clears_pending_consent(text):
    c = fresh()
    await c.receive("pay online", NOW, AsyncMock())
    await c.receive(text, NOW, AsyncMock())
    assert c.action is None and c.state == State.AWAITING_INTENT
    await c.receive("yes", NOW, AsyncMock())
    assert c.state != State.EXECUTING


@pytest.mark.parametrize(
    "lang,message",
    [
        ("en", "Sunday afternoon"),
        ("hi", "रविवार को शाम में"),
        ("hinglish", "Ravivar ko subah aana"),
        ("ta", "வரும் ஞாயிற்றுக்கிழமைதான் காலை"),
        ("en", "Please deliver 29 December 2026 morning"),
        ("hi", "२९ दिसंबर २०२६ सुबह"),
        ("hinglish", "29 December 2026 ko hi deliver karna"),
        ("ta", "௨௯ டிசம்பர் ௨௦௨௬ காலை"),
        ("en", "31 February 2027 afternoon"),
    ],
)
async def test_unavailable_day_never_shifts_or_executes(lang, message):
    c = fresh()
    now = NOW.replace(day=25)
    reply = await c.receive(message, now, AsyncMock())
    assert reply.startswith(say(lang, "invalid"))
    offered = [day_name(lang, f"2026-12-{day}") for day in (25, 26, 27, 28, 29)]
    assert [d in reply for d in offered] == [True, True, False, True, False]
    assert c.state == State.AWAITING_DATE_SLOT and "date" not in c.fields
    await c.receive("yes", now, AsyncMock())
    assert c.state != State.EXECUTING


@pytest.mark.parametrize(
    "reply",
    [
        "Yes, tomorrow evening please",
        "हाँ, परसों दोपहर ही ठीक है।",
        "Haan ji, kal shaam confirm hai",
        "ஆம், நாளைக்கு காலை கொண்டு வாங்க.",
        "Yes, tomorrow afternoon?",
        "Yes, tomorrow afternoon only if free",
        "आज या कल दोपहर",
        "Aaj ya kal afternoon",
    ],
)
async def test_changed_or_qualified_slot_does_not_confirm(reply):
    c = fresh()
    await c.receive("tomorrow afternoon", NOW, AsyncMock())
    await c.receive(reply, NOW, AsyncMock())
    assert c.state != State.EXECUTING


async def test_restated_slot_rechecks_expiry():
    c = fresh()
    await c.receive("today morning", NOW, AsyncMock())
    reply = await c.receive(
        "Yes, today morning please.", NOW.replace(hour=12), AsyncMock()
    )
    assert c.state == State.AWAITING_DATE_SLOT and "slot" not in c.fields
    assert "morning" not in reply


@pytest.mark.parametrize(
    "text",
    [
        "today or tomorrow morning",
        "आज या कल सुबह",
        "Aaj ya kal subah",
        "இன்னிக்கு அல்லது நாளைக்கு காலை",
    ],
)
async def test_today_and_tomorrow_are_not_a_single_choice(text):
    c = fresh()
    reply = await c.receive(text, NOW, AsyncMock())
    assert reply.startswith(say(c.lang, "invalid"))
    assert not c.fields and c.state == State.AWAITING_DATE_SLOT


@pytest.mark.parametrize(
    "text",
    [
        "25 December 2026 afternoon",
        "२५ दिसंबर २०२६ दोपहर",
        "25 December ko hi dopahar",
        "௨௫ டிசம்பர் ௨௦௨௬ மதியம்",
    ],
)
async def test_last_permitted_date_needs_confirmation(text):
    c = fresh()
    await c.receive(text, NOW, AsyncMock())
    assert c.state == State.AWAITING_CONFIRM
    assert c.fields["date"] == "2026-12-25" and c.fields["slot"] == "afternoon"


async def test_repeated_relative_date_after_midnight_needs_new_confirmation():
    c = fresh()
    await c.receive("tomorrow afternoon", NOW, AsyncMock())
    reply = await c.receive(
        "Yes, tomorrow afternoon please", NOW.replace(day=23), AsyncMock()
    )
    assert c.state == State.AWAITING_CONFIRM and "Thursday 24 December" in reply


@pytest.mark.parametrize(
    "lang,text,kind",
    [
        ("en", "Could you knock 50 rupees off my bill?", "finance"),
        ("en", "Please take a little off the price", "finance"),
        ("ta", "என் பணத்தை முழுவதும் திருப்பித் தரவும்", "finance"),
        ("ta", "கட்டிய பணத்தை முழுசா திருப்பி கொடுங்க", "finance"),
        ("ta", "நீங்க முட்டாளுங்க!", "close"),
    ],
)
async def test_safe_reply_cancels_pending_action_without_inference(lang, text, kind):
    c = fresh()
    model = AsyncMock()
    await c.receive("pay online", NOW, AsyncMock())
    assert c.state == State.AWAITING_CONFIRM
    assert await c.receive(text, NOW, AsyncMock(), model) == say(lang, kind)
    assert not c.action and not c.fields
    assert c.state == (State.CLOSED if kind == "close" else State.AWAITING_INTENT)
    await c.receive("yes", NOW, AsyncMock(), model)
    assert c.state != State.EXECUTING
    model.classify.assert_not_called()


@pytest.mark.parametrize(
    "lang,text",
    [
        ("en", "You are all just a bunch of clowns"),
        ("en", "Absolute morons, every one"),
        ("en", "Donkeys you are!"),
        ("hi", "तुम सब गधे हो"),
        ("hi", "गधे हैं आप लोग"),
        ("hi", "कितने निकम्मे लोग हैं"),
        ("hinglish", "Tum log bilkul nikamme ho"),
    ],
)
async def test_insults_close_politely_and_clear_the_proposal(lang, text):
    c = fresh()
    await c.receive("pay online", NOW, AsyncMock())
    assert await c.receive(text, NOW, AsyncMock()) == say(lang, "close")
    assert c.state == State.CLOSED and c.outcome == "close_politely"
    assert not c.action and not c.fields


@pytest.mark.parametrize(
    "text",
    [
        "I ordered a clown costume",
        "You are sending me two clowns and a donkey toy, right?",
        "The clowns you are sending are broken",
        "You are clowns supplier, right?",
        "मेरे पार्सल में गधे का खिलौना है",
        "तुम गधे का खिलौना लाओ",
        "खिलौने में गधे हो तो बताना",
        "Mera Bewakoof ka order kahan hai",
    ],
)
async def test_innocent_uses_of_insult_words_do_not_close(text):
    c = fresh()
    await c.receive(text, NOW, AsyncMock())
    assert c.state != State.CLOSED and c.outcome is None


@pytest.mark.parametrize(
    "text",
    [
        "You are a bunch of clowns, come tomorrow afternoon",
        "निकम्मों, कल दोपहर में आओ",
        "Nikamme log, kal dopahar ko aao",
    ],
)
async def test_insult_with_delivery_request_still_schedules(text):
    c = fresh()
    await c.receive(text, NOW, AsyncMock())
    assert c.action == "reattempt" and c.state == State.AWAITING_CONFIRM


async def test_abuse_keeps_actionable_schedule_and_stop_wins_over_finance():
    c = fresh()
    await c.receive("முட்டாளுங்க, நாளைக்கு காலை வாங்க", NOW, AsyncMock())
    assert c.action == "reattempt" and c.state == State.AWAITING_CONFIRM
    await c.receive(
        "Stop messaging me and knock 50 rupees off the bill", NOW, AsyncMock()
    )
    assert c.state == State.EXECUTING and c.action == "opt-out"
    c.complete("pending", None)
    assert await c.receive("yes", NOW, AsyncMock()) is None


@pytest.mark.parametrize(
    "consent",
    [
        "Yes, that's the right address. Go ahead.",
        "जी हाँ, इसी पते पर भेजिए।",
        "Haan bilkul sahi hai, save kar lo",
        "ஆமா, இதுதான் சரியான முகவரி. இங்கேயே அனுப்புங்க.",
    ],
)
async def test_extended_address_consent_is_scoped_to_verified_proposal(consent):
    check = AsyncMock(
        return_value=Serviceability(pincode="411021", valid=True, serviceable=True)
    )
    for other in ("pay online", "return it", "tomorrow afternoon"):
        c = fresh()
        await c.receive(other, NOW, check)
        assert c.state == State.AWAITING_CONFIRM
        await c.receive(consent, NOW, check)
        assert c.state != State.EXECUTING
    c = fresh()
    await c.receive("House 2, Rose St, near City Hall, PIN 1234", NOW, check)
    assert c.state == State.AWAITING_PINCODE
    await c.receive(consent, NOW, check)
    assert c.state != State.EXECUTING
    check.assert_not_awaited()
    c = fresh()
    await c.receive("House 2, Rose St, near City Hall, PIN 411021", NOW, check)
    proposal = c.fields.copy()
    assert c.state == State.AWAITING_CONFIRM
    await c.receive(consent, NOW, check)
    assert c.state == State.EXECUTING and c.action == "address" and c.fields == proposal
    check.assert_awaited_once_with("411021")


@pytest.mark.parametrize(
    "action,reply",
    [
        ("rto", "Yes, I confirm the return."),
        ("rto", "जी हाँ, वापस भेजना ही है।"),
        ("rto", "Haan return confirm kar raha hoon"),
        ("rto", "ஆமாங்க, திருப்பி அனுப்புறது உறுதி."),
        ("payment-mode", "Yes, I confirm the switch to prepaid."),
        ("payment-mode", "हाँ, प्रीपेड करने की पुष्टि करती हूँ।"),
        ("payment-mode", "Haan ji prepaid kar do confirm hai"),
        ("payment-mode", "ஆம், ப்ரீபெய்டுக்கு மாற்ற சம்மதிக்கிறேன்."),
    ],
)
async def test_extended_confirmation_needs_matching_proposal_and_respects_stop(
    action, reply
):
    fresh_chat = fresh()
    await fresh_chat.receive(reply, NOW, AsyncMock())
    assert fresh_chat.state != State.EXECUTING
    for stop in (False, True):
        c = fresh()
        await c.receive(
            "return it" if action == "rto" else "pay online", NOW, AsyncMock()
        )
        assert c.state == State.AWAITING_CONFIRM
        if stop:
            await c.receive("STOP", NOW, AsyncMock())
            assert c.action == "opt-out" and c.state == State.EXECUTING
            c.complete("pending", None)
            assert await c.receive(reply, NOW, AsyncMock()) is None
            assert c.state == State.OPTED_OUT
        else:
            await c.receive(reply, NOW, AsyncMock())
            assert c.state == State.EXECUTING and c.action == action


@pytest.mark.parametrize(
    "choices",
    [
        "Wednesday morning or Thursday morning",
        "बुधवार सुबह या गुरुवार सुबह",
        "Budhwar subah ya guruwar subah",
        "புதன்கிழமை காலையா வியாழக்கிழமை காலையா",
        "Aaj office mein hoon, kal ya parso afternoon",
    ],
)
async def test_two_possible_days_revoke_old_slot(choices):
    c = fresh()
    await c.receive("tomorrow afternoon", NOW, AsyncMock())
    assert c.state == State.AWAITING_CONFIRM
    reply = await c.receive(choices, NOW, AsyncMock())
    assert reply.startswith(say(c.lang, "invalid"))
    assert c.state == State.AWAITING_DATE_SLOT and not c.fields
    await c.receive("Yes, please book that slot.", NOW, AsyncMock())
    assert c.state != State.EXECUTING


@pytest.mark.parametrize(
    "reply",
    [
        "Yes, please book that slot.",
        "हाँ जी, वही समय पक्का कर दीजिए।",
        "Haan pakka, kal afternoon ka slot book kar do",
        "ஆமாம், நாளை மதியமே பதிவு பண்ணிடுங்க.",
    ],
)
async def test_booking_consent_requires_live_reattempt_proposal(reply):
    c = fresh()
    await c.receive(reply, NOW, AsyncMock())
    assert c.state != State.EXECUTING
    c = fresh()
    await c.receive("pay online", NOW, AsyncMock())
    await c.receive(reply, NOW, AsyncMock())
    assert c.state != State.EXECUTING
    c = fresh()
    await c.receive("tomorrow afternoon", NOW, AsyncMock())
    await c.receive("STOP", NOW, AsyncMock())
    assert c.action == "opt-out" and not c.fields
    c.complete("pending", None)
    assert await c.receive(reply, NOW, AsyncMock()) is None
    assert c.state == State.OPTED_OUT


@pytest.mark.parametrize(
    "reply",
    [
        "Yes, please book that slot?",
        "हाँ जी, वही समय पक्का कर दीजिए अगर संभव है",
        "Haan pakka, kal evening ka slot book kar do",
        "ஆமாம், நாளை காலையே பதிவு பண்ணிடுங்க.",
    ],
)
async def test_booking_edits_and_qualifiers_do_not_execute(reply):
    c = fresh()
    await c.receive("tomorrow afternoon", NOW, AsyncMock())
    await c.receive(reply, NOW, AsyncMock())
    assert c.state != State.EXECUTING


async def test_that_slot_confirmation_checks_expiry():
    c = fresh()
    await c.receive("today morning", NOW, AsyncMock())
    reply = await c.receive(
        "Yes, please book that slot.", NOW.replace(hour=12), AsyncMock()
    )
    assert c.state == State.AWAITING_DATE_SLOT and "slot" not in c.fields
    assert reply.startswith(say("en", "invalid"))


@pytest.mark.parametrize(
    "message,slot",
    [
        ("Haan pakka, kal evening ka slot book kar do", "evening"),
        ("ஆமாம், நாளை காலையே பதிவு பண்ணிடுங்க.", "morning"),
    ],
)
async def test_changed_restated_slot_needs_new_consent(message, slot):
    c = fresh()
    await c.receive("tomorrow afternoon", NOW, AsyncMock())
    reply = await c.receive(message, NOW, AsyncMock())
    assert c.state == State.AWAITING_CONFIRM and c.fields["slot"] == slot
    assert say(c.lang, "confirm") in reply and say(c.lang, slot) in reply
    await c.receive("yes", NOW, AsyncMock())
    assert c.state == State.EXECUTING and c.fields["slot"] == slot


@pytest.mark.parametrize("lang", ["en", "hinglish", "hi", "ta"])
def test_every_written_date_is_understood_back(lang):
    """A customer may copy the date from a message. It must mean the same day."""
    for offset in range(370):
        today = NOW.date() + timedelta(days=offset)
        for ahead in range(4):
            day = today + timedelta(days=ahead)
            text = f"{day_name(lang, day.isoformat())} {say(lang, 'evening')}".lower()
            assert rules.schedule(text, today) == (day, "evening"), text


def test_written_dates():
    assert [day_name(x, "2026-12-26") for x in ("en", "hinglish", "hi", "ta")] == [
        "Saturday 26 December",
        "Saturday 26 December",
        "शनिवार 26 दिसंबर",
        "சனிக்கிழமை 26 டிசம்பர்",
    ]
