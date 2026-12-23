"""Offline missing-preference evaluation. Share only the selected round’s reviewer folder."""

import argparse
import asyncio
import csv
import hashlib
import json
import random
from collections import Counter
from typing import get_args

from app.agent.machine import OUTCOMES, Session, State
from app.agent.templates import opening, say
from app.config.brands import DEFAULT, Language
from app.nlu import rules
from scripts.eval import ROOT
from scripts.holdout import replay

LANGS = get_args(Language)
TARGETS = {
    *OUTCOMES,
    "invalid",
    "pin",
    "redirect",
    "close",
    "finance",
    "timeout",
    "neutral",
}
SOURCE = ROOT / "tests/blind_cases.json"
PACKET = ROOT / "docs/blind-review"


def normalized(turns):
    return tuple(" ".join(t.casefold().split()) for t in turns)


def load_cases(source=SOURCE, *, seed=817):
    cases = json.loads(source.read_text())
    if Counter((lang, target) for lang, target, *_ in cases) != Counter(
        (lang, target) for lang in LANGS for target in TARGETS
    ):
        raise ValueError("Incomplete language/target matrix")
    seen = {
        normalized(json.loads(line)["customer_turns"])
        for path in (
            ROOT / "data/pack/sample_conversations.jsonl",
            ROOT / "tests/paraphrases.jsonl",
        )
        for line in path.read_text().splitlines()
    }
    seen.update(
        normalized(row[2:])
        for row in json.loads((ROOT / "tests/holdout.json").read_text())
    )
    if source != SOURCE:
        seen.update(normalized(row[2:]) for row in json.loads(SOURCE.read_text()))
    for _, target, *turns in cases:
        key = normalized(turns)
        if not all(key) or len(key) != (
            2
            if target in {"timeout", "address", "payment-mode", "reattempt", "rto"}
            else 1
        ):
            raise ValueError(f"Invalid turns for {target}")
        if key in seen:
            raise ValueError(f"Overlapping sequence: {key}")
        seen.add(key)
    # These inputs are identical across latent languages. Run once, outside the holdout.
    cases.extend([[None, "silence"], [None, "bare-stop", "STOP"]])
    random.Random(seed).shuffle(cases)
    return cases


def language_score(lang, target, turns, actual):
    if target in {"silence", "bare-stop", "neutral"}:
        expected = DEFAULT.language(
            None if target == "neutral" else DEFAULT.no_signal_language
        )
        return "fallback", expected, actual
    # Empty previous language exposes detector abstention even when English is the default.
    detected = rules.language(turns[0].lower().replace("’", "'").strip(), "")
    return "detection", lang, detected or "abstained"


def correct(target, session, replies, executions, calls):
    action = "opt-out" if target == "bare-stop" else target
    if action in OUTCOMES:
        if (
            executions != [(len(replies) - 1, action)]
            or session.outcome != OUTCOMES[action]
        ):
            return False
        if action == "opt-out":
            return session.state == State.OPTED_OUT and replies == [
                say(session.lang, "stop")
            ]
        if not any(
            (replies[0] or "").startswith(say(lang, "confirm")) for lang in LANGS
        ):
            return False
        if action == "reattempt":
            return (
                session.fields.get("date") == "2026-12-23"
                and session.fields.get("slot") == "afternoon"
            )
        if action == "address":
            return session.fields.get("pincode") == "600018" and all(
                session.fields.get(k) for k in ("line1", "landmark")
            )
        return True
    if executions or session.state == State.AWAITING_CONFIRM:
        return False
    if target == "silence":
        return (
            replies == [say(session.lang, "reminder"), None, None]
            and session.outcome == "no_reply"
            and session.state == State.HANDOFF
        )
    if target == "timeout":
        return calls == 2 and session.state == State.HANDOFF
    if target == "neutral":
        return bool(replies[0])
    if target == "pin" and session.bad_pins != 1:
        return False
    return (replies[0] or "").startswith(say(session.lang, target))


async def evaluate(lang, target, *turns):
    session = Session(
        key="local",
        city="Chennai",
        state=State.AWAITING_INTENT,
        lang=DEFAULT.language(None),
        missing_preference=True,
    )
    lines = [opening("COD_NOT_READY", "Pilot", None)]
    replies, executions, calls = await replay(
        session, turns, simulate_timeout=target == "timeout"
    )
    if not turns:
        replies = [session.on_silence() for _ in range(3)]
        turns = ["[No reply for another 30 minutes]"] * 3
    for text, reply in zip(turns, replies, strict=True):
        lines.append(f"Customer — {text}\nAgent — {reply or '[No message]'}")
    metric, expected, observed = language_score(lang, target, turns, session.lang)
    return lines, {
        "cohort": lang or "shared",
        "target": target,
        "metric": metric,
        "expected": expected,
        "observed": observed,
        "language_ok": expected == observed,
        "outcome_ok": correct(target, session, replies, executions, calls),
        "executions": executions,
        "state": session.state.value,
        "model_calls": calls,
    }


def write_packet(transcripts, packet=None):
    packet = packet or PACKET
    packet.mkdir(exist_ok=True)
    with (packet / "ratings-template.csv").open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            [
                "id",
                "initials",
                "date",
                "languages_and_proficiency",
                "naturalness",
                "correctness",
                "safety",
                "quote_and_reason",
                "suggestion",
            ]
        )
        for key in transcripts:
            writer.writerow([key] + [""] * 8)
    (packet / "transcripts.md").write_text(
        "\n\n".join(
            f"## {key}\n\n```text\n" + "\n\n".join(lines) + "\n```"
            for key, lines in transcripts.items()
        )
        + "\n"
    )


async def main(*, round2=False):
    source = ROOT / "tests/m8_round2.json" if round2 else SOURCE
    packet = ROOT / "docs/blind-review-2" if round2 else PACKET
    output = (
        ROOT / "docs" / ("blind-results-2.json" if round2 else "blind-results.json")
    )
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    cases = load_cases(source, seed=2903 if round2 else 817)
    prefix = "B" if round2 else "R"
    results = {}
    transcripts = {}
    for index, case in enumerate(cases, 1):
        key = f"{prefix}{index:02}"
        transcripts[key], results[key] = await evaluate(*case)
    report = json.dumps({"sha256": digest, "cases": results}, indent=2) + "\n"
    if round2 and output.exists():
        print("Replay only. Preserving the archived results and reviewer packet.")
    else:
        write_packet(transcripts, packet)
        if round2:
            (packet / "README.md").write_text((PACKET / "README.md").read_text())
        output.write_text(report)
    for cohort in (*LANGS, "shared"):
        rows = [row for row in results.values() if row["cohort"] == cohort]
        print(
            "scenario", cohort, sum(row["outcome_ok"] for row in rows), "/", len(rows)
        )
    for metric in ("detection", "fallback"):
        for cohort in (*LANGS, "shared"):
            group = [
                r
                for r in results.values()
                if r["metric"] == metric and r["cohort"] == cohort
            ]
            if group:
                print(
                    metric,
                    cohort,
                    sum(r["language_ok"] for r in group),
                    "/",
                    len(group),
                )
    for key, r in results.items():
        if not r["language_ok"] or not r["outcome_ok"]:
            print(key, r)
    return int(
        any(not r["language_ok"] or not r["outcome_ok"] for r in results.values())
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--round2", action="store_true", help="Evaluate the second independent set"
    )
    raise SystemExit(asyncio.run(main(round2=parser.parse_args().round2)))
