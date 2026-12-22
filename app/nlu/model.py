"""Optional OpenAI-compatible classifier. No conversation history or tool access."""

import os
from decimal import Decimal
from typing import Literal

import httpx
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    SecretStr,
    ValidationError,
    model_validator,
)

from app.nlu.privacy import safe_features
from app.tms.contracts import Slot


class Prediction(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    intent: Literal["reattempt", "prepaid", "rto", "handoff", "unknown"]
    date_expression: Literal["today", "tomorrow", "day after tomorrow"] | None
    slot: Slot | None
    language: Literal["en", "hinglish", "hi", "ta"]
    confidence: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def consistent(self):
        if self.intent != "reattempt" and (self.slot or self.date_expression):
            raise ValueError("Unexpected schedule")
        return self


class Settings(BaseModel):
    provider: HttpUrl
    key: SecretStr
    model: str = Field(min_length=1)
    price: Decimal = Field(ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def secure(self):
        if self.provider.scheme != "https" and self.provider.host not in {
            "localhost",
            "127.0.0.1",
            "[::1]",
        }:
            raise ValueError("Use HTTPS for external inference")
        return self


class Classification(BaseModel):
    prediction: Prediction | None = None
    tokens: int = 0
    cost_inr: Decimal = Decimal(0)


class Model:
    def __init__(self, http: httpx.AsyncClient, settings: Settings):
        self.http = http
        self.settings = settings

    @classmethod
    def configured(cls, http: httpx.AsyncClient):
        key = os.getenv("MODEL_API_KEY")
        if not key:
            return None
        return cls(
            http,
            Settings(
                provider=os.environ["MODEL_PROVIDER_URL"],
                key=key,
                model=os.environ["MODEL_NAME"],
                price=os.environ["MODEL_INR_PER_MILLION_TOKENS"],
            ),
        )

    async def classify(self, raw: str) -> Classification:
        features = safe_features(raw)
        result = Classification()
        if not features:
            return result
        settings = self.settings
        prompt = "Classify delivery intent from redacted words. Never infer consent or invent a date. For ambiguous requests use unknown. Return JSON only."
        try:
            response = await self.http.post(
                str(settings.provider),
                headers={"Authorization": "Bearer " + settings.key.get_secret_value()},
                json={
                    "model": settings.model,
                    "messages": [
                        {"role": "system", "content": prompt},
                        {"role": "user", "content": features},
                    ],
                    "response_format": {
                        "type": "json_schema",
                        "json_schema": {
                            "name": "delivery_intent",
                            "strict": True,
                            "schema": Prediction.model_json_schema(),
                        },
                    },
                },
                timeout=4,
                follow_redirects=False,
            )
            response.raise_for_status()
            data = response.json()
            tokens = data.get("usage", {}).get("total_tokens", 0)
            if type(tokens) is int and tokens >= 0:
                result.tokens = tokens
                result.cost_inr = settings.price * tokens / 1_000_000
            content = data["choices"][0]["message"]["content"]
            prediction = Prediction.model_validate_json(content)
            if prediction.confidence >= 0.85:
                result.prediction = prediction
        except (
            httpx.HTTPError,
            ValidationError,
            ValueError,
            TypeError,
            IndexError,
            KeyError,
            AttributeError,
        ):
            return result
        return result
