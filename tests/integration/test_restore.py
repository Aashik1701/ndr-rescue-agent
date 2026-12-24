"""Back up one disposable server, lose it, and restore into a different one."""

import asyncio
import subprocess
import time
from datetime import datetime, timedelta

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.agent.machine import IST
from app.services import startup
from app.services.conversations import Conversations, chats, events, stops
from app.services.intake import Intake
from app.services.outbox import Outbox, table
from app.services.restore import reconcile
from app.tms.client import TmsClient
from tests.fake_tms import FakeTms, event
from tests.postgres import docker, temporary_postgres

KEY = "restore-key"


def container(url):
    port = url.rsplit(":", 1)[1].split("/")[0]
    for line in docker("ps", "--format", "{{.ID}} {{.Ports}}").splitlines():
        if f":{port}->" in line:
            return line.split()[0]
    raise LookupError("Disposable database not found")


async def totals(engine):
    found = {}
    async with engine.connect() as conn:
        for name in (
            "conversations",
            "conversation_events",
            "tms_outbox",
            "suppressions",
            "key_check",
        ):
            found[name] = (
                await conn.execute(
                    text(
                        f"SELECT count(*), md5(string_agg(t::text, '|' ORDER BY t::text)) FROM {name} t"
                    )
                )
            ).one()
    return found


async def test_backup_restore_and_reconcile(engine, postgres, tmp_path):
    fake = FakeTms()
    for n, awb in enumerate(
        ("BOOKED", "UNCERTAIN", "STOPPED", "LATEBOOK", "LATESTOP", "QUIET", "OPEN")
    ):
        row = event(awb)
        row["customer"]["phone"] = f"90000002{n:02}"
        fake.ndrs[awb] = row
    secret = Fernet.generate_key().decode()
    now = datetime(2026, 12, 22, 10, tzinfo=IST)

    async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http:

        def service(db):
            # Throttling is tested elsewhere. Refill tokens 50 times faster here.
            client = TmsClient(http, clock=lambda: time.monotonic() * 50)
            outbox = Outbox(db, client, secret)
            return Conversations(outbox, secret, lambda: now)

        svc = service(engine)
        await startup.verify_key(engine, secret)
        ids = {awb: (await svc.start(KEY, awb))[0] for awb in fake.ndrs}
        for awb in ("BOOKED", "UNCERTAIN", "LATEBOOK", "OPEN"):
            await svc.receive(ids[awb], "tomorrow evening")
        await svc.receive(ids["BOOKED"], "yes")
        await svc.receive(ids["STOPPED"], "STOP")
        fake.faults.extend(["lost", 403])
        await svc.receive(ids["UNCERTAIN"], "yes")
        assert fake.bookings == 2

        dump = tmp_path / "rescue.dump"
        with dump.open("wb") as out:
            await asyncio.to_thread(
                subprocess.run,
                [
                    "docker",
                    "exec",
                    container(postgres),
                    "pg_dump",
                    "-U",
                    "postgres",
                    "-Fc",
                    "postgres",
                ],
                stdout=out,
                check=True,
            )
        assert secret.encode() not in dump.read_bytes()
        before = await totals(engine)

        # Everything below happens after the backup, so the backup misses it.
        await svc.receive(ids["LATEBOOK"], "yes")
        await svc.receive(ids["LATESTOP"], "STOP")
        now += timedelta(minutes=31)
        await svc.receive(ids["OPEN"], "hmm")
        await Intake(svc, "").tick()
        writes = sum(r.method == "POST" for r in fake.requests)

        with temporary_postgres() as spare:
            target = container(spare)
            docker("exec", target, "createdb", "-U", "postgres", "restored")
            with dump.open("rb") as source:
                await asyncio.to_thread(
                    subprocess.run,
                    [
                        "docker",
                        "exec",
                        "-i",
                        target,
                        "pg_restore",
                        "-U",
                        "postgres",
                        "--exit-on-error",
                        "--no-owner",
                        "--no-privileges",  # as in the runbook, the login may not exist yet
                        "-d",
                        "restored",
                    ],
                    stdin=source,
                    check=True,
                )
            db = create_async_engine(spare.rsplit("/", 1)[0] + "/restored")
            try:
                assert await totals(db) == before
                with pytest.raises(RuntimeError):
                    await startup.verify_key(db, Fernet.generate_key().decode())
                await startup.verify_key(db, secret)

                svc = service(db)
                fake.faults.append(403)
                first = await reconcile(svc)
                assert first["unreadable"] == 1
                await reconcile(svc)
                again = await reconcile(svc)
                assert again["opted_out"] == again["handed_over"] == 0
                async with db.connect() as conn:
                    state = dict(
                        (await conn.execute(select(chats.c.awb, chats.c.status))).all()
                    )
                    assert (
                        await conn.scalar(select(func.count()).select_from(stops)) == 2
                    )
                assert state["LATEBOOK"] == state["QUIET"] == "HANDOFF"
                assert state["LATESTOP"] == state["STOPPED"] == "OPTED_OUT"
                assert state["BOOKED"] == "RESOLVED"

                async with db.begin() as conn:
                    await conn.execute(table.update().values(due=func.now()))
                intake = Intake(svc, "")
                await svc.outbox.drain()
                await intake.tick()
                for awb in ("LATEBOOK", "LATESTOP", "STOPPED"):
                    await svc.receive(ids[awb], "yes")
                await svc.receive(ids["LATEBOOK"], "day after tomorrow morning")
                await svc.receive(ids["LATEBOOK"], "yes")
                async with db.connect() as conn:
                    left = (await conn.scalars(select(table.c.status))).all()
                    reminders = await conn.scalar(
                        select(func.count())
                        .select_from(events.join(chats))
                        .where(chats.c.awb == "QUIET", events.c.role == "agent")
                    )
                assert set(left) == {"confirmed"} and reminders == 1
                assert sum(r.method == "POST" for r in fake.requests) == writes
                assert fake.bookings == 3
            finally:
                await db.dispose()
