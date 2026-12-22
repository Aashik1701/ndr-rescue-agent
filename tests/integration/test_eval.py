import asyncio
from datetime import datetime
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import delete, select

from app.agent.machine import IST
from app.main import app
from app.services.conversations import Conversations, chats, events, stops
from app.services.outbox import Outbox
from app.tms.client import TmsClient
from tests.fake_tms import FakeTms

ROOT = "/api/eval/conversations"
KEY = "private-test-key"


@pytest.fixture
async def api(monkeypatch, engine):
    monkeypatch.setenv("EVAL_HOOKS", "true")
    async with engine.begin() as conn:
        for table in (events, chats, stops):
            await conn.execute(delete(table))
    fake = FakeTms()
    secret = Fernet.generate_key().decode()
    fixed = datetime(2026, 12, 22, 10, tzinfo=IST)
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http:

        def restart():
            client = TmsClient(http)
            app.state.conversations = Conversations(
                Outbox(engine, client, secret), secret, lambda: fixed
            )

        restart()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as web:
            yield web, fake, restart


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
    assert fake.requests[-1].url.path == f"/v1/shipments/A/{action}"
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
        ("you are useless idiots", "desk"),
        ("who won cricket today?", "delivery"),
    ],
)
async def test_no_write_for_non_actions(api, text, expected):
    web, fake, _ = api
    chat = (await start(web))["conversation_id"]
    assert expected in (await send(web, chat, text))[0]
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
    from tests.fake_tms import event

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
    import json

    from app.agent.machine import Session
    from app.nlu.model import Model
    from tests.fake_tms import event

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
