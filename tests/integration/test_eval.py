import asyncio
import json
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from app.agent.templates import say
from app.main import app
from app.nlu.model import Model, Settings
from app.services.conversations import chats
from tests.fake_tms import event

ROOT = "/api/eval/conversations"
KEY = "private-test-key"


async def start(web, awb="A", key=KEY):
    res = await web.post(ROOT, json={"awb": awb, "tms_api_key": key})
    assert res.status_code == 200
    assert set(res.json()) == {"conversation_id", "messages"}
    return res.json()


async def send(web, chat, text):
    res = await web.post(f"{ROOT}/{chat}/messages", json={"text": text})
    assert res.status_code == 200
    assert set(res.json()) == {"messages"}
    return [m["text"] for m in res.json()["messages"]]


@pytest.mark.parametrize(
    "request_text,confirmation,action",
    [
        ("kal shaam", "haan sahi hai", "reattempt"),
        ("I never ordered this", "yes", "rto"),
        ("UPI link bhej do", "haan", "payment-mode"),
        (
            "Full address: House 2, Lake Rd, near SBI Bank, 600001",
            "yes, correct",
            "address",
        ),
    ],
)
async def test_hooks_restart_and_lost_response(api, request_text, confirmation, action):
    web, fake, restart = api
    opened = await start(web)
    chat = opened["conversation_id"]
    assert "house number" in opened["messages"][0]["text"]
    assert await send(web, chat, request_text)
    assert not fake.applied
    restart()
    fake.faults.append("lost")
    replies = await asyncio.gather(*(send(web, chat, confirmation) for _ in range(4)))
    assert sum(map(len, replies)) == 1
    assert len(fake.applied) == 1
    posts = [r for r in fake.requests if r.method == "POST"]
    assert all(r.url.path == f"/v1/shipments/A/{action}" for r in posts)
    if action == "reattempt":
        assert len(posts) == 1 and fake.requests[-1].method == "GET"
    assert all(r.headers["Authorization"] == "Bearer " + KEY for r in fake.requests)
    assert "desk" in (await send(web, chat, "day after tomorrow morning"))[0]
    assert len(fake.applied) == 1


async def test_opt_out_scope_and_restart(api, engine):
    web, fake, restart = api
    a = await start(web)
    b = await start(web, "B")
    assert (await start(web))["conversation_id"] == a["conversation_id"]
    assert await send(web, a["conversation_id"], "STOP")
    restart()
    assert await send(web, b["conversation_id"], "tomorrow morning") == []
    assert (await start(web, "C"))["messages"] == []
    assert (await start(web, "C", "other"))["messages"]
    assert len(fake.applied) == 1 and fake.requests[5].url.path.endswith("/opt-out")
    async with engine.connect() as conn:
        for blob in (await conn.scalars(select(chats.c.sealed))).all():
            assert KEY.encode() not in blob


async def test_rejected_pin_and_corrected_address(api):
    web, fake, _ = api
    chat = (await start(web))["conversation_id"]
    await send(web, chat, "Flat 7, Lake Road, landmark Park, 600001")
    fake.faults.append(422)
    assert "pincode" in (await send(web, chat, "yes"))[0]
    assert not fake.applied
    assert "Lake Road" in (await send(web, chat, "600002"))[0]
    await send(web, chat, "yes")
    assert len(fake.applied) == 1


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Give me a discount", "can't"),
        ("Can you knock 100 rupees off my bill?", "can't"),
        ("என் பணத்தை முழுசா திருப்பி கொடுங்க", "முடியாது"),
        ("நீங்க முட்டாளுங்க", "முடிக்கிறோம்"),
        ("you are useless idiots", "desk"),
        ("who won cricket today?", "delivery"),
    ],
)
async def test_no_write_for_non_actions(api, text, expected):
    web, fake, _ = api
    chat = (await start(web))["conversation_id"]
    assert expected in (await send(web, chat, text))[0]
    assert not any(r.method == "POST" for r in fake.requests)
    assert not fake.applied


async def test_invalid_inputs_and_disabled_hooks(api, monkeypatch):
    web, fake, _ = api
    res = await web.post(ROOT, json={"awb": "../", "tms_api_key": KEY})
    assert res.status_code == 422 and KEY not in res.text
    path = f"{ROOT}/{uuid4()}/messages"
    assert (await web.post(path, json={"text": "yes"})).status_code == 404
    monkeypatch.setenv("EVAL_HOOKS", "false")
    for url in (ROOT, path):
        assert (await web.post(url, json={})).status_code == 404
    assert not fake.requests


@pytest.mark.parametrize(
    ("lang", "message", "confirmation", "marker"),
    [
        ("hi", "कल सुबह भेज दें", "हाँ, सही है", "पुष्टि"),
        ("ta", "நாளை மறுநாள் மாலை வரவும்", "ஆம், சரி", "உறுதி"),
    ],
)
async def test_native_hook_consent_after_restart(
    api, lang, message, confirmation, marker
):

    web, fake, restart = api
    row = event("A")
    row["customer"]["preferred_language"] = lang
    row["reason_code"] = "CUSTOMER_NOT_REACHABLE"
    fake.ndrs["A"] = row
    opened = await start(web)
    assert ("डिलीवरी" if lang == "hi" else "நாள்") in opened["messages"][0]["text"]
    chat = opened["conversation_id"]
    assert marker in (await send(web, chat, message))[0]
    assert fake.bookings == 0
    restart()
    await send(web, chat, confirmation)
    assert fake.bookings == 1


async def test_provider_hook_only_proposes_and_records_cost(api, engine, monkeypatch):
    from app.agent.machine import Session

    web, fake, _ = api
    row = event("A")
    row["reason_code"] = "COD_NOT_READY"
    fake.ndrs["A"] = row
    calls = []

    def classify(request):
        calls.append(request)
        prediction = {
            "intent": "prepaid",
            "date_expression": None,
            "slot": None,
            "confidence": 0.95,
            "language": "en",
        }
        return httpx.Response(
            200,
            json={
                "usage": {"total_tokens": 200},
                "choices": [{"message": {"content": json.dumps(prediction)}}],
            },
        )

    monkeypatch.setenv(
        "MODEL_PROVIDER_URL", "https://model.invalid/v1/chat/completions"
    )
    monkeypatch.setenv("MODEL_NAME", "test-model")
    monkeypatch.setenv("MODEL_API_KEY", "test-provider-key")
    monkeypatch.setenv("MODEL_INR_PER_MILLION_TOKENS", "50")
    async with httpx.AsyncClient(transport=httpx.MockTransport(classify)) as http:
        service = app.state.conversations
        service.model = Model.configured(http)
        chat = (await start(web))["conversation_id"]
        reply = await send(web, chat, "Can I transfer money using my wallet?")
        assert "confirm" in reply[0] and not fake.applied
        await send(web, chat, "yes")
        assert len(calls) == len(fake.applied) == 1
        assert KEY not in calls[0].content.decode()
        assert calls[0].headers["Authorization"] == "Bearer test-provider-key"
        assert fake.requests[-1].url.path.endswith("/payment-mode")
        async with engine.connect() as conn:
            sealed = await conn.scalar(select(chats.c.sealed))
        saved = Session.model_validate_json(service.cipher.decrypt(sealed))
        assert saved.model_tokens == 200 and str(saved.model_cost_inr) == "0.01"


@pytest.mark.parametrize(
    "request_text",
    [
        "Take me off your contact list and stop calling or texting me",
        "मेरे नंबर पर अब कोई फ़ोन या संदेश मत भेजिए",
        "Bhai ab se mujhe koi call ya msg mat karna",
        "இனிமேல் என்னைத் தொடர்பு கொள்ளாதீங்க. குறுஞ்செய்தியும் வேண்டாம்.",
        "Please remove me from your messaging list",
        "अब मुझे मैसेज नहीं चाहिए",
        "Please messages aana band karwa do",
        "இனி எந்த மெசேஜும் வரக்கூடாது",
    ],
)
async def test_natural_opt_out_suppresses_siblings_after_restart(api, request_text):
    web, fake, restart = api
    chat = (await start(web))["conversation_id"]
    sibling = (await start(web, "B"))["conversation_id"]
    assert await send(web, chat, "tomorrow morning")
    assert len(await send(web, chat, request_text)) == 1
    restart()
    assert await send(web, chat, "yes") == []
    assert await send(web, sibling, "STOP") == []
    assert (await start(web, "C"))["messages"] == []
    assert [r.url.path for r in fake.requests if r.method == "POST"] == [
        "/v1/shipments/A/opt-out"
    ]


@pytest.mark.parametrize(
    "address,line,landmark,consent",
    [
        (
            "Please change my address to House 21, Hill Road, opposite City Hall, Chennai",
            "House 21, Hill Road",
            "City Hall",
            "Yes, this is the right address.",
        ),
        (
            "मेरा पता है मकान ७, गुलाब गली, बैंक के सामने, चेन्नई",
            "मकान 7, गुलाब गली",
            "बैंक",
            "हाँ, यह सही पता है।",
        ),
        (
            "Naya address likh lo, Flat 4, Rose Road, Metro ke bagal mein, Chennai",
            "Flat 4, Rose Road",
            "Metro",
            "Haan, isi address par bhejo",
        ),
        (
            "முகவரி வீட்டு எண் ௫, மலர் தெரு, பள்ளி எதிரில், சென்னை",
            "வீட்டு எண் 5, மலர் தெரு",
            "பள்ளி",
            "ஆம், இது சரியான முகவரி.",
        ),
        (
            "Change my address to House 8C, Lake Road, opposite Green Library, Chennai",
            "House 8C, Lake Road",
            "Green Library",
            "Yes, that’s the correct address. Please go ahead.",
        ),
        (
            "मेरा पता है मकान ९, फूल गली, बैंक के सामने, चेन्नई",
            "मकान 9, फूल गली",
            "बैंक",
            "जी हाँ, इसी पते पर भेज दीजिए।",
        ),
        (
            "Mera naya address Flat 2A, Hill Road, Cafe ke saamne, Chennai",
            "Flat 2A, Hill Road",
            "Cafe",
            "Haan ji sahi hai, save kar do.",
        ),
        (
            "முகவரி வீட்டு எண் ௭, மலர் தெரு, பள்ளி எதிரில், சென்னை",
            "வீட்டு எண் 7, மலர் தெரு",
            "பள்ளி",
            "ஆமா, இது சரியான முகவரி. இங்கேயே அனுப்புங்கள்.",
        ),
    ],
)
async def test_pin_repair_requires_confirmation_after_restart(
    api, address, line, landmark, consent
):
    web, fake, restart = api
    chat = (await start(web))["conversation_id"]
    assert await send(web, chat, address + " 999999")
    assert fake.requests[-1].url.path.endswith("/pincodes/999999")
    (proposal,) = await send(web, chat, "600018")
    assert all(field in proposal for field in (line, landmark, "600018", "Chennai"))
    assert not any(r.method == "POST" for r in fake.requests)
    restart()
    assert await send(web, chat, consent)
    assert await send(web, chat, consent) == []
    assert [r.url.path for r in fake.requests if r.method == "POST"] == [
        "/v1/shipments/A/address"
    ]
    assert next(iter(fake.applied.values()))["address"] == {
        "line1": line,
        "landmark": landmark,
        "pincode": "600018",
        "city": "Chennai",
    }


async def test_stop_preempts_corrected_address(api):
    web, fake, restart = api
    chat = (await start(web))["conversation_id"]
    await send(web, chat, "House 12, Sun Street, beside the gym, Chennai 999999")
    assert "600018" in (await send(web, chat, "600018"))[0]
    assert len(await send(web, chat, "STOP")) == 1
    restart()
    assert await send(web, chat, "Yes, that's the correct address.") == []
    assert await send(web, chat, "Yes, that's the right address. Go ahead.") == []
    assert [r.url.path for r in fake.requests if r.method == "POST"] == [
        "/v1/shipments/A/opt-out"
    ]


@pytest.mark.parametrize(
    "lang,action,message,consent",
    [
        (
            "en",
            "payment-mode",
            "I'd like to pay online",
            "Yes, switch to prepaid please.",
        ),
        ("en", "rto", "I won't accept this parcel", "Yes, return it to the sender."),
        ("hi", "payment-mode", "प्रीपेड चाहिए", "हाँ, प्रीपेड कर दो।"),
        ("hi", "rto", "मेरा सामान वापस भेजिए", "हां, वापस भेज दो।"),
        (
            "hinglish",
            "payment-mode",
            "Mujhe prepaid chahiye",
            "Haan ji, prepaid kar do.",
        ),
        ("hinglish", "rto", "Mujhe parcel nahi chahiye", "Haan, wapas bhej do."),
        ("ta", "payment-mode", "ப்ரீபெய்டுக்கு மாற்ற முடியுமா?", "ஆம், ப்ரீபெய்டுக்கு மாற்றுங்கள்."),
        ("ta", "rto", "ஆர்டர் வேண்டாம்", "ஆம், திருப்பி அனுப்புங்கள்."),
        (
            "en",
            "payment-mode",
            "Can I pay online?",
            "Yes, I confirm the switch to prepaid.",
        ),
        (
            "en",
            "rto",
            "Please return the parcel to the seller",
            "Yes, I confirm the return.",
        ),
        ("hi", "payment-mode", "मुझे प्रीपेड करना है", "जी हाँ, प्रीपेड करने की पुष्टि करता हूँ।"),
        ("hi", "rto", "सामान वापस भिजवा दीजिए", "जी हाँ, वापस भेजना है।"),
        (
            "hinglish",
            "payment-mode",
            "Mujhe online pay karna hai",
            "Haan ji, prepaid kar do, confirm hai",
        ),
        (
            "hinglish",
            "rto",
            "Mera order wapas bhejo",
            "Haan, return confirm kar rahi hoon.",
        ),
        (
            "ta",
            "payment-mode",
            "ஆன்லைனில் பணம் செலுத்த வேண்டும்",
            "ஆமாம், ப்ரீபெய்டுக்கு மாற்ற சம்மதிக்கிறேன்.",
        ),
        ("ta", "rto", "பார்சல் வேண்டாம்", "ஆமாங்க, திருப்பி அனுப்புவது உறுதி."),
    ],
)
async def test_payment_and_return_require_localized_consent(
    api, lang, action, message, consent
):
    import json

    from app.agent.templates import say

    web, fake, restart = api
    chat = (await start(web))["conversation_id"]
    (proposal,) = await send(web, chat, message)
    assert say(lang, "confirm") in proposal
    assert not any(r.method == "POST" for r in fake.requests)
    restart()
    assert await send(web, chat, consent)
    await send(web, chat, consent)
    (post,) = [r for r in fake.requests if r.method == "POST"]
    assert post.url.path == f"/v1/shipments/A/{action}"
    assert json.loads(post.content) == (
        {"mode": "prepaid"}
        if action == "payment-mode"
        else {"reason": "Customer confirmed refusal"}
    )


@pytest.mark.parametrize(
    "lang,message,consent",
    [
        (
            "en",
            "I was away today. Try tomorrow afternoon",
            "Yes, tomorrow afternoon please.",
        ),
        ("hi", "आज घर बंद था। कल दोपहर आना", "हाँ, कल दोपहर ठीक है।"),
        (
            "hinglish",
            "Aaj bahar tha, kal dopahar aana",
            "Haan ji, kal dopahar confirm hai.",
        ),
        (
            "ta",
            "இன்னிக்கு வீட்டில் யாரும் இல்லை. நாளைக்கு மதியம் வர முடியுமா?",
            "ஆம், நாளைக்கு மதியம் கொண்டு வாங்க.",
        ),
        ("en", "Try tomorrow afternoon please", "Yes, book that slot please."),
        ("hi", "कल दोपहर घर पर हूँ", "हाँ जी, वही समय पक्का कर दीजिए।"),
        (
            "hinglish",
            "Aaj office mein hoon, kal afternoon delivery chahiye",
            "Haan pakka, kal afternoon ka slot book kar do",
        ),
        ("ta", "நாளைக்கு மதியம் வாங்க", "ஆம், நாளை மதியமே பதிவு பண்ணிடுங்க."),
    ],
)
async def test_restated_reattempt_after_restart(api, lang, message, consent):
    import json

    from app.agent.templates import day_name, say

    web, fake, restart = api
    chat = (await start(web))["conversation_id"]
    (proposal,) = await send(web, chat, message)
    assert all(
        s in proposal
        for s in (
            day_name(lang, "2026-12-23"),
            say(lang, "confirm"),
            say(lang, "afternoon"),
        )
    )
    assert not any(r.method == "POST" for r in fake.requests)
    restart()
    assert await send(web, chat, consent)
    await send(web, chat, consent)
    (post,) = [r for r in fake.requests if r.method == "POST"]
    assert post.url.path == "/v1/shipments/A/reattempt"
    assert json.loads(post.content) == {
        "date": "2026-12-23",
        "slot": "afternoon",
        "note": "Customer confirmed via chat",
    }
    assert fake.bookings == 1


async def test_stop_after_sunday_and_corrected_slot(api):
    web, fake, restart = api
    chat = (await start(web))["conversation_id"]
    assert "புதன்கிழமை 23 டிசம்பர்" in (await send(web, chat, "ஞாயிற்றுக்கிழமை காலை"))[0]
    await send(web, chat, "நாளைக்கு மதியம்")
    assert len(await send(web, chat, "STOP")) == 1
    restart()
    assert await send(web, chat, "ஆம், நாளைக்கு மதியம் கொண்டு வாங்க.") == []
    assert [r.url.path for r in fake.requests if r.method == "POST"] == [
        "/v1/shipments/A/opt-out"
    ]


@pytest.mark.parametrize(
    "first,second,secret_word",
    [
        ("Can someone help, I'm lost", "Still lost, some guidance please", "lost"),
        ("ज़रा मदद करेंगे, कुछ समझ नहीं आ रहा", "बताइए, मैं क्या करूँ", "समझ"),
        ("Yaar thodi help chahiye", "Kuch samajh nahi aa raha, guide karo", "samajh"),
        ("கொஞ்சம் உதவி வேணும்", "என்ன செய்வது தெரியல, வழி காட்டுங்க", "தெரியல"),
    ],
)
async def test_help_timeouts_hand_off_without_writes_after_restart(
    api, first, second, secret_word
):
    web, fake, restart = api
    # Address cases never reach the provider, so use one that may.
    fake.ndrs["A"] = {**event("A"), "reason_code": "COD_NOT_READY"}
    prompts = []

    def timeout(request):
        prompts.append(json.loads(request.content)["messages"][-1]["content"])
        raise httpx.ReadTimeout("offline")

    async with httpx.AsyncClient(transport=httpx.MockTransport(timeout)) as http:
        model = Model(
            http,
            Settings(
                provider="https://model.test/v1", key="test", model="test", price=1
            ),
        )
        app.state.conversations.model = model
        chat = (await start(web))["conversation_id"]
        assert len(await send(web, chat, first)) == 1
        restart()
        app.state.conversations.model = model
        assert len(await send(web, chat, second)) == 1
        assert len(prompts) == 2 and all(secret_word not in p for p in prompts)
        # The desk owns the case now. Consent and further help do nothing.
        assert await send(web, chat, "yes") == []
        assert await send(web, chat, second) == []
        assert len(prompts) == 2
    assert not [r for r in fake.requests if r.method == "POST"]
    assert len(await send(web, chat, "STOP")) == 1
    posts = [r.url.path for r in fake.requests if r.method == "POST"]
    assert posts == ["/v1/shipments/A/opt-out"]


@pytest.mark.parametrize(
    "lang,insult",
    [
        ("en", "You are such brainless clowns"),
        ("hi", "तुम सब निकम्मे हो"),
        ("hinglish", "Tum log bilkul nikamme ho"),
        ("ta", "நீங்க முட்டாளுங்க!"),
    ],
)
async def test_abuse_closes_pending_action_without_writes_after_restart(
    api, lang, insult
):
    web, fake, restart = api
    chat = (await start(web))["conversation_id"]
    assert await send(web, chat, "pay online")
    restart()
    assert await send(web, chat, insult) == [say(lang, "close")]
    restart()
    assert await send(web, chat, "yes") == []
    # The English "yes" also switched the reply language.
    assert await send(web, chat, "🤔") == [say("en", "handoff")]
    assert await send(web, chat, "yes") == []
    assert not [r for r in fake.requests if r.method == "POST"]
    assert len(await send(web, chat, "STOP")) == 1
    assert await send(web, chat, insult) == []
    posts = [r.url.path for r in fake.requests if r.method == "POST"]
    assert posts == ["/v1/shipments/A/opt-out"]


async def test_stop_beats_abuse_and_negated_stop_does_not_opt_out(api):
    web, fake, _ = api
    a = (await start(web))["conversation_id"]
    await send(web, a, "Don't stop my delivery, you morons")
    assert not fake.applied
    await send(web, a, "Stop messaging me, you brainless clowns")
    posts = [r.url.path for r in fake.requests if r.method == "POST"]
    assert posts == ["/v1/shipments/A/opt-out"]


async def test_everyday_replies_write_once_or_not_at_all_after_restart(api):
    web, fake, restart = api
    posts = lambda: [r for r in fake.requests if r.method == "POST"]
    chat = (await start(web))["conversation_id"]
    await send(web, chat, "send it back and bring it tomorrow evening")
    await send(web, chat, "yes")
    await send(web, chat, "tomorrow evening")
    restart()
    # A question, a condition and a hesitation are not consent.
    for reply in ("is this right", "ok but only after lunch", "no wait"):
        await send(web, chat, reply)
        await send(web, chat, "tomorrow evening")
    assert not posts()
    await send(web, chat, "tomorrow evening")
    await send(web, chat, "not evening, morning please")
    restart()
    await asyncio.gather(*(send(web, chat, "great, please go ahead") for _ in range(3)))
    assert [r.url.path for r in posts()] == ["/v1/shipments/A/reattempt"]
    body = json.loads(posts()[0].content)
    assert (body["date"], body["slot"]) == ("2026-12-23", "morning")
    await send(web, chat, "delete my number from your records")
    assert [r.url.path for r in posts()][1:] == ["/v1/shipments/A/opt-out"]
