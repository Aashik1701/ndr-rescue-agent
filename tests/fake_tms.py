"""In-process sandbox double. Commit happens before lost responses."""

import asyncio
import json
from collections import deque
from collections.abc import Awaitable, Callable

import httpx


def shipment(awb: str) -> dict:
    return {
        "awb": awb,
        "status": "NDR",
        "address": {"line1": "House 4", "city": "Chennai", "pincode": "600001"},
        "next_attempt": None,
        "opted_out": False,
        "payment_mode": "COD",
        "payment_link": None,
    }


def event(awb: str) -> dict:
    return {
        "awb": awb,
        "ndr_id": "NDR" + awb,
        "brand": "Example",
        "reason_code": "ADDRESS_ISSUE",
        "attempted_at": "2026-12-22T07:00:00Z",
        "customer": {"name": "Test", "phone": "9000000000", "preferred_language": None},
        "address": shipment(awb)["address"],
        "payment_mode": "COD",
    }


class FakeTms:
    def __init__(self, *faults):
        self.faults = deque(faults)
        self.ndrs: dict[str, dict] = {}
        self.requests: list[httpx.Request] = []
        self.applied: dict[tuple[str, str], dict] = {}
        self.bookings = 0
        self.before_write: Callable[[], Awaitable[None]] | None = None
        self.committed = asyncio.Event()
        self.release = asyncio.Event()

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        fault = self.faults.popleft() if self.faults else None
        if fault == "timeout":
            raise httpx.ReadTimeout("timeout")
        if fault == "connection":
            raise httpx.ConnectError("offline")
        if isinstance(fault, int):
            return httpx.Response(
                fault,
                headers={"Retry-After": "3"},
                json={
                    "error": {"code": "NOT_SERVICEABLE" if fault == 422 else "INTERNAL"}
                },
            )
        path = request.url.path.split("/")
        if request.method == "GET":
            if path[-2] == "pincodes":
                return httpx.Response(
                    200,
                    json={
                        "pincode": path[-1],
                        "valid": True,
                        "serviceable": path[-1] != "999999",
                    },
                )
            if path[-1] == "ndr":
                params = request.url.params
                if "awb" in params:
                    row = {
                        **self.ndrs.get(params["awb"], event(params["awb"])),
                        "status": "open",
                    }
                    return httpx.Response(200, json={"data": [row], "next_page": None})
                page = int(params["page"])
                return httpx.Response(
                    200,
                    json={
                        "data": [event(f"A{page}")],
                        "next_page": {1: 2, 2: 3, 3: None}[page],
                    },
                )
            state = shipment(path[-1])
            for (auth, _), saved in self.applied.items():
                if (
                    auth == request.headers["Authorization"]
                    and saved["awb"] == path[-1]
                    and saved["next_attempt"]
                    and state["status"] == "NDR"
                ):
                    state.update(
                        status=saved["status"], next_attempt=saved["next_attempt"]
                    )
            state["opted_out"] = any(
                auth == request.headers["Authorization"]
                and saved["awb"] == path[-1]
                and saved["opted_out"]
                for (auth, _), saved in self.applied.items()
            )
            return httpx.Response(200, json=state)
        if self.before_write:
            await self.before_write()
        scope = (request.headers["Authorization"], request.headers["Idempotency-Key"])
        if scope not in self.applied:
            body = json.loads(request.content)
            state = shipment(path[-2])
            match path[-1]:
                case "reattempt":
                    self.bookings += 1
                    state.update(
                        status="REATTEMPT_SCHEDULED",
                        next_attempt={k: body[k] for k in ("date", "slot")},
                    )
                case "payment-mode":
                    state.update(payment_mode="PREPAID_PENDING")
                case "opt-out":
                    state.update(opted_out=True)
                case "rto":
                    state.update(status="RTO_CONFIRMED")
                case "address":
                    state.update(address=body)
                case _:
                    raise AssertionError("Unknown action")
            self.applied[scope] = state
            self.committed.set()
        if fault == "lost":
            raise httpx.ReadTimeout("response lost after commit")
        if fault == "stall":
            await self.release.wait()
        if fault == "malformed":
            return httpx.Response(200, json={})
        if fault == "wrong":
            return httpx.Response(200, json=shipment("OTHER"))
        return httpx.Response(200, json=self.applied[scope])
