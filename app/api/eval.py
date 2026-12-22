import os
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.tms.client import TmsError
from app.tms.contracts import Identifier


def enabled():
    if os.getenv("EVAL_HOOKS", "false").lower() != "true":
        raise HTTPException(404, "Not found")


router = APIRouter(prefix="/api/eval/conversations", dependencies=[Depends(enabled)])


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid")
    awb: Identifier
    tms_api_key: SecretStr

    @field_validator("tms_api_key")
    @classmethod
    def validate_key(cls, value: SecretStr) -> SecretStr:
        key = value.get_secret_value()
        if (
            not 1 <= len(key) <= 512
            or not key.isascii()
            or not key.isprintable()
            or " " in key
        ):
            raise ValueError("Invalid key")
        return value


class Text(BaseModel):
    text: str


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1500)


class Replies(BaseModel):
    messages: list[Text]


class Started(Replies):
    conversation_id: UUID


def messages(reply: str | None) -> list[Text]:
    return [Text(text=reply)] if reply else []


@router.post("")
async def start(body: Start, request: Request) -> Started:
    try:
        chat, reply = await request.app.state.conversations.start(
            body.tms_api_key.get_secret_value(), body.awb
        )
    except TmsError as exc:
        raise HTTPException(
            404 if exc.code == "NOT_FOUND" else 502, "Shipment unavailable"
        ) from None
    except (ValueError, KeyError):
        raise HTTPException(502, "Unsupported shipment data") from None
    return Started(conversation_id=chat, messages=messages(reply))


@router.post("/{id}/messages")
async def deliver(id: UUID, body: Message, request: Request) -> Replies:
    try:
        reply = await request.app.state.conversations.receive(id, body.text)
    except LookupError:
        raise HTTPException(404, "Conversation unavailable") from None
    except TmsError:
        raise HTTPException(503, "Delivery service unavailable") from None
    return Replies(messages=messages(reply))
