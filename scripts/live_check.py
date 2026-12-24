"""Check a deployed service from outside, on fresh disposable sandbox tenants.

    uv run python -m scripts.live_check https://HOST --confirm-writes

It makes real sandbox writes and never uses the deployment's own TMS tenant, except
with --webhook, which registers HOST with that tenant and creates one test shipment.
Optional secrets come from the environment and are never printed: AGENT_TOKEN,
VIEWER_TOKEN, and for --webhook TMS_API_KEY and WEBHOOK_TOKEN.
--restart-command runs between one proposal and its confirmation.
"""

import argparse
import asyncio
import os
import shlex
import sys
import time
import uuid
from datetime import datetime, timedelta

import httpx

from app.agent.machine import IST
from app.tms.client import BASE

HOOK = "/api/eval/conversations"
results = []


def note(ok, name, detail=""):
    results.append(ok)
    print("PASS" if ok else "FAIL", name, f"· {detail}" if detail else "", flush=True)


async def retry(call):
    """The sandbox fails at random and limits each key."""
    for _ in range(8):
        response = await call()
        if response.status_code != 429 and response.status_code < 500:
            break
        await asyncio.sleep(min(20, float(response.headers.get("Retry-After", 1))))
    return response.raise_for_status().json()


async def tenant(tms):
    made = await retry(lambda: tms.post("sandbox/tenants", json={"name": "Live check"}))
    return made["api_key"]


async def shipment(tms, key, reason, language):
    made = await retry(
        lambda: tms.post(
            "sandbox/ndr",
            headers={"Authorization": "Bearer " + key},
            json={
                "reason_code": reason,
                "language": language,
                "customer_name": "Pilot",
            },
        )
    )
    return made["awb"]


async def read(tms, key, awb):
    return await retry(
        lambda: tms.get("shipments/" + awb, headers={"Authorization": "Bearer " + key})
    )


async def public(web, host):
    for path in ("/", "/ops"):
        page = await web.get(path)
        note(page.status_code == 200 and 'id="root"' in page.text, f"page {path}")
    asset = page.text.split('src="')[-1].split('"')[0]
    note((await web.get(asset)).status_code == 200, "page script loads")
    health = await web.get("/api/health")
    note(health.json() == {"status": "ready"}, "health ready")
    secure = all(
        h in health.headers
        for h in ("strict-transport-security", "content-security-policy")
    )
    note(secure, "HSTS and content policy sent")
    plain = await web.get(f"http://{host}/")
    note(
        plain.status_code in (301, 308)
        and plain.headers["location"].startswith("https://"),
        "plain HTTP redirects to HTTPS",
        str(plain.status_code),
    )
    for path in ("/openapi.json", "/docs"):
        note((await web.get(path)).status_code == 404, f"{path} is not public")
    large = await web.post(HOOK, content=b"x" * 100_000)
    note(large.status_code == 413, "oversized request refused", str(large.status_code))
    bad = await web.post("/webhooks/tms", json={"awb": "A"})
    note(bad.status_code == 401, "webhook without its token refused")


async def operations(web):
    paths = ("conversations", "queue", "pilot")
    for name, headers in (("no", {}), ("a wrong", {"Authorization": "Bearer nope"})):
        codes = [
            (await web.get("/api/ops/" + p, headers=headers)).status_code for p in paths
        ]
        note(codes == [401] * 3, f"operations with {name} token refused", str(codes))
    for role in ("VIEWER", "AGENT"):
        if not (token := os.getenv(role + "_TOKEN")):
            print("SKIP", role.lower(), "sign-in, no token given")
            continue
        auth = {"Authorization": "Bearer " + token}
        listing = await web.get("/api/ops/conversations", headers=auth)
        note(listing.status_code == 200, f"{role.lower()} can read the desk")
        denied = await web.post(
            "/api/ops/queue/" + "0" * 64, headers=auth, json={"action": "check"}
        )
        note(denied.status_code == 403, f"{role.lower()} cannot act on TMS requests")
        if role == "VIEWER" and (rows := listing.json()["items"]):
            act = await web.post(
                "/api/ops/conversations/" + rows[0]["id"],
                headers=auth,
                json={"action": "take"},
            )
            note(act.status_code == 403, "viewer cannot take over a case")


async def journey(web, tms, action, language, reason, text, yes, check, command=None):
    name = f"{action} in {language}"
    key = await tenant(tms)
    awb = await shipment(tms, key, reason, language)
    began = time.monotonic()
    opened = await web.post(HOOK, json={"awb": awb, "tms_api_key": key})
    body = opened.raise_for_status().json()
    shape = set(body) == {"conversation_id", "messages"} and body["messages"]
    note(bool(shape), f"{name}: start hook", f"{time.monotonic() - began:.1f}s")
    path = f"{HOOK}/{body['conversation_id']}/messages"

    async def say(words):
        start = time.monotonic()
        reply = await web.post(path, json={"text": words})
        return reply.raise_for_status().json()["messages"], time.monotonic() - start

    before = await read(tms, key, awb)
    replies, _ = await say(text)
    if yes:
        same = await read(tms, key, awb) == before
        note(bool(replies) and same, f"{name}: asks first, nothing written")
        if command:
            start = time.monotonic()
            done = await asyncio.create_subprocess_exec(
                *shlex.split(command),
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.sleep(1)
            note(
                (await web.get("/api/health")).status_code == 200,
                "a request during the restart is answered",
                f"{time.monotonic() - start:.1f}s",
            )
            note(
                await done.wait() == 0,
                "app restarted",
                f"{time.monotonic() - start:.1f}s",
            )
        replies, took = await say(yes)
        after = await read(tms, key, awb)
        note(
            check(after) and bool(replies),
            f"{name}: written and read back",
            f"{after['status']}, reply {took:.1f}s",
        )
    else:
        after = await read(tms, key, awb)
        note(check(after) and len(replies) == 1, f"{name}: applied, one reply")
        note((await say("yes"))[0] == [], f"{name}: silent afterwards")


async def webhook(web, tms):
    key, secret = os.environ["TMS_API_KEY"], os.environ["WEBHOOK_TOKEN"]
    address = str(
        web.base_url.join("/webhooks/tms").copy_with(params={"token": secret})
    )
    await retry(
        lambda: tms.post(
            "webhooks",
            headers={"Authorization": "Bearer " + key},
            json={"url": address},
        )
    )
    awb = await shipment(tms, key, "CUSTOMER_NOT_REACHABLE", "en")
    start = time.monotonic()
    auth = {"Authorization": "Bearer " + os.environ["VIEWER_TOKEN"]}
    while time.monotonic() - start < 90:
        found = await web.get("/api/ops/conversations", headers=auth, params={"q": awb})
        if found.json()["count"]:
            # Polling can find it too. Only the server log proves who was first.
            print(
                f"INFO case arrived after {time.monotonic() - start:.0f}s. Count"
                " 'Webhook accepted' in the app log to confirm the TMS sent it"
            )
            return
        await asyncio.sleep(3)
    print("INFO no case within 90s. The sandbox may not have sent the webhook")


async def main(args):
    web_args = {"verify": not args.insecure, "timeout": 60}
    host = httpx.URL(args.url).host
    tomorrow = datetime.now(IST).date() + timedelta(days=1)
    sunday = tomorrow.weekday() == 6
    day = tomorrow + timedelta(days=int(sunday))
    booked = {"date": day.isoformat(), "slot": "evening"}
    async with (
        httpx.AsyncClient(base_url=args.url, **web_args) as web,
        httpx.AsyncClient(base_url=BASE, timeout=30) as tms,
    ):
        await public(web, host)
        await operations(web)
        fake = await web.post(
            HOOK, json={"awb": "A1", "tms_api_key": "invalid-" + uuid.uuid4().hex}
        )
        note(fake.status_code == 502, "an invalid TMS key is refused cleanly")
        # Separate tenants, so the journeys do not share a quota.
        await asyncio.gather(
            journey(
                web,
                tms,
                "reattempt",
                "hinglish",
                "CUSTOMER_NOT_REACHABLE",
                ("parson" if sunday else "kal") + " shaam",
                "haan sahi hai",
                lambda s: s["next_attempt"] == booked,
            ),
            journey(
                web,
                tms,
                "address",
                "en",
                "ADDRESS_ISSUE",
                "The address is wrong. It is Flat 302, Shanti Apartments, near SBI ATM, pincode 560038",
                "yes",
                lambda s: s["address"]["pincode"] == "560038",
            ),
            journey(
                web,
                tms,
                "prepaid",
                "hi",
                "COD_NOT_READY",
                "नकद नहीं था। क्या मैं ऑनलाइन भुगतान कर सकता हूँ?",
                "हाँ, सही है",
                lambda s: s["payment_mode"] == "PREPAID_PENDING",
            ),
            journey(
                web,
                tms,
                "return",
                "ta",
                "CUSTOMER_REFUSED",
                "நான் இதை ஆர்டர் செய்யவில்லை. ரத்து செய்யுங்கள்.",
                "ஆம், சரி",
                lambda s: s["status"] == "RTO_CONFIRMED",
            ),
            journey(
                web,
                tms,
                "opt-out",
                "en",
                "FUTURE_DELIVERY_REQUESTED",
                "STOP",
                None,
                lambda s: s["opted_out"] is True,
            ),
        )
        if args.restart_command:
            await journey(
                web,
                tms,
                "reattempt across a restart",
                "en",
                "CUSTOMER_NOT_REACHABLE",
                ("day after tomorrow" if sunday else "tomorrow") + " evening",
                "yes",
                lambda s: s["next_attempt"] == booked,
                args.restart_command,
            )
        if args.webhook:
            await webhook(web, tms)
    print(
        f"{sum(results)}/{len(results)} checks passed at {datetime.now(IST):%d %b %Y %H:%M} IST"
    )
    return 0 if all(results) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("url")
    parser.add_argument("--confirm-writes", action="store_true", required=True)
    parser.add_argument("--webhook", action="store_true")
    parser.add_argument("--restart-command")
    parser.add_argument(
        "--insecure", action="store_true", help="local rehearsal certificate only"
    )
    sys.exit(asyncio.run(main(parser.parse_args())))
