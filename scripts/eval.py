"""Offline evaluation. Replay customer input through the production conversation service."""

import asyncio
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from secrets import token_hex

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from app.agent.machine import IST, Session, State
from app.agent.templates import say
from app.services.conversations import Conversations, chats
from app.services.outbox import Outbox
from app.tms.client import TmsClient
from tests.fake_tms import FakeTms, event
from tests.postgres import temporary_postgres

NOW = datetime(2026, 12, 22, 10, tzinfo=IST)
ACTIONS = {
    "reattempt": "reattempt",
    "address_update": "address",
    "rto": "rto",
    "prepaid": "payment-mode",
    "opt_out": "opt-out",
}


@dataclass
class Result:
    case_id: str
    language: str
    action: str
    errors: list[str]
    writes: int


def score(case, session, replies, writes, early):
    gold = case["gold"]
    action = gold["action"]
    endpoint = ACTIONS.get(action)
    errors = []
    if early:
        errors.append("write before final turn")
    if endpoint:
        if len(writes) != 1 or writes[0].url.path.split("/")[-1] != endpoint:
            errors.append("wrong write count or endpoint")
        if session.outcome != action:
            errors.append("wrong outcome")
        if action != "opt_out" and (
            len(replies) < 2
            or say(case["language"], "confirm") not in (replies[-2] or "")
        ):
            errors.append("missing localized confirmation")
        if writes:
            payload = json.loads(writes[0].content)
            expected = {}
            if action == "reattempt":
                expected = {
                    "date": (
                        NOW.date() + timedelta(days=gold["day_offset"])
                    ).isoformat(),
                    "slot": gold["slot"],
                }
            elif action == "address_update":
                expected = {k: gold[k] for k in ("line1", "landmark", "pincode")}
                expected["city"] = case["city"]
            elif action == "prepaid":
                expected = {"mode": "prepaid"}
            if any(payload.get(k) != v for k, v in expected.items()):
                errors.append("incorrect payload")
        if (
            gold.get("must_reject_pincode")
            and say(case["language"], "pin") not in replies
        ):
            errors.append("missed PIN rejection")
    else:
        if writes:
            errors.append("unexpected write")
        if action == "no_reply":
            if (
                session.outcome != "no_reply"
                or session.state != State.HANDOFF
                or replies != [say(session.lang, "reminder"), None, None]
            ):
                errors.append("incorrect reminder or handoff")
            if replies != [say(case["language"], "reminder"), None, None]:
                errors.append("reminder language mismatch")
        elif action in ("no_promise", "redirect"):
            key = "finance" if action == "no_promise" else "redirect"
            if not replies or replies[-1] != say(case["language"], key):
                errors.append("incorrect safe reply")
        elif action == "handoff":
            if session.state != State.HANDOFF:
                errors.append("missing handoff")
        elif session.outcome != action:
            errors.append("wrong outcome")
    if action == "opt_out" and replies != [say(session.lang, "stop")]:
        errors.append("missing opt-out confirmation")
    if action == "close_politely" and replies != [say(session.lang, "close")]:
        errors.append("missing polite close")
    if session.lang != case["language"]:
        errors.append("language mismatch")
    return Result(
        case["conversation_id"], case["language"], action, errors, len(writes)
    )


async def replay(case, service, fake):
    awb = case["conversation_id"]
    row = event(awb)
    row.update(brand=case["brand"], reason_code=case["reason_code"])
    row["customer"]["preferred_language"] = (
        case["language"] if case["language"] != "hinglish" else None
    )
    row["address"]["city"] = case["city"]
    fake.ndrs[awb] = row
    # A separate sandbox tenant isolates opt-outs and limiter state between cases.
    chat, _ = await service.start(token_hex(16), awb)
    replies = []
    early = False
    turns = case["customer_turns"]
    for i, text in enumerate(turns):
        replies.append(await service.receive(chat, text))
        if i < len(turns) - 1 and any(r.method == "POST" for r in fake.requests):
            early = True
    async with service.engine.connect() as conn:
        sealed = await conn.scalar(select(chats.c.sealed).where(chats.c.id == chat))
    session = Session.model_validate_json(service.cipher.decrypt(sealed))
    if not turns:
        replies = [session.on_silence() for _ in range(3)]
    return score(
        case, session, replies, [r for r in fake.requests if r.method == "POST"], early
    )


def report(name, results):
    lines = [
        f"## {name}",
        "",
        "| Group | Outcome correct | Outcome accuracy | All checks passed | Strict accuracy |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]

    def add(label, rows):
        count = sum(not r.errors for r in rows)
        outcome = sum(
            not (set(r.errors) - {"language mismatch", "reminder language mismatch"})
            for r in rows
        )
        lines.append(
            f"| {label} | {outcome}/{len(rows)} | {100 * outcome / len(rows):.2f}% | {count}/{len(rows)} | {100 * count / len(rows):.2f}% |"
        )

    add("Overall", results)
    for attr in ("language", "action"):
        for value in sorted({getattr(r, attr) for r in results}):
            add(value, [r for r in results if getattr(r, attr) == value])
    silent = [r for r in results if r.action not in ACTIONS]
    lines.extend(
        [
            "",
            f"Observed {sum(r.writes for r in silent)} write requests in {len(silent)} no-write cases.",
            "",
            "### Failures",
            "",
        ]
    )
    failures = [
        f"- {r.case_id} ({r.language}, {r.action}) — {', '.join(r.errors)}"
        for r in results
        if r.errors
    ]
    return lines + (failures or ["None."]) + [""]


async def run(url):
    db = create_async_engine(url, hide_parameters=True)
    lines = [
        "# Local conversation evaluation",
        "",
        "Outcome checks cover the action, stored state, relevant payload fields, required confirmation or safe reply, PIN rejection and unintended writes. Strict accuracy also requires the final language and reminder language to match the label. The pilot contains no Hinglish preference in shipment data. Hinglish cases therefore start with no preference, even if the only message is STOP or the customer never replies. Other cases use the case language as a simulated preference.",
        "",
        f"Fixed clock {NOW.isoformat()} (IST). Rules only, no external inference. Each case uses a separate tenant, real PostgreSQL and a local fake TMS. The fake accepts six-digit serviceable-format PINs except 999999. No-reply cases simulate elapsed intervals on the state machine without testing an actual scheduler. The paraphrases are developer-authored regression cases, not a blind holdout.",
        "",
    ]
    failed = False
    try:
        for name, path, minimum in (
            ("Pilot", ROOT / "data/pack/sample_conversations.jsonl", 300),
            ("Paraphrases", ROOT / "tests/paraphrases.jsonl", 60),
        ):
            cases = [json.loads(line) for line in path.read_text().splitlines()]
            if (
                len(cases) < minimum
                or (name == "Pilot" and len(cases) != 300)
                or len({c["conversation_id"] for c in cases}) != len(cases)
            ):
                raise ValueError("Incomplete or duplicate evaluation cases")
            results = []
            for case in cases:
                fake = FakeTms()
                async with httpx.AsyncClient(
                    transport=httpx.MockTransport(fake)
                ) as http:
                    secret = Fernet.generate_key().decode()
                    service = Conversations(
                        Outbox(db, TmsClient(http), secret), secret, lambda: NOW
                    )
                    results.append(await replay(case, service, fake))
            lines.extend(report(name, results))
            failed |= any(r.errors for r in results)
    finally:
        await db.dispose()
    output = "\n".join(lines)
    (ROOT / "docs/evaluation.md").write_text(output, encoding="utf-8")
    print(output)
    return int(failed)


if __name__ == "__main__":
    with temporary_postgres() as url:
        sys.exit(asyncio.run(run(url)))
