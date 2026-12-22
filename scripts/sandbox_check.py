"""Explicitly book one reattempt on a fresh disposable sandbox tenant."""

import argparse
import asyncio
import os
from datetime import datetime, timedelta

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.agent.machine import IST
from app.main import app
from app.services.outbox import table
from app.tms.client import BASE
from tests.postgres import temporary_postgres


async def check():
    async with httpx.AsyncClient(base_url=BASE, timeout=20) as sandbox:
        tenant = await sandbox.post(
            "sandbox/tenants", json={"name": "Milestone six check"}
        )
        key = tenant.raise_for_status().json()["api_key"]
        sandbox.headers["Authorization"] = "Bearer " + key
        shipment = await sandbox.post(
            "sandbox/ndr",
            json={
                "reason_code": "CUSTOMER_NOT_REACHABLE",
                "language": "en",
                "customer_name": "Pilot",
            },
        )
        awb = shipment.raise_for_status().json()["awb"]
        print("Created disposable sandbox shipment")
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://localhost"
            ) as web,
        ):
            root = "/api/eval/conversations"
            opened = await web.post(root, json={"awb": awb, "tms_api_key": key})
            chat = opened.raise_for_status().json()["conversation_id"]
            path = f"{root}/{chat}/messages"
            tomorrow = datetime.now(IST).date() + timedelta(days=1)
            when = "day after tomorrow" if tomorrow.weekday() == 6 else "tomorrow"
            proposal = await web.post(path, json={"text": when + " evening"})
            reply = proposal.raise_for_status().json()["messages"]
            if not reply or "Please confirm" not in reply[0]["text"]:
                raise RuntimeError("No confirmation prompt")
            async with app.state.engine.connect() as conn:
                if await conn.scalar(select(table.c.identity)):
                    raise RuntimeError("Operation queued before consent")
            print("Both local eval routes returned 200, no operation before consent")
            response = await web.post(path, json={"text": "yes"})
            response.raise_for_status()
            async with app.state.engine.connect() as conn:
                result = (
                    await conn.execute(
                        select(table.c.action, table.c.status, table.c.attempts)
                    )
                ).one()
            print("Outbox action, status, attempts:", *result)
            if result.action != "reattempt" or result.status != "confirmed":
                raise RuntimeError("Sandbox write not confirmed")
            status = await sandbox.get("shipments/" + awb)
            data = status.raise_for_status().json()
            expected = tomorrow + timedelta(days=int(tomorrow.weekday() == 6))
            if data["next_attempt"] != {
                "date": expected.isoformat(),
                "slot": "evening",
            }:
                raise RuntimeError("Sandbox read-back mismatch")
            print("Verified next attempt:", expected, "evening", data["status"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-booking", action="store_true", required=True)
    parser.parse_args()
    with temporary_postgres() as url:
        os.environ.update(
            DATABASE_URL=url,
            OUTBOX_KEY=Fernet.generate_key().decode(),
            EVAL_HOOKS="true",
            TMS_API_KEY="",
            MODEL_API_KEY="",
        )
        asyncio.run(check())
