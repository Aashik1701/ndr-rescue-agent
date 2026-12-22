"""Explicit live sandbox journeys, with isolated local app and database."""

import argparse
import asyncio
import os
import secrets
from datetime import datetime, timedelta

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.agent.machine import IST
from app.main import app
from app.services.desk import Desk
from app.services.intake import Intake
from app.services.outbox import table
from app.tms.client import BASE
from tests.postgres import temporary_postgres

ROOT = "/api/eval/conversations"
OPS = "/api/ops/conversations"


async def journey(web, sandbox, action, lang, reason, text, yes):
    key = (
        (await sandbox.post("sandbox/tenants", json={"name": "Pilot journey"}))
        .raise_for_status()
        .json()["api_key"]
    )
    awb = (
        (
            await sandbox.post(
                "sandbox/ndr",
                headers={"Authorization": "Bearer " + key},
                json={
                    "customer_name": "Pilot",
                    "reason_code": reason,
                    "language": lang,
                },
            )
        )
        .raise_for_status()
        .json()["awb"]
    )
    svc = app.state.conversations
    svc.interval = timedelta(seconds=0.6 if action in ("silent", "opt-out") else 1800)
    intake = Intake(svc, key)
    app.state.intake = intake
    app.state.desk = Desk(svc, intake.tenant)
    auth = {"Authorization": "Bearer " + os.environ["OPS_TOKEN"]}
    if action == "reattempt":
        rows = []
        async for row in svc.tms.events(key):
            rows.append(row)
            if len(rows) == 51:
                break
        assert len({r.ndr_id for r in rows}) == 51
        print("Read 51 distinct open events across pages")
    (
        await web.post(
            "/webhooks/tms",
            headers={"X-Webhook-Token": os.environ["WEBHOOK_TOKEN"]},
            json={"event": "ndr.created", "data": {"awb": awb}},
        )
    ).raise_for_status()
    opened = (
        (await web.post(ROOT, json={"awb": awb, "tms_api_key": key}))
        .raise_for_status()
        .json()
    )
    assert not opened["messages"]
    chat = opened["conversation_id"]
    path = "/api/chat/" + chat
    detail = OPS + "/" + chat
    if action == "reattempt":
        for command in ("take", "release"):
            (
                await web.post(detail, headers=auth, json={"action": command})
            ).raise_for_status()
            if command == "take":
                assert (await web.post(path, json={"text": text})).json()[
                    "status"
                ] == "HUMAN"
    if action == "silent":
        await asyncio.sleep(7)
        case = (await web.get(path)).json()
        assert len(case["events"]) == 2 and case["status"] == "HANDOFF"
        print("PASS scheduler one reminder then handoff")
        return
    result = (await web.post(path, json={"text": text})).raise_for_status().json()

    async def operations():
        async with svc.engine.connect() as conn:
            return (
                await conn.execute(
                    select(table.c.action, table.c.status).where(
                        table.c.tenant == intake.tenant
                    )
                )
            ).all()

    if yes:
        assert result["status"] == "AWAITING_CONFIRM" and not await operations()
        (
            await web.post(ROOT + "/" + chat + "/messages", json={"text": yes})
        ).raise_for_status()
    else:
        assert result["status"] == "OPTED_OUT"
        await asyncio.sleep(4)
        assert (
            await web.post(ROOT + "/" + chat + "/messages", json={"text": "yes"})
        ).json()["messages"] == []
        assert len((await web.get(path)).json()["events"]) == 3
    assert await operations() == [(action, "confirmed")]
    roles = [e["role"] for e in (await web.get(detail, headers=auth)).json()["events"]]
    assert "tms" in roles
    assert (await web.get(OPS, headers=auth, params={"q": awb})).json()["count"] == 1
    shipment = await svc.tms.shipment(key, awb)
    if action == "address":
        assert (
            shipment.address.landmark == "SBI ATM"
            and shipment.address.pincode == "560038"
        )
    elif action == "payment-mode":
        assert shipment.payment_mode == "PREPAID_PENDING"
    elif action == "rto":
        assert shipment.status == "RTO_CONFIRMED"
    elif action == "opt-out":
        assert shipment.opted_out
    else:
        assert shipment.status == "REATTEMPT_SCHEDULED"
    print("PASS", action, "confirmed and read back", flush=True)


async def main():
    when = "parson" if (datetime.now(IST) + timedelta(days=1)).weekday() == 6 else "kal"
    cases = [
        ("reattempt", "en", "CUSTOMER_NOT_REACHABLE", when + " shaam", "haan sahi hai"),
        (
            "address",
            "en",
            "ADDRESS_ISSUE",
            "The address is wrong. It is Flat 302, Shanti Apartments, Sector 21, near SBI ATM, pincode 560038",
            "Yes, correct",
        ),
        (
            "payment-mode",
            "hi",
            "COD_NOT_READY",
            "नकद नहीं था। क्या मैं ऑनलाइन भुगतान कर सकता हूँ?",
            "हाँ, सही है",
        ),
        (
            "rto",
            "ta",
            "CUSTOMER_REFUSED",
            "நான் இதை ஆர்டர் செய்யவில்லை. ரத்து செய்யுங்கள்.",
            "ஆம், சரி",
        ),
        ("opt-out", "en", "CUSTOMER_NOT_REACHABLE", "STOP", None),
        ("silent", "en", "CUSTOMER_NOT_REACHABLE", None, None),
    ]
    async with (
        httpx.AsyncClient(base_url=BASE, timeout=20) as sandbox,
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost"
        ) as web,
    ):
        for case in cases:
            print("Testing", case[0], flush=True)
            await journey(web, sandbox, *case)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-writes", action="store_true", required=True)
    parser.parse_args()
    if not __debug__:
        raise RuntimeError("Checks require assertions")
    with temporary_postgres() as url:
        os.environ.update(
            DATABASE_URL=url,
            OUTBOX_KEY=Fernet.generate_key().decode(),
            OPS_TOKEN=secrets.token_hex(),
            WEBHOOK_TOKEN=secrets.token_hex(),
            TMS_API_KEY="",
            MODEL_API_KEY="",
            EVAL_HOOKS="true",
            REMINDER_AFTER_MINUTES="0.01",
        )
        asyncio.run(main())
