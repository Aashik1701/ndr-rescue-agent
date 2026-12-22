"""Probe a disposable tenant. Only redacted response shapes leave memory."""

import asyncio
import logging
import random
import sys
import time
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.tms.identity import compact, operation_id

BASE = "https://d2fx6o52qv8n2b.cloudfront.net"
OUT = Path("docs/tms-api.md")
GUIDE = """All paths below are relative to /v1/. The shipment endpoint returns a timeline. The list endpoint returns a page with data and next_page. Only the AWB lookup included the open status on the individual record.

## Reading the captures

- The invalid date test uses today + 5 days in IST. The valid request uses tomorrow or Monday if tomorrow is Sunday. Date strings use YYYY-MM-DD.
- The known PIN was 560038. The other probes used 999999 and 12345. A six-digit PIN can be valid and unserviceable. No city was returned.
- The script pairs each write with an immediate replay of the same body and header. It compares the unredacted JSON in memory, then reads the shipment timeline. Only the redacted shapes and equality result are saved.
- The observed shipment events distinguish a scheduled attempt, address change, payment link, return and opt-out. None demonstrates delivery. See [decisions](decisions.md) for limits.

## Requests and responses
"""
PUBLIC_FIELDS = {
    "status",
    "event",
    "code",
    "mode",
    "payment_mode",
    "slot",
    "reason_code",
    "preferred_language",
    "language",
}


def shape(value, field=""):
    if isinstance(value, dict):
        return {k: shape(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return (
            [shape(v) for v in value[:1]]
            if field == "data"
            else [shape(v) for v in value]
        )
    if isinstance(value, str):
        return (
            value
            if field in PUBLIC_FIELDS and value.replace("_", "").isalpha()
            else "<str>"
        )
    return (
        value
        if field
        in {"page", "per_page", "total", "next_page", "ndr_events", "attempt_no"}
        or value is None
        or isinstance(value, bool)
        else "<number>"
    )


class Probe:
    def __init__(self, http):
        self.http = http
        self.key = ""
        self.calls = deque()
        self.lines = [
            "# Sandbox observations",
            "",
            GUIDE,
            "",
            f"Captured {datetime.now(ZoneInfo('Asia/Kolkata')).isoformat(timespec='seconds')} against {BASE}.",
            "Requests use JSON and bearer auth after tenant creation. Strings and sensitive numbers are replaced by types. Only the first data row is shown. AWB and PIN stand for path parameters. Each write pair uses one Idempotency-Key. The webhook uses a reserved invalid domain and is registered last.",
            "",
        ]

    async def call(self, label, path, body=None, identity=None, auth=True):
        method = "GET" if body is None else "POST"
        headers = {"Authorization": "Bearer " + self.key} if auth and self.key else {}
        if identity:
            headers["Idempotency-Key"] = identity
        self.lines.extend(
            [
                f"### {method} {label}",
                "",
                "Request "
                + (
                    "`" + compact(shape(body)) + "`"
                    if body is not None
                    else "has no body."
                ),
                "",
            ]
        )
        for i in range(6):
            if len(self.calls) >= 27:
                await asyncio.sleep(
                    max(0, self.calls.popleft() + 61 - time.monotonic())
                )
            self.calls.append(time.monotonic())
            delay = 2**i * 0.3 + random.random() * 0.2
            try:
                res = await self.http.request(
                    method, "/v1/" + path, json=body, headers=headers
                )
                try:
                    data = res.json()
                except ValueError:
                    data = None
                retry = res.headers.get("Retry-After", "")
                note = f" Retry-After {retry}" if retry.isdecimal() else ""
                self.lines.extend(
                    [f"HTTP {res.status_code}{note} `{compact(shape(data))}`", ""]
                )
                print(method, label, res.status_code, flush=True)
                if res.status_code == 429:
                    delay = max(delay, float(retry) if retry.isdecimal() else 60)
                elif res.status_code < 500:
                    return res.status_code, data
            except httpx.TransportError:
                self.lines.extend(["Transport failure.", ""])
            await asyncio.sleep(delay)
        raise RuntimeError("Sandbox retries exhausted")

    async def run(self):
        _, tenant = await self.call(
            "sandbox/tenants", "sandbox/tenants", {"name": "NDR contract probe"}
        )
        self.key = tenant["api_key"]
        await self.call("ndr without bearer", "ndr", auth=False)
        query = "ndr?status=open&page=1&per_page=50"
        _, page = await self.call(query, query)
        rows = page["data"]
        _, fresh = await self.call(
            "sandbox/ndr",
            "sandbox/ndr",
            {
                "reason_code": "CUSTOMER_NOT_REACHABLE",
                "language": "en",
                "customer_name": "Pilot",
            },
        )
        await self.call("ndr?awb=AWB", "ndr?awb=" + fresh["awb"])
        await self.call("shipments/UNKNOWN", "shipments/UNKNOWN")
        for pin in ("560038", "999999", "12345"):
            await self.call(
                "pincodes/PIN ("
                + (
                    "known"
                    if pin == "560038"
                    else "unknown"
                    if len(pin) == 6
                    else "short"
                )
                + ")",
                "pincodes/" + pin,
            )
        today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        day = today + timedelta(days=1)
        if day.weekday() == 6:
            day += timedelta(days=1)
        actions = [
            (
                fresh,
                "reattempt",
                {"date": day.isoformat(), "slot": "evening", "note": "probe"},
            ),
            (
                rows[0],
                "address",
                {
                    "line1": "House 4, Pilot Street",
                    "city": "Bengaluru",
                    "landmark": "Test park",
                    "pincode": "560038",
                },
            ),
            (rows[1], "payment-mode", {"mode": "prepaid"}),
            (rows[2], "rto", {"reason": "Customer confirmed"}),
            (rows[3], "opt-out", {}),
        ]
        invalid = [
            (
                rows[4],
                "reattempt",
                {
                    "date": (today + timedelta(days=5)).isoformat(),
                    "slot": "morning",
                    "note": "probe",
                },
            ),
            (rows[5], "address", {**actions[1][2], "pincode": "999999"}),
        ]
        for row, action, body in invalid + actions:
            awb = row["awb"]
            path = f"shipments/{awb}/{action}"
            label = f"shipments/AWB/{action}"
            key = operation_id(self.key, awb, row["ndr_id"], action, body)
            if row in rows[4:6]:
                await self.call(label + " invalid input", path, body, key)
                continue
            first = await self.call(label, path, body, key)
            repeat = await self.call(label + " replay", path, body, key)
            _, shipment = await self.call(
                "shipments/AWB after " + action, "shipments/" + awb
            )
            self.lines.extend(
                [
                    f"Same status and JSON on replay: {first == repeat}. Timeline entries including original failure: {len(shipment['timeline'])}.",
                    "",
                ]
            )
        await self.call(
            "ndr?status=closed&page=1&per_page=50",
            "ndr?status=closed&page=1&per_page=50",
        )
        await self.call(
            "webhooks", "webhooks", {"url": "https://example.invalid/webhooks/tms"}
        )
        OUT.write_text("\n".join(self.lines), encoding="utf-8")


async def main():
    logging.disable(logging.CRITICAL)
    async with httpx.AsyncClient(base_url=BASE, timeout=12) as http:
        await Probe(http).run()


if __name__ == "__main__":
    asyncio.run(main())
