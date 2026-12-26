import hmac
import logging
import os
import time
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.api.eval import Message
from app.config.brands import Language
from app.config.operators import Operator, identify
from app.services.channel import dispatch, mailbox, receipt
from app.services.desk import Conflict
from app.services.pilot import measures
from app.services.recovery import alerts
from app.tms.client import TmsError, identifier

router = APIRouter()
log = logging.getLogger(__name__)


def authenticate(request: Request) -> Operator:
    operator = identify(request.headers.get("Authorization", ""))
    if operator is None:
        log.warning("Operations sign-in rejected")
        raise HTTPException(401, "Sign in to the rescue desk")
    return operator


def require(role: str):
    def check(operator: Annotated[Operator, Depends(authenticate)]) -> Operator:
        if not operator.can(role):
            raise HTTPException(403, f"This needs the {role} role")
        return operator

    return check


Viewer = Annotated[Operator, Depends(authenticate)]
Agent = Annotated[Operator, Depends(require("agent"))]
Lead = Annotated[Operator, Depends(require("lead"))]

# Every route here needs a token, even one that forgets to name a role.
ops = APIRouter(prefix="/api/ops", dependencies=[Depends(authenticate)])


class ChatMessage(Message):
    submission: UUID | None = None
    # The last message on screen, so an old yes cannot confirm a newer proposal.
    seen: int | None = Field(default=None, ge=0, lt=2**63)


class DeskAction(BaseModel):
    submission: UUID | None = None
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["take", "release", "reply"]
    text: str | None = Field(default=None, min_length=1, max_length=1500)
    # Who had the case on the screen where the button was pressed.
    holder: str | None = Field(default=None, max_length=40)


@ops.get("/conversations")
async def inbox(
    request: Request,
    operator: Viewer,
    status: str = "",
    reason: str = "",
    language: str = "",
    brand: str = "",
    q: str = Query("", max_length=100),
    offset: int = Query(0, ge=0),
    view: Literal["", "attention", "mine"] = "",
):
    state = request.app.state
    result = await state.desk.list_cases(
        {"status": status, "reason": reason, "language": language, "brand": brand},
        q.strip(),
        offset,
        operator,
        view,
    )
    return {
        **result,
        "sync": state.intake.sync,
        "pending": len(state.intake.pending),
        "operator": {"name": operator.name, "role": operator.role},
    }


async def detail(request, chat, operator: Operator | None):
    try:
        return await request.app.state.desk.detail(chat, ops=operator is not None)
    except LookupError:
        raise HTTPException(404, "Conversation unavailable") from None


@ops.get("/conversations/{chat}")
async def shipment(request: Request, chat: UUID, operator: Viewer):
    return await detail(request, chat, operator)


@ops.post("/conversations/{chat}")
async def change(request: Request, chat: UUID, body: DeskAction, operator: Agent):
    try:
        await request.app.state.desk.act(
            chat,
            body.action,
            body.text,
            body.submission,
            operator,
            **body.model_dump(include={"holder"}, exclude_unset=True),
        )
    except LookupError:
        raise HTTPException(404, "Conversation unavailable") from None
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from None
    return await detail(request, chat, operator)


@ops.post("/conversations/{chat}/reveal")
async def reveal(request: Request, chat: UUID, operator: Lead):
    """Show one case without masking. The timeline records who asked and when."""
    try:
        return await request.app.state.desk.reveal(chat, operator)
    except LookupError:
        raise HTTPException(404, "Conversation unavailable") from None


@ops.get("/queue")
async def queue(request: Request, operator: Viewer):
    state = request.app.state
    intake, now = state.intake, time.monotonic()
    report = await state.recovery.queue(operator)
    report["workers"] = {
        "writes": {"seconds": now - intake.service.outbox.beat},
        "reminders": {"seconds": now - intake.beat},
    }
    report["restarts"] = getattr(state, "restarts", 0)
    report["intake"] = {"sync": intake.sync, "waiting": len(intake.pending)}
    report["operator"] = {"name": operator.name, "role": operator.role}
    report["alerts"] = alerts(report)
    return report


class QueueAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["retry", "check", "resolve"]
    note: str | None = Field(default=None, min_length=1, max_length=200)


@ops.post("/queue/{identity}")
async def recover(
    request: Request,
    identity: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
    body: QueueAction,
    operator: Lead,
):
    try:
        await request.app.state.recovery.act(identity, body.action, body.note, operator)
    except LookupError:
        raise HTTPException(404, "Request unavailable") from None
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from None
    except TmsError:
        raise HTTPException(503, "The TMS did not answer. Nothing changed.") from None
    return await queue(request, operator)


@ops.get("/pilot")
async def pilot(
    request: Request,
    operator: Viewer,
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    brand: str = Query("", max_length=100),
):
    state = request.app.state
    return await measures(state.conversations, state.desk.tenant, start, end, brand)


@router.get("/api/chat/{chat}")
async def customer(request: Request, chat: UUID):
    await dispatch(request.app.state.conversations, only=chat)
    return await detail(request, chat, None)


@router.post("/api/chat/{chat}")
async def message(request: Request, chat: UUID, body: ChatMessage):
    try:
        await request.app.state.conversations.receive(
            chat, body.text, body.submission, web_reply=True, seen=body.seen
        )
    except LookupError:
        raise HTTPException(404, "Conversation unavailable") from None
    except TmsError:
        raise HTTPException(503, "Please retry in a moment") from None
    return await detail(request, chat, None)


class LanguageChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: Language


@router.post("/api/chat/{chat}/language")
async def choose_language(request: Request, chat: UUID, body: LanguageChoice):
    try:
        await request.app.state.conversations.choose_language(chat, body.language)
    except LookupError:
        raise HTTPException(404, "Conversation unavailable") from None
    return await detail(request, chat, None)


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
        log.warning("Webhook rejected")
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
    # Polling finds the same case. This line is the evidence that the TMS called us.
    log.warning("Webhook accepted")
    return {"accepted": True}


router.include_router(ops)
