"""The real app for browser tests, on a disposable database.

--mode mock     a TMS double with faults set through /__test__ (never in the real app)
--mode sandbox  a fresh disposable tenant on the hosted sandbox

Prints one JSON line with the address, tokens and cases once it is ready.
"""

import argparse
import asyncio
import hashlib
import json
import os
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import uvicorn
from cryptography.fernet import Fernet
from sqlalchemy import select

from tests.fake_tms import FakeTms, event
from tests.postgres import temporary_postgres

REASONS = {
    "reattempt": "CUSTOMER_NOT_REACHABLE",
    "address": "ADDRESS_ISSUE",
    "payment-mode": "COD_NOT_READY",
    "rto": "CUSTOMER_REFUSED",
    "opt-out": "FUTURE_DELIVERY_REQUESTED",
}
LANGUAGES = ("en", "hi", "hinglish", "ta")
Client = httpx.AsyncClient  # kept, because the double replaces the app's client


class Double(FakeTms):
    """Reads show every accepted change, as the sandbox does."""

    offline = False

    async def __call__(self, request):
        path = request.url.path.split("/")
        params = request.url.params
        if self.offline:
            raise httpx.ConnectError("offline")
        if path[-1] == "ndr" and "page" in params:
            rows = list(self.ndrs.values())
            end = int(params["page"]) * 50
            more = int(params["page"]) + 1 if end < len(rows) else None
            return httpx.Response(
                200, json={"data": rows[end - 50 : end], "next_page": more}
            )
        if path[-2] == "sandbox" and not self.faults:
            self.requests.append(request)
            if path[-1] == "tenants":
                return httpx.Response(201, json={"api_key": secrets.token_hex()})
            body = json.loads(request.content)
            awb = f"DEMO{len(self.ndrs)}"
            self.add(awb, body["reason_code"], body["language"], len(self.ndrs))
            # The hosted sandbox really does this.
            self.ndrs[awb]["customer"]["phone"] = "9000000000"
            return httpx.Response(201, json=self.ndrs[awb])
        response = await super().__call__(request)
        if request.method == "GET" and path[-2] == "shipments":
            state = response.json()
            for saved in self.applied.values():
                if saved["awb"] == path[-1]:
                    keys = ("address", "payment_mode", "status", "next_attempt")
                    first = event(path[-1])
                    for key in keys:
                        if saved[key] and saved[key] != first.get(key):
                            state[key] = saved[key]
            return httpx.Response(200, json=state)
        return response

    def add(self, awb, reason, lang, number):
        row = event(awb)
        row["reason_code"] = reason
        row["attempted_at"] = datetime.now(UTC).isoformat()
        row["customer"].update(phone=str(9200000000 + number), preferred_language=lang)
        self.ndrs[awb] = row


async def sandbox_cases(base):
    async with Client(base_url=base, timeout=20) as web:
        made = await web.post("sandbox/tenants", json={"name": "Browser check"})
        key = made.raise_for_status().json()["api_key"]
        web.headers["Authorization"] = "Bearer " + key
        cases = {}
        # One action for each language, then STOP last. The sandbox gives every
        # test shipment the same phone number, so STOP closes all of them.
        for lang, action in (
            ("hinglish", "reattempt"),
            ("en", "address"),
            ("hi", "payment-mode"),
            ("ta", "rto"),
            ("en", "opt-out"),
        ):
            body = {
                "reason_code": REASONS[action],
                "language": lang,
                "customer_name": "Pilot",
            }
            for _ in range(5):
                made = await web.post("sandbox/ndr", json=body)
                if made.status_code < 500:
                    break
            cases[f"{lang}/{action}"] = made.raise_for_status().json()["awb"]
    return key, cases


async def main(url, mode, port):
    from app.tms import client
    from app.tms.limit import Bucket

    tokens = {role: secrets.token_hex() for role in ("viewer", "agent", "lead")}
    names = {"viewer": "vera", "agent": "asha", "lead": "lee"}
    hook = secrets.token_hex()
    fake = Double()
    if mode == "sandbox":
        key, cases = await sandbox_cases(client.BASE)
    else:
        key, cases, number = "browser-double", {}, 0
        for lang in LANGUAGES:
            for action, reason in REASONS.items():
                number += 1
                awb = f"{lang[:2].upper()}{number:03}{action[:2].upper()}"
                cases[f"{lang}/{action}"] = awb
                fake.add(awb, reason, lang, number)
        for name in (
            "wrong",
            "lost",
            "outage",
            "offline-chat",
            "keyboard",
            "switch",
            "correct",
            "queue",
            "greeting",
            "narrow",
            "race",
            "help",
            "urgent",
            "place",
            "privacy",
            "draft",
            "address",
            "expired",
            "focus",
            "zoom",
            "unseen",
            "silent",
            "waiting",
        ):
            number += 1
            cases[name] = f"X{number:03}{name.upper()}"
            language = {"greeting": None, "zoom": "ta"}.get(name, "en")
            fake.add(cases[name], REASONS["reattempt"], language, number)
        for extra in range(45):
            fake.add(f"BULK{extra:03}", REASONS["rto"], "en", 500 + extra)
        # The double has no quota to protect, so do not wait for one.
        Bucket.seconds_per_token = 0.001

        client.httpx.AsyncClient = lambda *a, **k: Client(
            transport=httpx.MockTransport(fake)
        )
    os.environ.update(
        DATABASE_URL=url,
        OUTBOX_KEY=Fernet.generate_key().decode(),
        TMS_API_KEY=key,
        WEBHOOK_TOKEN=hook,
        MODEL_API_KEY="",
        EVAL_HOOKS="true",
        OPS_TOKEN="",
        OPS_OPERATORS=",".join(
            f"{names[role]}:{role}:{hashlib.sha256(token.encode()).hexdigest()}"
            for role, token in tokens.items()
        ),
    )
    from app.main import app
    from app.services.conversations import chats

    @app.post("/__test__")
    async def control(body: dict):
        if "faults" in body:
            fake.faults.extend(body["faults"])
        if "offline" in body:
            fake.offline = body["offline"]
        if "silence" in body:
            # Let the reminder and then the handoff fall due, without the hour of waiting.
            intake = app.state.intake
            mine = chats.c.id == UUID(body["silence"])
            for _ in range(40):
                async with intake.service.engine.begin() as conn:
                    if await conn.scalar(select(chats.c.outcome).where(mine)):
                        break
                    past = intake.service.clock() - timedelta(seconds=1)
                    await conn.execute(chats.update().where(mine).values(due=past))
                await intake.tick()
        return {
            "writes": [
                [
                    r.url.path.split("/")[-2],
                    r.url.path.split("/")[-1],
                    r.content.decode(),
                ]
                for r in fake.requests
                if r.method == "POST"
            ],
            "applied": len(fake.applied),
        }

    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error"))
    running = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.05)
        if running.done():
            await running
    origin = f"http://127.0.0.1:{port}"
    async with Client(base_url=origin, timeout=120) as web:
        for awb in cases.values():
            for _ in range(5):
                sent = await web.post(
                    "/webhooks/tms",
                    headers={"X-Webhook-Token": hook},
                    json={"event": "ndr.created", "data": {"awb": awb}},
                )
                if sent.status_code != 503:
                    break
            sent.raise_for_status()
        links = {}
        lead = {"Authorization": "Bearer " + tokens["lead"]}
        # Read from the database. Showing the link on the desk would be recorded.
        async with app.state.conversations.engine.connect() as conn:
            for name, awb in cases.items():
                found = select(chats.c.id, chats.c.ref).where(chats.c.awb == awb)
                chat, ref = (await conn.execute(found)).one()
                links[name] = {"awb": awb, "id": str(chat), "ref": str(ref)}
        if mode == "mock":
            while True:
                page = await web.get("/api/ops/conversations", headers=lead)
                if page.json()["count"] == len(fake.ndrs):
                    break
                await asyncio.sleep(0.2)
    print(
        json.dumps({"origin": origin, "mode": mode, "tokens": tokens, "cases": links}),
        flush=True,
    )
    await running


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("mock", "sandbox"), default="mock")
    parser.add_argument("--port", type=int, default=8142)
    args = parser.parse_args()
    with temporary_postgres() as database:
        asyncio.run(main(database, args.mode, args.port))
