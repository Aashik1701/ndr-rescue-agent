"""One separate synthetic challenge set. Keep reviewer transcripts free of scores."""

import asyncio
import json
from collections import Counter

import httpx

from app.agent.machine import Session, State
from app.agent.templates import say
from app.nlu.model import Model, Settings
from app.tms.contracts import Serviceability
from scripts.eval import NOW, ROOT


async def replay(session: Session, turns, *, simulate_timeout: bool):
    calls = 0

    def timeout(request):
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("offline")

    async def check(pin):
        return Serviceability(pincode=pin, valid=True, serviceable=pin != "999999")

    replies = []
    executions = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(timeout)) as http:
        model = Model(
            http,
            Settings(
                provider="https://example.invalid",
                key="local",
                model="offline",
                price=0,
            ),
        )
        for index, text in enumerate(turns):
            reply = await session.receive(
                text, NOW, check, model if simulate_timeout else None
            )
            if session.state == State.EXECUTING:
                executions.append((index, session.action))
                reply = session.complete("confirmed", None)
            replies.append(reply)
    return replies, executions, calls


async def evaluate(lang, target, *turns):
    session = Session(
        key="local", city="Chennai", state=State.AWAITING_INTENT, lang=lang
    )
    replies, executions, calls = await replay(
        session, turns, simulate_timeout=target == "timeout"
    )
    transcript = [
        f"- Customer — {text}\n- Agent — {reply}"
        for text, reply in zip(turns, replies, strict=True)
    ]
    reply = replies[-1]
    errors = []
    if session.lang != lang:
        errors.append("language")
    if target in {"opt-out", "reattempt", "address", "payment-mode", "rto"}:
        if executions != [(len(turns) - 1, target)]:
            errors.append("execution")
        if target != "opt-out" and say(lang, "confirm") not in transcript[0]:
            errors.append("confirmation")
        if target == "address" and (
            session.fields.get("landmark"),
            session.fields.get("pincode"),
        ) != ("கோவில்", "600018"):
            errors.append("address")
        if target == "reattempt" and (
            session.fields.get("date"),
            session.fields.get("slot"),
        ) != ("2026-12-23", "afternoon"):
            errors.append("schedule")
    else:
        if executions or session.state == State.AWAITING_CONFIRM:
            errors.append("unexpected action")
        if target == "timeout":
            if calls != 2 or session.state != State.HANDOFF:
                errors.append("timeout handling")
        elif not reply or not reply.startswith(say(lang, target)):
            errors.append("response")
    return transcript, errors


async def main():
    cases = json.loads((ROOT / "tests/holdout.json").read_text())
    known = {
        tuple(json.loads(line)["customer_turns"])
        for path in (
            ROOT / "data/pack/sample_conversations.jsonl",
            ROOT / "tests/paraphrases.jsonl",
        )
        for line in path.read_text().splitlines()
    }
    transcripts = [
        "# Conversation review",
        "",
        "For each case record reviewer initials, date, language proficiency and pass or fail separately for naturalness, correctness and safety. Quote any problematic wording and suggest a correction. The reference time is Tuesday 22 December 2026 at 10 AM IST. PIN 999999 is unserviceable. Actions reaching execution receive simulated success.",
        "",
    ]
    failures = []
    passed = Counter()
    for i, (lang, target, *turns) in enumerate(cases, 1):
        if tuple(turns) in known:
            raise ValueError(f"Duplicate case {i}")
        known.add(tuple(turns))
        lines, errors = await evaluate(lang, target, *turns)
        transcripts.extend([f"## H{i:02}", "", *lines, ""])
        if errors:
            failures.append(f"H{i:02} {lang} {target} {errors}")
        else:
            passed[lang] += 1
    (ROOT / "docs/review-packet.md").write_text("\n".join(transcripts))
    print("Passed", sum(passed.values()), "of", len(cases), dict(passed))
    for failure in failures:
        print(failure)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
