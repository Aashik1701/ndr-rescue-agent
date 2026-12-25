"""Rewrite every saved review transcript and post-fix score from the current code.

    uv run python -m scripts.review_pack

Needs Docker and data/pack/. Every case here was already used to fix the rules, so the
scores show that nothing broke. They say nothing about new wording.

scripts/round3.py saves reviewer transcripts only on its first, unseen run, and its own
hash is part of the frozen record. So it stays as it is, and the transcripts of its
post-fix run are saved from here.
"""

import asyncio
import json
import shutil
from datetime import UTC, datetime

from scripts import blind, holdout, round3

# First scores, before any fix. The files that held them are in this commit.
FIRST = {"blind-results.json": "17/48", "blind-results-2.json": "22/48"}
FIRST_COMMIT = "c4e159a"


def label(name: str):
    path = blind.ROOT / "docs" / name
    report = json.loads(path.read_text())
    note = {
        "run": "post-fix replay of cases used for tuning, not unseen",
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "app_sha256": round3.fingerprint()["app"],
        "first_unseen_run": f"{FIRST[name]}, kept in Git at {FIRST_COMMIT}",
    }
    path.write_text(json.dumps(note | report, indent=2) + "\n")


def third_round() -> int:
    saved = {}
    execute = round3.execute

    async def keep(url, cases):
        results, transcripts, shared = await execute(url, cases)
        saved.update(transcripts)
        return results, transcripts, shared

    round3.execute = keep
    try:
        failed = round3.main("postfix")
    finally:
        round3.execute = execute
    for lang in round3.LANGS:
        shutil.rmtree(round3.PACKET / lang, ignore_errors=True)
    round3.write_packet(saved)
    return failed


def main() -> int:
    failed = asyncio.run(holdout.main())
    failed |= asyncio.run(blind.main())
    # The second round never overwrites its own files, so clear them first.
    (blind.ROOT / "docs/blind-results-2.json").unlink(missing_ok=True)
    failed |= asyncio.run(blind.main(round2=True))
    for name in FIRST:
        label(name)
    return failed | third_round()


if __name__ == "__main__":
    raise SystemExit(main())
