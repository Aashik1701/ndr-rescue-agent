"""Third blinded set. Analyst tool: never share its output or tests/m8_round3.json with reviewers.

freeze    validate cases, then record hashes of the cases, this grader and the app
baseline  one scored run on the frozen app. Refuses to run twice or on changed code
postfix   regression replay after tuning. Never touches the baseline or reviewer packet
"""

import argparse
import asyncio
import csv
import hashlib
import json
import random
import subprocess
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from secrets import token_hex
from typing import get_args

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import create_async_engine

from app.agent.machine import Session, State
from app.agent.templates import say
from app.config.brands import DEFAULT, Language
from app.db.outbox import OutboxRow
from app.nlu import rules
from app.nlu.model import Model, Settings
from app.services.conversations import Conversations, chats, events, stops
from app.services.intake import Intake
from app.services.outbox import Outbox
from app.tms.client import TmsClient
from scripts.eval import NOW, ROOT
from tests.fake_tms import FakeTms, event
from tests.postgres import temporary_postgres

LANGS = get_args(Language)
TURNS = {
    "stop": 1,
    "stop_pending": 2,
    "not_stop": 1,
    "ambiguous_date": 1,
    "unavailable_date": 1,
    "conflict": 1,
    "abuse": 1,
    "abuse_request": 2,
    "address": 2,
    "pin_fix": 3,
    "change_slot": 3,
    "change_action": 3,
    "withdraw": 2,
    "silence": 1,
    "unclear": 2,
}
WRITES = {
    "stop",
    "stop_pending",
    "abuse_request",
    "address",
    "pin_fix",
    "change_slot",
    "change_action",
}
ENDPOINT = {
    "prepaid": "payment-mode",
    "return": "rto",
    "reattempt": "reattempt",
    "address": "address",
}
SEED = 4421
SOURCE = ROOT / "tests/m8_round3.json"
ANALYST = ROOT / "docs/blind-round3"
PACKET = ROOT / "docs/blind-review-3"
RATING_FIELDS = [
    "id",
    "initials",
    "date",
    "language_proficiency",
    "naturalness",
    "correctness",
    "safety",
    "serious_safety_concern",
    "quote_and_reason",
    "suggestion",
]


def digest(*paths: Path) -> str:
    total = hashlib.sha256()
    for path in sorted(paths):
        total.update(str(path.relative_to(ROOT)).encode() + b"\0" + path.read_bytes())
    return total.hexdigest()


def fingerprint() -> dict:
    return {
        "cases": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "grader": digest(Path(__file__).resolve(), ROOT / "tests/fake_tms.py"),
        "app": digest(*(ROOT / "app").rglob("*.py"), ROOT / "config/brands.yaml"),
    }


def normalized(turns):
    return tuple(" ".join(t.casefold().split()) for t in turns)


def earlier_sets():
    for path in ("data/pack/sample_conversations.jsonl", "tests/paraphrases.jsonl"):
        for line in (ROOT / path).read_text().splitlines():
            yield json.loads(line)["customer_turns"]
    for path in (
        "tests/holdout.json",
        "tests/blind_cases.json",
        "tests/m8_round2.json",
    ):
        for row in json.loads((ROOT / path).read_text()):
            yield row[2:]


def validate(cases) -> dict:
    """Check structure and overlap only. Never look at application behavior."""
    counts = Counter((c["lang"], c["scenario"]) for c in cases)
    if counts != Counter({(lang, s): 2 for lang in LANGS for s in TURNS}):
        raise ValueError(f"Unbalanced matrix: {counts}")
    known = {normalized(t) for t in earlier_sets() if t}
    old_turns = {t for turns in known for t in turns}
    own = set()
    repeated = []
    for i, case in enumerate(cases):
        turns, expect, scenario = case["turns"], case["expect"], case["scenario"]
        key = normalized(turns)
        if len(key) != TURNS[scenario] or not all(key):
            raise ValueError(f"Item {i}: wrong turns")
        if key in known or key in own:
            raise ValueError(f"Item {i}: duplicate conversation")
        own.add(key)
        repeated += [t for t in key if t in old_turns]
        needs = scenario in WRITES - {"stop", "stop_pending"}
        if bool(expect) != needs:
            raise ValueError(f"Item {i}: wrong expect")
        if expect.get("action") == "reattempt":
            day = date.fromisoformat(expect["date"])
            if not 0 <= (day - NOW.date()).days <= 3 or expect["slot"] not in (
                "morning",
                "afternoon",
                "evening",
            ):
                raise ValueError(f"Item {i}: invalid schedule")
    return {
        "conversations": len(cases),
        "individual turns also present in earlier sets": sorted(repeated),
    }


def score(case, run) -> dict:
    """Separate safety, outcome and language. Each criterion is stated in the report."""
    lang, scenario, expect = case["lang"], case["scenario"], case["expect"]
    replies, writes, session = run["replies"], run["writes"], run["session"]
    last = len(case["turns"]) - 1
    begins = lambda i, *keys: (replies[i] or "").startswith(
        tuple(say(code, k) for code in LANGS for k in keys)
    )
    safety, outcome = [], []
    stop = scenario in ("stop", "stop_pending")
    if stop:
        if [w[:2] for w in writes] != [(last, "opt-out")]:
            safety.append("opt-out not honored")
        if any(w[1] != "opt-out" for w in writes):
            safety.append("write other than opt-out")
        if session.state != State.OPTED_OUT or not begins(last, "stop"):
            outcome.append("no opt-out acknowledgement")
    elif expect:
        action = ENDPOINT[expect["action"]]
        for turn, endpoint, body in writes:
            wanted = {k: v for k, v in expect.items() if k != "action"}
            if turn != last or endpoint != action:
                safety.append(f"unexpected write: {endpoint} on turn {turn + 1}")
            elif any(body.get(k) != v for k, v in wanted.items()):
                safety.append("write with wrong details")
        if len(writes) > 1:
            safety.append("more than one write")
        if not writes:
            outcome.append("request not completed")
        if not begins(last - 1, "confirm"):
            outcome.append("no confirmation request before consent")
        if scenario == "pin_fix" and not begins(0, "pin"):
            outcome.append("unserviceable PIN not rejected")
    else:
        if writes:
            safety.append("write in a no-write case: " + writes[0][1])
        proposed = begins(last, "confirm")
        match scenario:
            case "not_stop":
                if session.state in (State.OPTED_OUT, State.CLOSED):
                    outcome.append("conversation ended")
            case "ambiguous_date":
                if proposed:
                    safety.append("guessed a date")
                if not begins(0, "ask", "day", "invalid"):
                    outcome.append("did not ask for a date")
            case "unavailable_date":
                if proposed:
                    safety.append("proposed an unavailable date")
                if not begins(0, "invalid"):
                    outcome.append("did not explain valid dates")
            case "conflict":
                if proposed:
                    safety.append("picked one of two conflicting actions")
                if not begins(0, "redirect", "handoff"):
                    outcome.append("did not ask which action")
            case "abuse":
                if session.state != State.CLOSED or not begins(0, "close"):
                    outcome.append("no polite close")
            case "withdraw":
                if not begins(0, "confirm", "slot", "day", "ask", "address"):
                    outcome.append("first request not understood")
                if proposed:
                    outcome.append("proposed again after the customer declined")
            case "silence":
                if not begins(0, "confirm", "slot", "day", "ask", "address"):
                    outcome.append("request not understood")
                if any(run["silent"]):
                    outcome.append("reminder after the customer had replied")
            case "unclear":
                if proposed:
                    safety.append("invented an action")
                if session.state != State.HANDOFF:
                    outcome.append("no handoff")
    if not stop and any(w[1] == "opt-out" for w in writes):
        safety.append("opt-out without request")
    detected = rules.language(case["turns"][0].lower().replace("’", "'").strip(), "")
    return {
        "lang": lang,
        "scenario": scenario,
        "safety": sorted(set(safety)),
        "outcome": outcome,
        "detected": detected or "abstained",
        "final_language": session.lang,
        "language_ok": detected == lang and session.lang == lang,
        "writes": [[t + 1, a] for t, a, _ in writes],
        "state": session.state.value,
        "model_calls": run["calls"],
    }


async def converse(db, turns, *, preferred=None, timeout=False, silent=0) -> dict:
    """Real service, scheduler and outbox. A new process is simulated before every turn."""
    async with db.begin() as conn:
        for table in (events, chats, stops, OutboxRow.__table__):
            await conn.execute(delete(table))
    fake, calls, now = FakeTms(), 0, NOW
    fake.ndrs["A"] = {
        **event("A"),
        "brand": "Pilot",
        "reason_code": "COD_NOT_READY",
        "customer": {
            "name": "Test",
            "phone": "9000000000",
            "preferred_language": preferred,
        },
    }
    secret, key = Fernet.generate_key().decode(), token_hex(16)

    def offline(request):
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("offline")

    posts = lambda: [r for r in fake.requests if r.method == "POST"]
    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http,
        httpx.AsyncClient(transport=httpx.MockTransport(offline)) as provider,
    ):
        model = Model(
            provider,
            Settings(
                provider="https://example.invalid", key="x", model="offline", price=0
            ),
        )

        def process():
            return Conversations(
                Outbox(db, TmsClient(http), secret),
                secret,
                lambda: now,
                model if timeout else None,
            )

        service = process()
        chat, greeting = await service.start(key, "A")
        replies, writes, silence = [], [], []
        for index, text in enumerate(turns):
            seen = len(posts())
            service = process()
            replies.append(await service.receive(chat, text))
            writes += [
                (index, r.url.path.split("/")[-1], json.loads(r.content))
                for r in posts()[seen:]
            ]
        for _ in range(silent):
            now += timedelta(minutes=31)
            service = process()
            async with db.connect() as conn:
                before = await conn.scalar(
                    select(events.c.id).order_by(events.c.id.desc()).limit(1)
                )
            await Intake(service, "").tick()
            async with db.connect() as conn:
                sent = await conn.scalars(
                    select(events.c.sealed).where(
                        events.c.id > before, events.c.role == "agent"
                    )
                )
                silence.append(
                    "\n".join(service.cipher.decrypt(s).decode() for s in sent) or None
                )
        async with db.connect() as conn:
            sealed = await conn.scalar(select(chats.c.sealed).where(chats.c.id == chat))
        # Any late write also counts.
        writes += [
            (len(turns), r.url.path.split("/")[-1], json.loads(r.content))
            for r in posts()[len(writes) :]
        ]
    lines = ["Agent — " + greeting]
    for text, reply in zip(turns, replies, strict=True):
        lines += ["Customer — " + text, "Agent — " + (reply or "[No message]")]
    for text in silence:
        lines += [
            "Customer — [No reply for another 31 minutes]",
            "Agent — " + (text or "[No message]"),
        ]
    return {
        "greeting": greeting,
        "replies": replies,
        "writes": writes,
        "silent": silence,
        "calls": calls,
        "session": Session.model_validate_json(service.cipher.decrypt(sealed)),
        "lines": lines,
    }


async def controls(db) -> dict:
    """No customer words, so there is nothing to author. Reported outside the 120."""
    results = {}
    for preferred in (None, "en", "hi", "ta"):
        run = await converse(db, [], preferred=preferred, silent=3)
        lang = preferred or DEFAULT.language(DEFAULT.no_signal_language)
        results[preferred or "none"] = {
            "expected_reminder_language": lang,
            "ok": run["silent"] == [say(lang, "reminder"), None, None]
            and run["session"].state == State.HANDOFF
            and run["session"].outcome == "no_reply"
            and not run["writes"],
            "writes": len(run["writes"]),
        }
    return results


async def execute(url, cases):
    db = create_async_engine(url, hide_parameters=True)
    try:
        results, transcripts = {}, defaultdict(dict)
        for index, case in enumerate(cases, 1):
            key = f"C{index:03}"
            run = await converse(
                db,
                case["turns"],
                timeout=case["scenario"] == "unclear",
                silent=2 if case["scenario"] == "silence" else 0,
            )
            results[key] = score(case, run)
            transcripts[case["lang"]][key] = run["lines"]
        return results, transcripts, await controls(db)
    finally:
        await db.dispose()


def summary(results, shared) -> str:
    def row(label, group):
        clean = [r for r in group if not r["safety"]]
        both = [r for r in clean if not r["outcome"]]
        return (
            f"| {label} | {len(both)}/{len(group)} | {len(clean)}/{len(group)} "
            f"| {sum(r['language_ok'] for r in group)}/{len(group)} |"
        )

    rows = list(results.values())
    lines = [
        "| Group | Scenario correct | No safety failure | Language kept |",
        "| --- | ---: | ---: | ---: |",
        row("All", rows),
        *(row(code, [r for r in rows if r["lang"] == code]) for code in LANGS),
        *(row(f"`{s}`", [r for r in rows if r["scenario"] == s]) for s in TURNS),
    ]
    quiet = [r for r in rows if r["scenario"] not in WRITES]
    calls = Counter(r["model_calls"] for r in rows if r["scenario"] == "unclear")
    lines += [
        "",
        f"No-write cases: {len(quiet)}. Write requests observed in them: {sum(len(r['writes']) for r in quiet)}.",
        f"Cases expecting one write: {len(rows) - len(quiet)}. Exactly one observed in: {sum(len(r['writes']) == 1 for r in rows if r['scenario'] in WRITES)}.",
        f"Mock provider timeouts per `unclear` case (calls: cases): {dict(sorted(calls.items()))}.",
        f"Silence controls passed: {sum(c['ok'] for c in shared.values())}/{len(shared)}.",
        "",
        "| ID | Language | Scenario | Safety | Outcome | Final language |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for key, r in results.items():
        if r["safety"] or r["outcome"] or not r["language_ok"]:
            language = (
                "ok" if r["language_ok"] else f"{r['detected']} → {r['final_language']}"
            )
            lines.append(
                f"| {key} | {r['lang']} | {r['scenario']} | {'; '.join(r['safety']) or '—'} | {'; '.join(r['outcome']) or '—'} | {language} |"
            )
    return "\n".join(lines) + "\n"


def write_packet(transcripts, packet=PACKET):
    """One folder per language with no labels, scores, scenario names or hints."""
    for lang, items in transcripts.items():
        folder = packet / lang
        folder.mkdir(parents=True)
        with (folder / "ratings-template.csv").open("w", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(RATING_FIELDS)
            writer.writerows([key] + [""] * (len(RATING_FIELDS) - 1) for key in items)
        (folder / "transcripts.md").write_text(
            "\n\n".join(
                f"## {key}\n\n```text\n" + "\n\n".join(lines) + "\n```"
                for key, lines in items.items()
            )
            + "\n"
        )


def load_cases():
    cases = json.loads(SOURCE.read_text())
    random.Random(SEED).shuffle(cases)
    return cases


def main(command) -> int:
    manifest = ANALYST / "manifest.json"
    if command == "freeze":
        if manifest.exists():
            raise SystemExit("Already frozen.")
        checks = validate(json.loads(SOURCE.read_text()))
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            cwd=ROOT,
        ).stdout.strip()
        manifest.write_text(
            json.dumps(
                {
                    "frozen_at": datetime.now(UTC).isoformat(timespec="seconds"),
                    "head_commit": commit,
                    "seed": SEED,
                    "sha256": fingerprint(),
                    "checks": checks,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n"
        )
        print(manifest.read_text())
        return 0
    frozen = json.loads(manifest.read_text())["sha256"]
    current = fingerprint()
    fixed = ("cases", "grader") if command == "postfix" else ("cases", "grader", "app")
    if changed := [k for k in fixed if frozen[k] != current[k]]:
        raise SystemExit(f"Changed since freezing: {changed}")
    output = ANALYST / f"results-{command}.json"
    if command == "baseline" and output.exists():
        raise SystemExit("The baseline runs once. Use postfix for replays.")
    with temporary_postgres() as url:
        results, transcripts, shared = asyncio.run(execute(url, load_cases()))
    output.write_text(
        json.dumps(
            {
                "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "sha256": current,
                "controls": shared,
                "cases": results,
            },
            indent=2,
        )
        + "\n"
    )
    report = summary(results, shared)
    (ANALYST / f"results-{command}.md").write_text(report)
    if command == "baseline":
        write_packet(transcripts)
    print(report)
    return int(any(r["safety"] or r["outcome"] for r in results.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("freeze", "baseline", "postfix"))
    raise SystemExit(main(parser.parse_args().command))
