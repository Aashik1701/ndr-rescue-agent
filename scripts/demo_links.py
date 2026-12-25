"""Print fresh customer chats to share with people who try the product.

    uv run python -m scripts.demo_links https://HOST

Each chat gets its own disposable sandbox tenant. The sandbox gives every created
shipment the same phone number, and STOP covers a whole number, so chats that share a
tenant would all end together. Anyone with a link can write in that chat.
"""

import asyncio
import sys

import httpx

from app.tms.client import BASE
from scripts.live_check import HOOK, retry, shipment, tenant

CHATS = (
    ("English, choose a new time", "CUSTOMER_NOT_REACHABLE", "en"),
    ("English, correct the address", "ADDRESS_ISSUE", "en"),
    ("Hindi, pay online or a new time", "COD_NOT_READY", "hi"),
    ("Hinglish, a declined parcel", "CUSTOMER_REFUSED", "hinglish"),
    ("Tamil, choose a new time", "FUTURE_DELIVERY_REQUESTED", "ta"),
    ("English, spare for trying STOP", "CUSTOMER_NOT_REACHABLE", "en"),
)


async def make(web, tms, reason, language) -> str:
    key = await tenant(tms)
    awb = await shipment(tms, key, reason, language)
    body = {"awb": awb, "tms_api_key": key}
    return (await retry(lambda: web.post(HOOK, json=body)))["conversation_id"]


async def main(host: str):
    async with (
        httpx.AsyncClient(base_url=host, timeout=60) as web,
        httpx.AsyncClient(base_url=BASE, timeout=30) as tms,
    ):
        chats = await asyncio.gather(*(make(web, tms, *c[1:]) for c in CHATS))
    for (name, *_), chat in zip(CHATS, chats, strict=True):
        print(f"{name}: {host}/chat/{chat}")


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].startswith("http"):
        raise SystemExit(__doc__)
    asyncio.run(main(sys.argv[1].rstrip("/")))
