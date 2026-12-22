import json
import logging
from datetime import datetime
from decimal import Decimal
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import ValidationError

from app.agent.machine import IST, Session, State
from app.nlu.model import Model, Prediction, Settings
from app.nlu.privacy import private_logs, safe_features

NOW = datetime(2026, 12, 22, 10, tzinfo=IST)
PREDICTION = {
    "intent": "reattempt",
    "date_expression": "tomorrow",
    "slot": "afternoon",
    "language": "en",
    "confidence": 0.93,
}


def settings():
    return Settings(
        provider="https://model.invalid/chat/completions",
        key="model-secret",
        model="local-test",
        price="250",
    )


def session():
    return Session(
        key="tenant-secret", city="Delhi", state=State.AWAITING_INTENT, lang="en"
    )


def completion(parsed):
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": json.dumps(parsed)}}],
            "usage": {"total_tokens": 100},
        },
    )


async def test_private_payload_and_logs(caplog):
    captured = []

    def respond(request):
        captured.append(request.content.decode())
        return completion(PREDICTION)

    sensitive = [
        "Example Tester",
        "9000000000",
        "600001",
        "House 4, Test Road",
        "tenant-secret",
    ]
    c = session()
    with private_logs(), caplog.at_level(logging.DEBUG):
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            model = Model(http, settings())
            reply = await c.receive(
                "Example Tester would like another visit next day after lunch",
                NOW,
                AsyncMock(),
                model,
            )
            for value in sensitive[1:4]:
                await model.classify("Please visit " + value)
            private = " ".join(sensitive)
            for logger in [
                "app.agent",
                "httpx",
                "httpcore.http11",
                "sqlalchemy.engine.Engine",
            ]:
                logging.getLogger(logger).warning("unsafe %s", private)
            try:
                raise ValueError(private)
            except ValueError:
                logging.getLogger("uvicorn.error").exception("Exception %s", private)
    assert len(captured) == 1
    assert all(secret not in captured[0] + caplog.text for secret in sensitive)
    assert "model-secret" not in caplog.text
    assert "Redacted" in caplog.text
    assert "2026-12-23" in reply and "afternoon" in reply
    assert c.state == State.AWAITING_CONFIRM
    assert c.model_tokens == 100 and c.model_cost_inr == Decimal(".025")
    await c.receive("yes", NOW, AsyncMock())
    assert c.state == State.EXECUTING


@pytest.mark.parametrize(
    "text",
    [
        "my building behind the temple",
        "Lake Street near bus stop",
        "Flat 4, Church Road",
        "घर का पता बदलना है",
        "मंदिर के पास",
        "பள்ளி அருகில்",
        "காந்தி தெரு",
        "please call +91 98765 43210",
        "pin ६००००१",
        "send to a@b.example",
    ],
)
def test_sensitive_input_never_sent(text):
    assert safe_features(text) is None


@pytest.mark.parametrize(
    "change",
    [
        {"tool": "POST"},
        {"confidence": "0.99"},
        {"confidence": 1.1},
        {"intent": "opt_out"},
        {"intent": "confirm"},
        {"language": "other"},
        {"date_expression": "2027-01-05"},
        {"slot": "midnight"},
        {"intent": "prepaid"},
    ],
)
def test_strict_schema(change):
    with pytest.raises(ValidationError):
        Prediction.model_validate({**PREDICTION, **change})


@pytest.mark.parametrize(
    "failure",
    ["timeout", "bad_json", "low_confidence", "provider_error", "wrong_shape"],
)
async def test_provider_failure_is_safe(failure):
    def respond(request):
        if failure == "timeout":
            raise httpx.ReadTimeout("no response")
        if failure == "bad_json":
            return httpx.Response(200, text="not json")
        if failure == "provider_error":
            return httpx.Response(500)
        if failure == "wrong_shape":
            return completion({**PREDICTION, "customer_reply": "refund promised"})
        return completion({**PREDICTION, "confidence": 0.3})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        model = Model(http, settings())
        c = session()
        for _ in range(2):
            await c.receive("could I use a card", NOW, AsyncMock(), model)
        assert c.state == State.HANDOFF and not c.action


async def test_disabled_and_deterministic_paths(monkeypatch):
    monkeypatch.delenv("MODEL_API_KEY", raising=False)
    async with httpx.AsyncClient() as http:
        assert Model.configured(http) is None
    model = AsyncMock()
    for text in [
        "STOP",
        "कल शाम",
        "நாளை காலை",
        "kal subah",
        "Refund please",
        "you idiot",
        "UPI",
        "रद्द करें",
        "what is the cricket score?",
    ]:
        await session().receive(text, NOW, AsyncMock(), model)
    c = session()
    c.state = State.AWAITING_ADDRESS
    await c.receive("outside the old gate", NOW, AsyncMock(), model)
    model.classify.assert_not_awaited()


@pytest.mark.parametrize("intent,action", [("prepaid", "payment-mode"), ("rto", "rto")])
async def test_fallback_cannot_execute_without_explicit_consent(intent, action):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda r: completion(
                {**PREDICTION, "intent": intent, "date_expression": None, "slot": None}
            )
        )
    ) as http:
        c = session()
        await c.receive(
            "I would like another option", NOW, AsyncMock(), Model(http, settings())
        )
        assert c.state == State.AWAITING_CONFIRM and c.action == action
        await c.receive("no", NOW, AsyncMock())
        assert c.state == State.AWAITING_INTENT and not c.action
