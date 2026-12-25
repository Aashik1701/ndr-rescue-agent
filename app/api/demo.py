"""A made-up parcel for a visitor to try, without a link or a sign-in.

Each chat gets its own disposable sandbox tenant. The sandbox gives every created
shipment the same phone number, and STOP covers a whole number, so visitors who shared a
tenant would end each other's chats. Nothing here reads the desk or its TMS account.
"""

import asyncio
import logging
import time
from collections import deque
from typing import Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from app.api.eval import enabled
from app.tms.client import BASE, TmsError

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/demo")

# For all visitors together. Each chat makes a tenant, so nobody may make them freely.
# The hour is short enough that one person cannot close the demo for the whole day.
LIMITS = ((60, 10), (3600, 120))
made: deque[float] = deque(maxlen=LIMITS[-1][1])


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Literal[
        "CUSTOMER_NOT_REACHABLE",
        "FUTURE_DELIVERY_REQUESTED",
        "ADDRESS_ISSUE",
        "COD_NOT_READY",
        "CUSTOMER_REFUSED",
    ]
    language: Literal["en", "hi", "hinglish", "ta"]


class Made(BaseModel):
    conversation_id: UUID


def take_turn():
    now = time.monotonic()
    for seconds, most in LIMITS:
        if sum(now - at < seconds for at in made) >= most:
            raise HTTPException(
                429, "Many people are trying the demo. Wait a minute and try again."
            )
    made.append(now)


async def post(http: httpx.AsyncClient, path: str, body: dict, key: str = "") -> dict:
    """The sandbox fails at random. A repeat only leaves an unused test record."""
    headers = {"Authorization": "Bearer " + key} if key else {}
    for wait in (0.3, 0.6, 1.2, 0):
        try:
            answer = await http.post(BASE + path, json=body, headers=headers, timeout=8)
        except httpx.TransportError:
            answer = None
        if (
            answer is not None
            and answer.status_code != 429
            and answer.status_code < 500
        ):
            return answer.raise_for_status().json()
        await asyncio.sleep(wait)
    raise TmsError("UNAVAILABLE", True)


@router.get("")
async def available() -> dict[str, bool]:
    try:
        enabled()
    except HTTPException:
        return {"open": False}
    return {"open": True}


@router.post("", dependencies=[Depends(enabled)])
async def begin(choice: Choice, request: Request) -> Made:
    take_turn()
    service = request.app.state.conversations
    try:
        async with asyncio.timeout(25):
            http = service.tms.http
            tenant = await post(http, "sandbox/tenants", {"name": "Demo visitor"})
            key = tenant["api_key"]
            parcel = {
                "reason_code": choice.reason,
                "language": choice.language,
                "customer_name": "Demo",
            }
            awb = (await post(http, "sandbox/ndr", parcel, key))["awb"]
            chat, _ = await service.start(key, awb)
    except (TmsError, httpx.HTTPError, TimeoutError, KeyError, ValueError):
        log.warning("Demo chat not made")
        raise HTTPException(
            503, "The demo could not start just now. Please try again."
        ) from None
    return Made(conversation_id=chat)
