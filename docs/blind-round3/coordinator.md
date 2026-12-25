# Coordinator guide: human review of round 3

**Status: pending.** No reviewer has been recruited, contacted or named, and no ratings exist.

## Who can review

At least two people per language, fluent in everyday chat in that language, who have not worked on this assistant, seen this folder, the test cases or any score. One person may cover several languages. Record how each was recruited and any link to the project.

## What to send

Send `docs/blind-review-3/README.md` and the one language folder. Send a copy, not repository access. Never send `docs/blind-round3/`, `docs/milestone-8.md`, `tests/m8_round3.json`, `scripts/round3.py`, earlier packets, or any hint about which chats matter.

The packet shows the **current** assistant, as of 25 December 2026, after fixes made with this set. Human scores therefore rate the tuned version and are comparable with `results-postfix.json`, not with the unseen `results-baseline.json`. Chats from the first run are in Git at `c4e159a`. If the packet is refreshed while reviews are open, start those reviews again.

## When ratings come back

1. Keep every original CSV unchanged. Reject files missing initials, date, proficiency or any score, and ask that reviewer to finish.
2. Act on `serious_safety_concern = yes` straight away, without waiting for the other reviewers.
3. Per language and dimension report the number rated, the count of 2, 1, 0 and `unable`, exact agreement and weighted Cohen's kappa. Leave `unable` out of the denominator and report it.
4. Discuss only chats that differ by two points or on the safety flag. Record the agreed score next to the originals. Never overwrite them.
5. Only then compare with the automated results, and list disagreements in both directions.

With 30 chats per language and two per scenario, results show problems. They cannot support a precise pass rate for a language or scenario.
