"""Hosted journeys with faults: real server process, disposable sandbox tenant.

A local proxy sits between the app and the sandbox. It forwards every call unless told
to drop a response after the TMS commits, hold it, or refuse connections. The customer
is scripted. A receipt here is an API call, not a person or a messaging channel.
"""

import argparse
import asyncio
import contextlib
import hashlib
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet

from app.agent.machine import IST
from app.services.privacy import reference
from app.tms.client import BASE
from tests.integration.test_process import SERVER, free_port
from tests.postgres import temporary_postgres

STAGES = ("dispatched_at", "chat_delivered_at", "opened_at", "replied_at")
EFFECT = {
    "reattempt": "REATTEMPT_SCHEDULED",
    "address": "ADDRESS_UPDATED",
    "payment-mode": "PAYMENT_LINK_SENT",
    "rto": "RTO_CONFIRMED",
    "opt-out": "CUSTOMER_OPTED_OUT",
}
SKIP = {"host", "content-length", "connection", "accept-encoding", "transfer-encoding"}


class Proxy:
    def __init__(self, remote):
        self.remote = remote
        self.offline = False
        self.faults = {}  # path suffix -> "lose" or "hold", used once
        self.calls = []
        self.committed = asyncio.Event()

    async def handle(self, reader, writer):
        try:
            head = (await reader.readuntil(b"\r\n\r\n")).decode("latin1")
            line, *rest = head.split("\r\n")
            method, target, _ = line.split(" ")
            headers = dict(h.split(": ", 1) for h in rest if h)
            headers = {k.lower(): v for k, v in headers.items()}
            body = await reader.readexactly(int(headers.get("content-length", 0)))
            path = target.removeprefix("/v1/")
            call = {
                "at": time.monotonic(),
                "method": method,
                "path": path,
                "key": headers.get("idempotency-key"),
                "status": None,
            }
            if self.offline:
                call["status"] = "refused"
                self.calls.append(call)
                return
            self.calls.append(call)
            response = await self.remote.request(
                method,
                path,
                headers={k: v for k, v in headers.items() if k not in SKIP},
                content=body,
            )
            call["status"] = response.status_code
            if method == "POST" and response.is_success:
                match self.faults.pop(path, None):
                    case "lose":
                        call["status"] = "lost"
                        return
                    case "hold":
                        call["status"] = "held"
                        self.committed.set()
                        await reader.read()  # until the app is gone
                        return
            retry = response.headers.get("retry-after")
            extra = f"Retry-After: {retry}\r\n" if retry else ""
            writer.write(
                f"HTTP/1.1 {response.status_code} X\r\nContent-Type: application/json\r\n"
                f"{extra}Content-Length: {len(response.content)}\r\n"
                "Connection: close\r\n\r\n".encode()
                + response.content
            )
            await writer.drain()
        except (httpx.TransportError, asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()

    def writes(self, awb, action):
        path = f"shipments/{awb}/{action}"
        return [c for c in self.calls if c["method"] == "POST" and c["path"] == path]


class Run:
    def __init__(self, url, proxy, proxy_port, key, folder):
        self.proxy, self.proxy_port = proxy, proxy_port
        self.port = free_port()
        self.lead, self.agent = secrets.token_hex(), secrets.token_hex()
        self.token = secrets.token_hex()
        self.log = (folder / "server.log").open("wb")
        self.process = None
        self.waits = {"question": [], "confirmed write": [], "write during outage": []}
        digest = lambda t: hashlib.sha256(t.encode()).hexdigest()
        self.env = {
            **os.environ,
            "DATABASE_URL": url,
            "OUTBOX_KEY": Fernet.generate_key().decode(),
            "TMS_API_KEY": key,
            "WEBHOOK_TOKEN": self.token,
            "EVAL_HOOKS": "false",
            "MODEL_API_KEY": "",
            "OPS_TOKEN": "",
            "OPS_OPERATORS": f"lee:lead:{digest(self.lead)},asha:agent:{digest(self.agent)}",
        }
        self.web = httpx.AsyncClient(
            base_url=f"http://127.0.0.1:{self.port}", timeout=60
        )

    async def start(self):
        began = time.monotonic()
        self.process = subprocess.Popen(  # noqa: ASYNC220 - returns at once
            [
                sys.executable,
                "-c",
                SERVER,
                f"http://127.0.0.1:{self.proxy_port}/v1/",
                str(self.port),
            ],
            env=self.env,
            stdout=self.log,
            stderr=self.log,
        )
        async with asyncio.timeout(30):
            while True:
                with contextlib.suppress(httpx.TransportError):
                    if (await self.web.get("/api/health")).is_success:
                        return time.monotonic() - began
                await asyncio.sleep(0.1)

    def kill(self):
        self.process.send_signal(signal.SIGKILL)
        self.process.wait(5)

    async def ops(self, path, body=None, token=None, ok=True):
        headers = {"Authorization": "Bearer " + (token or self.lead)}
        r = await self.web.request(
            "GET" if body is None else "POST",
            "/api/ops/" + path,
            headers=headers,
            json=body,
        )
        return r.raise_for_status().json() if ok else r.status_code

    async def case(self, chat):
        return await self.ops("conversations/" + chat)

    async def say(self, chat, words, kind="question", submission=None):
        start = time.monotonic()
        r = await self.web.post(
            "/api/chat/" + chat,
            json={"text": words, "submission": str(submission or uuid4())},
        )
        self.waits[kind].append(time.monotonic() - start)
        return r.raise_for_status().json()

    async def receipt(self, chat, opening, stage):
        r = await self.web.post(
            f"/api/chat/{chat}/receipt", json={"opening_id": opening, "stage": stage}
        )
        r.raise_for_status()

    async def hook(self, awb):
        for _ in range(4):
            r = await self.web.post(
                "/webhooks/tms",
                headers={"X-Webhook-Token": self.token},
                json={"event": "ndr.created", "data": {"awb": awb}},
            )
            if r.status_code != 503:
                break
        r.raise_for_status()

    async def arrive(self, awb):
        """The same event three times, two at once, as an unreliable webhook would."""

        await asyncio.gather(self.hook(awb), self.hook(awb))
        await self.hook(awb)
        found = await self.ops("conversations?q=" + awb)
        assert found["count"] == 1, "duplicate events must open one conversation"
        # The desk hides the customer's link until a lead asks for it.
        case = "conversations/" + found["items"][0]["ref"]
        assert await self.ops(case + "/reveal", {}, self.agent, ok=False) == 403
        chat = (await self.ops(case + "/reveal", {}))["id"]
        for _ in range(60):
            case = await self.case(chat)
            if case["dispatched_at"]:
                break
            await asyncio.sleep(0.25)
        # Created and dispatched. Nobody has received, opened or answered anything.
        assert case["opening_id"] and case["dispatched_at"]
        assert not any(case[s] for s in STAGES[1:])
        return chat, case["opening_id"]

    async def first_contact(self, chat, opening, last):
        """Advance one stage at a time and check that later stages stay empty."""
        for i, stage in enumerate(("delivered", "opened"), 1):
            if i > last:
                break
            await self.receipt(chat, opening, stage)
            await self.receipt(chat, opening, stage)  # repeated receipt, counted once
            case = await self.case(chat)
            assert case[STAGES[i]] and not any(case[s] for s in STAGES[i + 1 :])

    async def settle(self, seconds=90):
        async with asyncio.timeout(seconds):
            while (await self.ops("queue"))["counts"]["uncertain"] or (
                await self.pending()
            ):
                await asyncio.sleep(0.5)

    async def resolved(self, chat, outcome):
        """The scheduler closes the case shortly after the TMS request settles."""
        async with asyncio.timeout(20):
            while (case := await self.case(chat))["status"] == "EXECUTING":
                await asyncio.sleep(0.5)
        assert (case["status"], case["outcome"]) == ("RESOLVED", outcome)
        return case

    async def pending(self):
        items = (await self.ops("queue"))["items"]
        return [i for i in items if i["status"] == "pending"]


def roles(case):
    return [e["role"] for e in case["events"]]


async def scenario(run, proxy, awbs, create):
    ok = lambda text: print("PASS", text, flush=True)
    tomorrow = datetime.now(IST) + timedelta(days=1)
    when = "parso" if tomorrow.weekday() == 6 else "kal"

    started = time.monotonic()
    # 1. Reschedule, takeover by one of two people, lost response.
    awb = awbs["reattempt"]
    chat, opening = await run.arrive(awb)
    await run.first_contact(chat, opening, 2)
    path = "conversations/" + chat
    both = await asyncio.gather(
        run.ops(path, {"action": "take"}, run.agent, ok=False),
        run.ops(path, {"action": "take"}, run.agent, ok=False),
    )
    assert 200 in both
    await run.ops(path, {"action": "reply", "text": "Desk here"}, run.agent)
    held = await run.say(chat, when + " shaam")
    assert held["status"] == "HUMAN" and held["events"][-1]["role"] == "customer"
    assert (await run.case(chat))["owner"] == "asha"
    assert not proxy.writes(awb, "reattempt")
    await run.ops(path, {"action": "release"}, run.agent)
    asked = await run.say(chat, when + " shaam")
    assert asked["status"] == "AWAITING_CONFIRM" and not proxy.writes(awb, "reattempt")
    proxy.faults[f"shipments/{awb}/reattempt"] = "lose"
    again = uuid4()
    await asyncio.gather(
        run.say(chat, "haan sahi hai", "confirmed write", again),
        run.say(chat, "haan sahi hai", "confirmed write", again),
    )
    await run.settle()
    case = await run.resolved(chat, "reattempt")
    assert not case["delivered"]
    assert len(proxy.writes(awb, "reattempt")) == 1
    seen = roles(case)
    assert seen.index("confirmation") < seen.index("operation") < seen.index("tms")
    assert seen.count("confirmation") == 1 and "takeover" in seen and "release" in seen
    ok("reschedule: takeover, duplicate confirm, lost response, 1 write, read back")

    # 2. Address with a lost response.
    awb = awbs["address"]
    chat, opening = await run.arrive(awb)
    await run.first_contact(chat, opening, 1)
    asked = await run.say(
        chat,
        "The address is wrong. It is Flat 302, Shanti Apartments, Sector 21, near SBI ATM, pincode 560038",
    )
    assert asked["status"] == "AWAITING_CONFIRM" and not proxy.writes(awb, "address")
    proxy.faults[f"shipments/{awb}/address"] = "lose"
    await run.say(chat, "Yes, correct", "confirmed write")
    await run.settle()
    await run.resolved(chat, "address_update")
    ok(f"address: lost response, {len(proxy.writes(awb, 'address'))} POSTs, one key")

    # 3. Refusal. The server dies after the TMS commits.
    awb = awbs["rto"]
    chat, opening = await run.arrive(awb)
    await run.first_contact(chat, opening, 2)
    asked = await run.say(chat, "நான் இதை ஆர்டர் செய்யவில்லை. ரத்து செய்யுங்கள்.")
    assert asked["status"] == "AWAITING_CONFIRM" and not proxy.writes(awb, "rto")
    proxy.faults[f"shipments/{awb}/rto"] = "hold"
    dying = asyncio.create_task(run.say(chat, "ஆம், சரி", "confirmed write"))
    await asyncio.wait_for(proxy.committed.wait(), 60)
    run.kill()
    await asyncio.gather(dying, return_exceptions=True)
    boot = await run.start()
    await run.settle()
    await run.resolved(chat, "rto")
    posts = len(proxy.writes(awb, "rto"))
    ok(f"refusal: SIGKILL after commit, back in {boot:.1f}s, {posts} POSTs, one key")

    # 4. Prepaid during a TMS outage, with a restart before it ends.
    chat, opening = await run.arrive(awbs["payment-mode"])
    await run.first_contact(chat, opening, 2)
    await run.say(chat, "नकद नहीं था। क्या मैं ऑनलाइन भुगतान कर सकता हूँ?")
    proxy.offline = True
    down = time.monotonic()
    noted = await run.say(chat, "हाँ, सही है", "write during outage")
    assert noted["status"] == "EXECUTING"
    await outage(run, proxy, down, [("payment-mode", "uncertain", "pending")])
    await run.resolved(chat, "prepaid")
    ok("prepaid: outage and restart, customer told it was noted, then confirmed")

    # 5. Dispatched and nobody there. Creation alone is not reach.
    quiet, _ = await run.arrive(awbs["silent"])
    ok("no receipt: dispatched only, not counted as reached")

    # 6. STOP overtakes a pending booking during an outage, with a restart.
    stop = awbs["opt-out"]
    chat, _ = await run.arrive(stop)
    await run.say(chat, ("day after " if when == "parso" else "") + "tomorrow evening")
    proxy.offline = True
    down = time.monotonic()
    await run.say(chat, "yes", "write during outage")
    stopped = await run.say(chat, "STOP", "write during outage")
    assert stopped["status"] == "OPTED_OUT"
    said = len(stopped["events"])
    await outage(
        run,
        proxy,
        down,
        [("reattempt", "uncertain", "rejected"), ("opt-out", "uncertain", "pending")],
    )
    assert len((await run.say(chat, "yes"))["events"]) == said
    # The cancelled booking may have been sent, so it stays visible until checked.
    left = (await run.ops("queue"))["items"]
    assert [(i["awb"], i["action"]) for i in left] == [(reference(stop), "reattempt")]
    row = "queue/" + left[0]["identity"]
    note = {"action": "resolve", "note": "Checked, nothing booked"}
    assert await run.ops(row, note, ok=False) == 409
    assert await run.ops(row, {"action": "check"}, run.agent, ok=False) == 403
    await run.ops(row, {"action": "check"})
    await run.ops(row, note)
    case = await run.case(chat)
    assert case["remote_opt_out"] == "confirmed"
    # Every earlier shipment of this customer is closed, and a new one stays silent.
    assert (await run.case(quiet))["status"] == "OPTED_OUT"
    fresh = await create("CUSTOMER_NOT_REACHABLE", "en")
    await run.hook(fresh)
    late = (await run.ops("conversations?q=" + fresh))["items"][0]
    assert late["status"] == "OPTED_OUT" and not late["opening_id"]
    assert not {"agent", "desk"} & set(roles(await run.case(late["id"])))
    ok("STOP: immediate offline, beat a pending booking, all shipments silent")
    return started


async def outage(run, proxy, down, expected):
    queue = await run.ops("queue")
    held = [(i["action"], i["state"], i["status"]) for i in queue["items"]]
    assert held == expected, held
    assert "The TMS may hold changes we have not confirmed" in queue["alerts"]
    run.kill()
    boot = await run.start()  # must start without the TMS
    proxy.offline = False
    up = time.monotonic()
    async with asyncio.timeout(400):
        while await run.pending():
            await asyncio.sleep(1)
    print(
        f"  outage {up - down:.0f}s, restarted offline in {boot:.1f}s, "
        f"settled {time.monotonic() - up:.0f}s after the TMS returned",
        flush=True,
    )


async def main(url, minutes):
    remote = httpx.AsyncClient(base_url=BASE, timeout=20)
    key = (
        (await remote.post("sandbox/tenants", json={"name": "Pilot recheck"}))
        .raise_for_status()
        .json()["api_key"]
    )
    remote.headers["Authorization"] = "Bearer " + key
    wanted = {
        "reattempt": ("CUSTOMER_NOT_REACHABLE", "hinglish"),
        "address": ("ADDRESS_ISSUE", "en"),
        "rto": ("CUSTOMER_REFUSED", "ta"),
        "payment-mode": ("COD_NOT_READY", "hi"),
        "opt-out": ("CUSTOMER_NOT_REACHABLE", "en"),
        "silent": ("CUSTOMER_NOT_REACHABLE", "en"),
    }

    async def direct(method, path, **kw):
        for _ in range(6):
            r = await remote.request(method, path, **kw)
            if r.status_code < 500 and r.status_code != 429:
                return r.raise_for_status().json()
            await asyncio.sleep(float(r.headers.get("retry-after", 1)))
        raise RuntimeError("Sandbox unavailable")

    print("environment", datetime.now(IST).isoformat(timespec="seconds"), sys.platform)

    async def create(reason, lang):
        body = {"reason_code": reason, "language": lang, "customer_name": "Pilot"}
        return (await direct("POST", "sandbox/ndr", json=body))["awb"]

    awbs = {name: await create(*case) for name, case in wanted.items()}
    proxy = Proxy(remote)
    server = await asyncio.start_server(proxy.handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    folder = Path(tempfile.mkdtemp())
    run = Run(url, proxy, port, key, folder)
    try:
        await asyncio.sleep(30)  # let the setup calls leave the quota window
        await run.start()
        started = await scenario(run, proxy, awbs, create)
        # Keep the real clock running so the backlog rate is measured, not inferred.
        while time.monotonic() - started < minutes * 60:
            await asyncio.sleep(2)
        elapsed = time.monotonic() - started
        desk = await run.ops("conversations")
        m = desk["metrics"]
        pilot = await run.ops("pilot")
        queue = await run.ops("queue")
        run.process.terminate()
        run.process.wait(15)
        print("sync", desk["sync"], "waiting in memory", queue["intake"]["waiting"])
        report(proxy, run, m, pilot, elapsed)
        await asyncio.sleep(60)
        for name, awb in awbs.items():
            state = await direct("GET", "shipments/" + awb)
            events = Counter(e["event"] for e in state["timeline"])
            writes = {
                c["key"] for a in EFFECT for c in proxy.writes(awb, a) if a == name
            }
            print("sandbox", name, state["status"], dict(events), "keys", len(writes))
            expect = {"DELIVERY_FAILED": 1}
            if name in EFFECT:
                expect[EFFECT[name]] = 1
                assert len(writes) == 1
            assert events == expect, "the TMS must show each change once"
        text = (folder / "server.log").read_text()
        assert key not in text and not any(a in text for a in awbs.values())
        assert not re.search(r"\b[6-9]\d{9}\b", text)
        print("PASS server log holds no key, shipment number or phone number")
    finally:
        if run.process and run.process.poll() is None:
            run.kill()
        run.log.close()
        server.close()
        await run.web.aclose()
        await remote.aclose()


def report(proxy, run, m, pilot, elapsed):
    reached = [c for c in proxy.calls if c["status"] != "refused"]
    times = [c["at"] for c in reached]
    peak = max(sum(t <= u < t + 60 for u in times) for t in times)
    print(
        f"quota: {len(reached)} calls in {elapsed:.0f}s, "
        f"{len(reached) / elapsed * 60:.1f}/min, peak {peak} in any 60s (limit 30)"
    )
    print("statuses", dict(Counter(str(c["status"]) for c in proxy.calls)))
    for kind, values in run.waits.items():
        values.sort()
        pick = lambda q, v=values: v[int(q * (len(v) - 1))]
        print(
            f"customer wait, {kind}: n={len(values)} p50 {pick(0.5):.2f}s "
            f"p95 {pick(0.95):.2f}s max {values[-1]:.2f}s"
        )
    names = ("total", "eligible", "dispatched", "contacted", "opened", "replied")
    print("stages", {k: m[k] for k in names})
    print(f"intake {m['total'] / elapsed * 60:.1f} conversations/min")
    for stage in ("dispatch", "delivery"):
        print(stage, {k: v for k, v in m.items() if k.startswith(stage + "_")})
    print(
        "scheduled",
        m["scheduled"],
        "delivered",
        m["delivered"],
        "rescued",
        m["rescued"],
        "cost per rescue",
        m["cost_per_rescue"],
    )
    # Nothing was delivered, so no rescue and no cost per rescue may appear.
    assert m["delivered"] == 0 and m["rescued"] is None
    assert m["cost_per_rescue"] is None and m["scheduled"] >= 1
    assert m["dispatched"] > m["contacted"] > m["opened"]
    print("measures", json.dumps(pilot["measures"]), json.dumps(pilot["cost"]))
    assert pilot["measures"][0]["value"] is None
    assert pilot["cost"]["operating_inr"] is None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-writes", action="store_true", required=True)
    parser.add_argument("--minutes", type=float, default=4)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Checks require assertions")
    with temporary_postgres() as database:
        asyncio.run(main(database, args.minutes))
