import asyncio
import logging
import random
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Literal
from weakref import WeakValueDictionary

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from app.tms.contracts import Identifier, Ndr, Page, Pin, Serviceability, Shipment
from app.tms.identity import operation_id, tenant_hash
from app.tms.limit import Bucket, Priority

BASE = "https://d2fx6o52qv8n2b.cloudfront.net/v1/"
identifier = TypeAdapter(Identifier)
pin_code = TypeAdapter(Pin)


class TmsError(Exception):
    def __init__(self, code: str, retryable: bool, retry_after: float = 0):
        self.code = code
        self.retryable = retryable
        self.retry_after = retry_after
        super().__init__(code)


def retry_seconds(header: str | None) -> float:
    if header:
        if header.isdecimal():
            return float(header)
        try:
            return max(
                0, (parsedate_to_datetime(header) - datetime.now(UTC)).total_seconds()
            )
        except (ValueError, TypeError, OverflowError):
            pass
    return 60


class TmsClient:
    """One instance per process. API keys are supplied per request."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        *,
        attempts: int = 4,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        if attempts < 1:
            raise ValueError("At least one attempt is required")
        self.trace: Callable[[str, str], Awaitable[None]] | None = None
        self.http = http
        self.attempts = attempts
        self.sleep = sleep
        self.clock = clock
        self.buckets: dict[str, Bucket] = {}
        self.pins: OrderedDict[tuple[str, str], tuple[float, Serviceability]] = (
            OrderedDict()
        )
        self.pin_locks: WeakValueDictionary[tuple[str, str], asyncio.Lock] = (
            WeakValueDictionary()
        )
        # httpx logs the full URL, including AWBs and pincodes.
        for name in ("httpx", "httpcore"):
            logging.getLogger(name).setLevel(logging.WARNING)

    def bucket(self, key: str) -> Bucket:
        tenant = tenant_hash(key)
        if tenant not in self.buckets:
            self.buckets[tenant] = Bucket(self.clock)
        return self.buckets[tenant]

    async def _request[T: BaseModel](
        self,
        key: str,
        path: str,
        schema: type[T],
        priority: Priority,
        *,
        params: dict | None = None,
        body: dict | None = None,
        identity: str | None = None,
        accept: Callable[[T], bool] | None = None,
        single_attempt: bool = False,
        before_send: Callable[[], Awaitable[None]] | None = None,
        expires_at: float | None = None,
    ) -> T:
        bucket = self.bucket(key)
        headers = {"Authorization": "Bearer " + key}
        if identity:
            headers["Idempotency-Key"] = identity
        for i in range(self.attempts):
            await bucket.acquire(priority)
            if identity and self.trace:
                await self.trace(
                    identity,
                    f"{'Retry' if i else 'Request'} · POST {path.split('/')[-1]} · attempt {i + 1}",
                )
            if before_send:
                await before_send()
            error = TmsError("TRANSPORT", True)
            try:
                response = await self.http.request(
                    "POST" if body is not None else "GET",
                    BASE + path,
                    headers=headers,
                    params=params,
                    json=body,
                    follow_redirects=False,
                    timeout=6,
                )
                status = response.status_code
                if identity and self.trace:
                    await self.trace(identity, f"Response · HTTP {status}")
                if response.is_success:
                    try:
                        result = schema.model_validate_json(response.content)
                        if accept is None or accept(result):
                            return result
                        error = TmsError("UNCONFIRMED_WRITE", True)
                    except ValidationError:
                        error = TmsError("INVALID_RESPONSE", True)
                elif status == 429:
                    seconds = retry_seconds(response.headers.get("Retry-After"))
                    await bucket.cooldown(seconds)
                    error = TmsError("RATE_LIMIT", True, seconds)
                elif status >= 500:
                    error = TmsError(f"HTTP_{status}", True)
                else:
                    code = f"HTTP_{status}"
                    try:
                        observed = response.json()["error"]["code"]
                        if observed in (
                            "BAD_DATE",
                            "NOT_SERVICEABLE",
                            "UNAUTHORIZED",
                            "NOT_FOUND",
                        ):
                            code = observed
                    except (ValueError, TypeError, KeyError):
                        pass
                    raise TmsError(code, False)
            except httpx.TransportError:
                pass
            if identity and self.trace:
                await self.trace(identity, error.code)
            # Leave time to persist Retry-After when a live request cannot wait.
            if (
                expires_at is not None
                and error.retry_after >= expires_at - asyncio.get_running_loop().time()
            ):
                raise error
            if single_attempt or i + 1 == self.attempts:
                raise error
            await self.sleep(
                max(error.retry_after, 0.25 * 2**i + random.uniform(0, 0.2))
            )
        raise AssertionError("Invalid retry budget")

    async def events(
        self,
        key: str,
        status: Literal["open", "closed"] = "open",
        priority: Priority = Priority.INTAKE,
    ) -> AsyncIterator[Ndr]:
        async for batch in self.event_pages(key, status, priority):
            for row in batch.data:
                yield row

    async def event_pages(
        self,
        key: str,
        status: Literal["open", "closed"] = "open",
        priority: Priority = Priority.INTAKE,
    ) -> AsyncIterator[Page]:
        page = 1
        while True:
            result = await self._request(
                key,
                "ndr",
                Page,
                priority,
                params={"status": status, "page": page, "per_page": 50},
            )
            yield result
            if result.next_page is None:
                return
            if result.next_page <= page:
                raise TmsError("INVALID_PAGE", False)
            page = result.next_page

    async def lookup(
        self, key: str, awb: str, priority: Priority = Priority.LIVE
    ) -> Ndr:
        identifier.validate_python(awb)
        page = await self._request(key, "ndr", Page, priority, params={"awb": awb})
        for row in page.data:
            if row.awb == awb and row.status == "open":
                return row
        raise TmsError("NOT_FOUND", False)

    async def shipment(
        self, key: str, awb: str, priority: Priority = Priority.LIVE
    ) -> Shipment:
        identifier.validate_python(awb)
        result = await self._request(key, "shipments/" + awb, Shipment, priority)
        if result.awb != awb:
            raise TmsError("WRONG_SHIPMENT", False)
        return result

    async def pincode(self, key: str, pin: str) -> Serviceability:
        pin_code.validate_python(pin)
        scope = (tenant_hash(key), pin)
        async with self.pin_locks.setdefault(scope, asyncio.Lock()):
            cached = self.pins.get(scope)
            if cached and cached[0] > self.clock():
                self.pins.move_to_end(scope)
                return cached[1]
            result = await self._request(
                key, "pincodes/" + pin, Serviceability, Priority.LIVE
            )
            if result.pincode != pin:
                raise TmsError("WRONG_PINCODE", False)
            self.pins[scope] = (self.clock() + 900, result)
            if len(self.pins) > 2048:
                self.pins.popitem(last=False)
            return result

    async def send_stored(
        self,
        key: str,
        awb: str,
        ndr: str,
        action: str,
        body: dict,
        identity: str,
        priority: Priority,
        expires_at: float | None = None,
        *,
        before_send: Callable[[], Awaitable[None]] | None = None,
    ) -> Shipment:
        if operation_id(key, awb, ndr, action, body) != identity:
            raise TmsError("CORRUPT_OPERATION", False)

        def accepted(result: Shipment) -> bool:
            if result.awb != awb:
                return False
            match action:
                case "reattempt":
                    return result.matches_booking(body)
                case "address":
                    return all(
                        getattr(result.address, k, None) == v for k, v in body.items()
                    )
                case "payment-mode":
                    return result.payment_mode == "PREPAID_PENDING"
                case "rto":
                    return result.status == "RTO_CONFIRMED"
                case "opt-out":
                    return result.opted_out
                case _:
                    return False

        return await self._request(
            key,
            f"shipments/{awb}/{action}",
            Shipment,
            priority,
            body=body,
            identity=identity,
            accept=accepted,
            single_attempt=action in ("opt-out", "reattempt"),
            before_send=before_send,
            expires_at=expires_at,
        )
