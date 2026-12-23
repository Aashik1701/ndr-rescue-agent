"""Kill the real server process after the TMS commits, then start another one."""

import asyncio
import contextlib
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime

import httpx
import uvicorn
from cryptography.fernet import Fernet

from app.agent.slots import IST, available_slots
from tests.fake_tms import FakeTms

# Only the TMS address changes. Everything else is the shipped application.
SERVER = """
import sys, uvicorn
from app.tms import client
client.BASE = sys.argv[1]
uvicorn.run("app.main:app", port=int(sys.argv[2]), access_log=False)
"""


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def over_http(fake):
    async def serve(scope, receive, reply):
        body = b""
        while scope["type"] == "http":
            part = await receive()
            body += part.get("body", b"")
            if not part.get("more_body"):
                break
        url = "http://tms" + scope["path"] + "?" + scope["query_string"].decode()
        response = await fake(
            httpx.Request(scope["method"], url, headers=scope["headers"], content=body)
        )
        await reply({"type": "http.response.start", "status": response.status_code})
        await reply({"type": "http.response.body", "body": response.content})

    return serve


async def test_kill_after_commit_then_restart(engine, postgres, tmp_path):
    fake = FakeTms()
    tms_port, port = free_port(), free_port()
    server = uvicorn.Server(
        uvicorn.Config(
            over_http(fake), port=tms_port, lifespan="off", log_level="error"
        )
    )
    remote = asyncio.create_task(server.serve())
    token = "lead-token"
    env = {
        **os.environ,
        "DATABASE_URL": postgres,
        "OUTBOX_KEY": Fernet.generate_key().decode(),
        "EVAL_HOOKS": "true",
        "TMS_API_KEY": "",
        "MODEL_API_KEY": "",
        "OPS_OPERATORS": "lee:lead:" + hashlib.sha256(token.encode()).hexdigest(),
    }
    running = []

    def launch(on, log):
        args = [
            sys.executable,
            "-c",
            SERVER,
            f"http://127.0.0.1:{tms_port}/v1/",
            str(on),
        ]
        process = subprocess.Popen(args, env=env, stdout=log, stderr=log)
        running.append(process)
        return process

    async def ready(web):
        async with asyncio.timeout(20):
            while True:
                with contextlib.suppress(httpx.TransportError):
                    if (await web.get("/api/health")).is_success:
                        return
                await asyncio.sleep(0.1)

    try:
        with (tmp_path / "log").open("wb") as log:
            async with httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{port}", timeout=20
            ) as web:
                first = launch(port, log)
                await ready(web)
                opened = await web.post(
                    "/api/eval/conversations", json={"awb": "A", "tms_api_key": "k"}
                )
                chat = "/api/eval/conversations/" + opened.json()["conversation_id"]
                day, slots = next(iter(available_slots(datetime.now(IST)).items()))
                await web.post(chat + "/messages", json={"text": f"{day} {slots[-1]}"})
                fake.faults.append("stall")
                reply = asyncio.create_task(
                    web.post(chat + "/messages", json={"text": "yes"})
                )
                await asyncio.wait_for(fake.committed.wait(), 10)
                # A second copy must not serve while the first is alive.
                spare = launch(free_port(), log)
                await asyncio.sleep(3)
                assert spare.poll() is None and first.poll() is None
                spare.terminate()
                first.kill()
                first.wait(5)
                assert (await asyncio.gather(reply, return_exceptions=True))[0]
                killed = time.monotonic()
                launch(port, log)
                await ready(web)
                async with asyncio.timeout(30):
                    while True:
                        page = await web.get(
                            "/api/ops/queue",
                            headers={"Authorization": "Bearer " + token},
                        )
                        # The evaluation tenant only appears as a count here.
                        if not page.json()["other_tenants_pending"]:
                            break
                        await asyncio.sleep(0.2)
                print(f"Recovered in {time.monotonic() - killed:.1f}s")
        writes = [r for r in fake.requests if r.method == "POST"]
        assert len(writes) == 1 and fake.bookings == 1
        assert json.loads(writes[0].content)["date"] == day
        assert fake.requests[-1].method == "GET"
        assert b'"k"' not in (tmp_path / "log").read_bytes()
    finally:
        fake.release.set()
        for process in running:
            if process.poll() is None:
                process.kill()
            process.wait(5)
        server.should_exit = True
        await remote
