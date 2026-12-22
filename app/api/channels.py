import hmac
import os
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.eval import Message
from app.services.channel import dispatch, mailbox, receipt
from app.services.desk import Conflict
from app.tms.client import TmsError, identifier

router = APIRouter()


def authenticate(request: Request):
    token = os.getenv("OPS_TOKEN")
    if not token or not hmac.compare_digest(
        request.headers.get("Authorization", "").encode(), ("Bearer " + token).encode()
    ):
        raise HTTPException(401, "Sign in to the rescue desk")


ops = APIRouter(prefix="/api/ops", dependencies=[Depends(authenticate)])


class ChatMessage(Message):
    submission: UUID | None = None


class DeskAction(BaseModel):
    submission: UUID | None = None
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["take", "release", "reply"]
    text: str | None = Field(default=None, min_length=1, max_length=1500)


@ops.get("/conversations")
async def inbox(
    request: Request,
    status: str = "",
    reason: str = "",
    language: str = "",
    brand: str = "",
    q: str = Query("", max_length=100),
    offset: int = Query(0, ge=0),
):
    state = request.app.state
    result = await state.desk.list_cases(
        {"status": status, "reason": reason, "language": language, "brand": brand},
        q.strip(),
        offset,
    )
    return {**result, "sync": state.intake.sync, "pending": len(state.intake.pending)}


async def detail(request, chat, ops):
    try:
        return await request.app.state.desk.detail(chat, ops=ops)
    except LookupError:
        raise HTTPException(404, "Conversation unavailable") from None


@ops.get("/conversations/{chat}")
async def shipment(request: Request, chat: UUID):
    return await detail(request, chat, True)


@ops.post("/conversations/{chat}")
async def change(request: Request, chat: UUID, body: DeskAction):
    try:
        await request.app.state.desk.act(chat, body.action, body.text, body.submission)
    except LookupError:
        raise HTTPException(404, "Conversation unavailable") from None
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from None
    return await detail(request, chat, True)


@router.get("/api/chat/{chat}")
async def customer(request: Request, chat: UUID):
    await dispatch(request.app.state.conversations, only=chat)
    return await detail(request, chat, False)


@router.post("/api/chat/{chat}")
async def message(request: Request, chat: UUID, body: ChatMessage):
    try:
        await request.app.state.conversations.receive(
            chat, body.text, body.submission, web_reply=True
        )
    except LookupError:
        raise HTTPException(404, "Conversation unavailable") from None
    except TmsError:
        raise HTTPException(503, "Please retry in a moment") from None
    return await detail(request, chat, False)


class Receipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opening_id: int = Field(gt=0, strict=True, le=2147483647)
    stage: Literal["delivered", "opened"]


@router.get("/api/chat/{chat}/inbox")
async def inbox_message(request: Request, chat: UUID):
    item = await mailbox(request.app.state.conversations, chat)
    if item is None:
        raise HTTPException(404, "Inbox unavailable")
    return item


@router.post("/api/chat/{chat}/receipt")
async def acknowledge(request: Request, chat: UUID, body: Receipt):
    if not await receipt(
        request.app.state.conversations, chat, body.opening_id, body.stage
    ):
        raise HTTPException(404, "Message unavailable")
    return {"accepted": True}


@router.post("/webhooks/tms")
async def webhook(request: Request, body: dict):
    secret = os.getenv("WEBHOOK_TOKEN")
    supplied = request.headers.get("X-Webhook-Token") or request.query_params.get(
        "token", ""
    )
    intake = request.app.state.intake
    if (
        not secret
        or not intake.key
        or not hmac.compare_digest(secret.encode(), supplied.encode())
    ):
        raise HTTPException(401, "Invalid webhook credentials")
    if body.get("event", body.get("type", "ndr.created")) != "ndr.created":
        raise HTTPException(422, "Expected ndr.created")
    try:
        data = body.get("data", body.get("payload", body))
        awb = identifier.validate_python(data["awb"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(422, "Missing shipment reference") from None
    try:
        await intake.webhook(awb)
    except TmsError:
        raise HTTPException(503, "Unable to retrieve NDR") from None
    return {"accepted": True}


router.include_router(ops)
