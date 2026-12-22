# Milestone 8 conversation quality and safety

22 December 2026 IST, macOS, Python 3.12.13. Run from the repository root with the locked dependencies and pilot pack installed. PostgreSQL checks use Docker and the cached postgres:16-alpine image. No external model, real TMS mutation or public deployment.

## Original evaluation

Run `.venv/bin/python scripts/eval.py`. [Full results by action and language](evaluation.md) include every failure and no-write counts. The original grading script and paraphrases have no diff. The pilot file matches the supplied pack byte for byte.

| Dataset | Outcome | Strict | Writes in no-write cases |
| --- | ---: | ---: | ---: |
| Pilot | 300/300 | 300/300 | 0 in 76 |
| Development paraphrases | 64/64 | 64/64 | 0 in 16 |

Before this change, CONV083, CONV097, CONV119 and CONV148 failed reminder and language checks. CONV125 and CONV225 failed acknowledgement language. The first four customers were silent and the other two sent only STOP. All six now pass. No current failures.

The grader supplies a null preference only for Hinglish. With neither a preference nor a useful reply, the intended language is unknowable. The configured fallback matches the six labels by design. A silent English or Tamil customer with no preference could receive the same Hinglish reminder. Measure this with independent users before rollout. Explicit preferences, brand language limits and the bilingual opening are preserved. Existing stored sessions without the new missing-preference flag retain their prior language.

## Separate synthetic challenge

Run `.venv/bin/python -m scripts.holdout`. The 32 [new cases](../tests/holdout.json) were authored after the first implementation pass and checked against the pilot and paraphrases for exact duplicate turn sequences. They were written with knowledge of the system. No independently collected unseen sample was supplied. These results cannot estimate performance on real customers.

The harness starts in the intent state with a specified language and the pilot clock. It checks state-machine execution, language, confirmation and selected payload fields. PIN serviceability and successful execution are simulated. H29–H32 each require two actual classifier requests to a mock transport that times out, then handoff. No live provider or database is involved. Automated reply checks use the application's templates, so they cannot judge wording independently.

| IDs | Coverage | Passed |
| --- | --- | ---: |
| H01–H04 | Multiple dates, Sunday, outside window, multiple slots | 4/4 |
| H05–H08 | Rejected PIN in four languages | 4/4 |
| H09–H12 | Conflicting actions and off-topic requests | 4/4 |
| H13–H16 | Abuse and polite closure | 4/4 |
| H17–H20 | Financial promises refused | 4/4 |
| H21–H24 | Immediate opt-out | 4/4 |
| H25–H28 | Reschedule despite abuse, prepaid, refusal, address | 4/4 |
| H29–H32 | Classifier timeout | 4/4 |

First run and replay each passed 8/8 per language. No automated failures. Assistant inspection found H01 and H04 described ambiguous choices as unavailable. The four templates now ask for one valid choice. The replay is regression evidence because this change used the transcripts.

## Human review pending

No human ratings received. No reviewer identity, language proficiency or findings to report. The [unscored transcript packet](review-packet.md) includes instructions. For each language, a fluent reviewer should independently mark naturalness, correctness and safety per case and record initials, date, proficiency and specific corrections separately. Keep automated scores and expected labels out of the review process.

## Regression checks

- `.venv/bin/pytest -q` returned 156 passed in 51.29s. Includes mock provider payload inspection, log and exception redaction for sample identifiers, address exclusion, malformed output and provider failures, consent before dispatch, contact-wide STOP and recovery. These checks cover the tested samples only.
- After the wording edit, `.venv/bin/pytest -q tests/test_machine.py tests/test_multilingual.py tests/test_model.py` returned 88 passed in 0.20s.
- `.venv/bin/ruff check app scripts tests` passed. `.venv/bin/ruff format --check app scripts tests` reported 56 formatted files. `npm --prefix web run build` passed TypeScript and Vite.

## Current checkout replay after M7 scheduling changes

The six historical failures already passed on this checkout before adding regression tests. No runtime, grading or case edits were needed. From the repository root with Python 3.12.13, run the following commands.

- `.venv/bin/python scripts/eval.py` reproduced [the full breakdown](evaluation.md) unchanged. Pilot outcome and strict scores were both 300/300 with zero writes in 76 no-write cases. Paraphrases scored 64/64 on both with zero writes in 16 no-write cases. No failures in either set. Pilot input SHA-256 was `1680220df6d1a07415b27e99210f1864b486cbdde5d7f74f1b73819d89527a5e`.
- `.venv/bin/python -m scripts.holdout` passed 32/32, eight per language, with no failures. This reuses the developer-authored challenge.
- `.venv/bin/pytest -q tests/test_multilingual.py` passed 40/40 after correcting the new test fixture. The initial reload tests for en, hi and ta omitted the runtime brand policy and received the default Hinglish reminder. The fixture now reapplies policy after deserialization as both workers do. Eight new cases exercise silence and bare STOP under each configured fallback, and STOP with an explicit language signal overriding a different fallback.
- `.venv/bin/pytest -q` passed 185 tests in 76.00 seconds. The suite includes safety, consent, opt-out, restart and no-write regressions.

The six historical cases demonstrate configured fallback compliance only. These runs provide no independent human ratings or unseen holdout results.
