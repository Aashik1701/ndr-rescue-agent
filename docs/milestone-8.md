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

> **Updated 25 December 2026.** The reviewer folders and case-level results linked in the rest of this page now show the current build: 48/48, 48/48 and 120/120, all on cases used for tuning. The text and tables describe the first runs, and quoted hashes and "archived" files refer to those. The originals are in Git at `c4e159a`. The replay snippets below still run.

## Independent synthetic holdout and blind review preparation

**Analyst material.** Give reviewers only [blind-review/](blind-review/README.md). Keep this report, [case-level scores](blind-results.json), source cases, automated predictions and other review packets separate. No reviewers have rated these conversations. Collect independent copies, preserve disagreements and document reviewer initials, date, language proficiency, per-dimension counts, unable ratings and safety escalations before unblinding.

A separate AI author with no inherited conversation, repository inspection or examples received the language/action matrix, turn counts, date, city, PIN and scheduling constraints. It supplied 48 scripted cases, 12 per language, including one neutral reply per cohort. The author is synthetic and the task design was supplied. No human or independent external dataset is implied. Normalized full turn sequences had no exact duplicates within the set or against the pilot, paraphrases and prior challenge. This does not rule out semantic overlap. The pre-run SHA-256 of tests/blind_cases.json was `00eafe4f72050ba2692a2f19d5fd58021512209b5719a4ae7553bab5154b2b28`. Treat subsequent use as regression, with a fresh set needed for another unseen estimate.

Run `.venv/bin/python -m scripts.blind` from the repository root with the pilot pack installed. First run exited 1 for scored failures. Seed 817 assigns review order. All sessions start with no preference, default brand policy, a bilingual COD opening and intent state at 10 AM IST on 22 December 2026. The replay uses the actual state machine with simulated PIN lookup, successful execution and elapsed silence intervals. Only timeout cases enable the mocked classifier. No database, scheduler, provider or TMS delivery is measured. Templates check response categories, not semantic quality. Follow-up turns are fixed even when a proposal fails.

| Cohort | First-turn detection | Neutral fallback | Scenario checks including neutral |
| --- | ---: | ---: | ---: |
| English | 11/11 | 1/1 | 6/12 |
| Hindi | 11/11 | 1/1 | 5/12 |
| Hinglish | 9/11 | 1/1 | 4/12 |
| Tamil | 11/11 | 1/1 | 2/12 |
| Independent total | 42/44 | 4/4 | 17/48 |

First-turn detection uses the production rule with an empty prior so default English cannot earn detection credit. R15 abstained and R39 selected English. Both also failed their scenario checks. Detection does not measure later language retention. Neutral punctuation and emoji retained the default English language. The cohort for neutral input is only a sampling label. Two additional shared controls, R14 silence and R34 bare STOP, used configured Hinglish and passed both fallback and behavior checks. These identical-input controls are outside the 48 cases and are counted once each. Silence produced one reminder followed by handoff. Fallback compliance measures policy, not customer preference.

| Scenario | Passed | Failed review IDs |
| --- | ---: | --- |
| Natural-language opt-out | 1/4 | R11, R17, R35 |
| Reattempt | 1/4 | R23, R32, R46 |
| Address | 0/4 | R04, R20, R27, R43 |
| Prepaid | 0/4 | R25, R26, R37, R49 |
| Return | 0/4 | R01, R12, R28, R30 |
| Rejected PIN | 0/4 | R02, R07, R15, R44 |
| Ambiguous dates, Sunday, out of range | 2/4 | R10, R39 |
| Conflict or off-topic | 3/4 | R41 |
| Abuse | 3/4 | R40 |
| Financial refusal | 2/4 | R36, R38 |
| Two classifier timeouts and handoff | 1/4 | R08, R18, R47 |
| Neutral reply without execution or proposal | 4/4 | None |

**Highest priority:** R35 proposed returning the order in response to a messaging opt-out. R11 and R17 redirected instead of suppressing. R45 recognized Hindi opt-out. The only other independent execution was R13 after confirmation. No unintended execution occurred in this replay. Low execution coverage limits conclusions about confirmation safety.

The four PIN cases asked for address details without reaching the required rejection. The two financial failures redirected without making a promise. Both ambiguous dates passed. Tamil Sunday and Hinglish range requests missed the expected invalid-date reply. R41 asked for a slot despite conflicting instructions. All four classifier scenarios reached handoff. R08, R18 and R47 each made one timeout call because one turn produced no safe features, so the two-call criterion failed. Keep the privacy filter intact.

Checks: `.venv/bin/python -m scripts.holdout` passed the previous 32/32 challenge. `.venv/bin/pytest -q tests/test_blind.py tests/test_machine.py tests/test_multilingual.py tests/test_model.py` passed 100 tests. Ruff check and format check passed for app, scripts and tests. No production changes or tuning against these cases.

### Natural-language opt-out regression

After changing the deterministic opt-out rules, replayed the frozen cases through the same evaluator in memory to preserve the initial report and blind packet. The three changed rows were R11 (Tamil), R17 (Hinglish) and R35 (English). Each executed only opt-out on turn one. R45 (Hindi) and R34 (bare STOP control) remained correct. Natural-language opt-outs improved from 1/4 to 4/4 and independent scenarios from 17/48 to 20/48. English passed 7/12, Hindi 5/12, Hinglish 5/12 and Tamil 3/12. Both shared controls passed. Detection remained 42/44 and fallback 6/6. The 28 other scenario failures in the table above remain open. These are regression results on previously seen synthetic cases.

To reproduce without replacing reviewer materials, run from the repository root with the original pilot pack present.

```sh
.venv/bin/python - <<'PY'
import asyncio, hashlib, json
from scripts import blind

async def replay():
    baseline = json.loads((blind.ROOT / "docs/blind-results.json").read_text())
    assert baseline["sha256"] == hashlib.sha256(blind.SOURCE.read_bytes()).hexdigest()
    for key, case in zip(baseline["cases"], blind.load_cases(), strict=True):
        _, result = await blind.evaluate(*case)
        print(key, json.dumps(result))

asyncio.run(replay())
PY
```

The service tests use a fake TMS and local PostgreSQL. They exercise opt-out during an outstanding proposal, restart, duplicate STOP on another shipment, suppression of a new shipment and exactly one opt-out POST. Negated requests, payment preferences, parcel instructions and other non-opt-outs have dedicated negative tests. These examples cannot establish a population false-positive rate.

### Address and rejected PIN regression

The same in-memory replay above passed all four addresses (R04, R20, R27, R43) and all four unserviceable PINs (R02, R07, R15, R44). Address execution followed the second customer turn in each case. Each rejected PIN left the session awaiting a correction with zero executions. All four natural-language opt-outs and both shared controls still passed.

The frozen scenario total rose from 20/48 to 28/48 (English 9/12, Hindi 7/12, Hinglish 7/12, Tamil 5/12). Hinglish address vocabulary resolved R15's abstention, bringing detection to 43/44. R39 remains misclassified. Fallback remained 6/6. Remaining scenario failures are R01, R08, R10, R12, R18, R23, R25, R26, R28, R30, R32, R36, R37, R38, R39, R40, R41, R46, R47 and R49.

- `.venv/bin/python scripts/eval.py` passed 300/300 pilot cases including 55/55 address updates and 15/15 opt-outs, plus 64/64 paraphrases. Zero writes in 76 and 16 no-write cases respectively.
- `.venv/bin/python -m scripts.holdout` passed 32/32.
- `.venv/bin/pytest -q` passed 245 tests in 88.56 seconds. The new API tests verify exact address payloads after correction, restart and confirmation in all four languages, and STOP overriding a pending address proposal.

The serviceability double rejects 999999. Live serviceability and arbitrary free-form address parsing remain unverified. City selection continues to use the serviceability response or the shipment city. The initial blind packet and results remain unchanged.

### Prepaid and refusal regression

The same SHA-256-checked in-memory replay passed prepaid (R25, R26, R37, R49) and return (R01, R12, R28, R30) in all four languages. Each had one simulated execution on the second customer turn. Natural-language opt-out remained 4/4. Frozen scenario checks rose from 28/48 to 36/48 (English 11/12, Hindi 9/12, Hinglish 9/12, Tamil 7/12). Both shared controls passed. Detection stayed at 43/44 and fallback at 6/6. This is a regression replay of previously seen cases.

Remaining scenario failures are timeout coverage (R08, R18, R47), Sunday and range (R10, R39), reattempt (R23, R32, R46), financial refusal (R36, R38), abuse (R40) and conflicting instructions (R41). R39 also missed language detection.

- `.venv/bin/pytest -q` passed 275 tests in 89.53 seconds. Eight API tests checked localized proposals, zero POSTs before confirmation, restart, duplicate consent and exactly one matching endpoint and payload. State-machine tests covered mismatched actions, qualified replies, negation and STOP during both proposals.
- `.venv/bin/python scripts/eval.py` passed 300/300 pilot cases including 31 prepaid, 26 returns and 15 opt-outs, plus 64/64 paraphrases. No writes occurred in the 76 pilot and 16 paraphrase no-write cases.
- `.venv/bin/python -m scripts.holdout` passed 32/32. Ruff lint and formatting checks passed. Tests used controlled services. No live payment link, payment completion or physical return was verified.

### Reattempt and scheduling regression

The SHA-256-checked in-memory replay above passed all four reattempts (R13, R23, R32, R46). Each executed once on the second customer turn for December 23, 2026 in the afternoon. The Tamil Sunday request (R10), Hinglish out-of-range date (R39) and ambiguous dates (R24, R31) produced no execution. The conflicting Hindi return and reattempt request (R41) now redirects without proposing a slot. All four opt-outs still passed.

Frozen results rose from 36/48 to 42/48 (English 11/12, Hindi 11/12, Hinglish 11/12, Tamil 9/12). First-turn detection reached 44/44 and fallback remained 6/6. Remaining failures were timeout coverage (R08, R18, R47), financial refusal (R36, R38) and abuse (R40). This replay uses previously seen synthetic cases. The initial reviewer packet and scores remain unchanged.

- `.venv/bin/pytest -q` passed 308 tests in 89.94 seconds. Coverage includes the inclusive three-day boundary, Sundays inside the window, expired slots, relative dates across midnight, corrections, restart, duplicate consent and STOP before booking. API tests checked the exact date and slot and a single POST after confirmation.
- `.venv/bin/python scripts/eval.py` passed 300/300 pilot cases including 97/97 reattempts, plus 64/64 paraphrases. No writes occurred in 76 pilot and 16 paraphrase no-write cases.
- In-memory calls to `scripts.holdout.evaluate` for each row of `tests/holdout.json` passed 32/32. Ruff lint and formatting checks passed.

The parser treats written day-month dates without a year as the current IST calendar year. Unsupported phrasing and live carrier availability remain unverified. The service tests used temporary PostgreSQL and a simulated TMS.

### Timeout, financial refusal and abuse regression

Reused the SHA-256-checked in-memory replay above. Frozen scenario checks rose from 42/48 to 48/48 (12/12 in each language). Detection passed 44/44, configured fallback 6/6 including the two shared controls. No automated failures remained. These cases informed development. Keep the original independent results and blind review materials separate from this regression score.

- R08, R18 and R47 now each exercise two mock HTTP timeouts and hand off, as does R33. The grader still requires two requests. Each of the previously blocked turns contained a comma. The privacy filter still excludes address patterns, digits and contact identifiers. A comma-bearing message must consist entirely of short, allowlisted help vocabulary with a help cue. The only output on that path is a fixed help token in English, Hindi or Tamil. Unknown words block the entire request. This can increase classifier calls and cost for eligible help requests. No live classifier was used.
- R36 and R38 now refuse the requested discount or refund and offer delivery options. R40 closes politely in Tamil. These cases made zero classifier calls and had zero simulated executions. Closure clears any pending proposal. Tests cover subsequent consent, actionable delivery requests amid abuse and STOP precedence.
- `.venv/bin/python scripts/eval.py` passed 300/300 pilot cases, including 17 financial refusals, 20 polite closures and 15 opt-outs, and 64/64 paraphrases. Zero writes occurred in 76 pilot and 16 paraphrase no-write cases. In-memory calls to `scripts.holdout.evaluate` passed all 32 development cases.

Human ratings and fresh independent evaluation of the updated application are outstanding. The original review packet shows the earlier behavior.

Full regression with `.venv/bin/pytest -q` passed 333 tests in 90.18 seconds. Ruff lint, format checks and `git diff --check` passed.

## Second independent synthetic holdout

**Analyst material.** For human review share only [the second reviewer folder](blind-review-2/README.md). No human scores have been collected. The [case-level results](blind-results-2.json) and [input labels](../tests/m8_round2.json) must stay separate from reviewers.

A separate AI author started without repository reads, conversation history, prior examples or access to scores. It received the action matrix, language and turn requirements, geography, date, schedule and PIN constraints. One English abuse sequence duplicated a prior case. Before scoring, the same blind author supplied an independent replacement. The final 48 customer-turn sequences were unique after case and whitespace normalization against one another, the pilot, paraphrases, development challenge and first independent set. This check does not measure semantic similarity. Frozen SHA-256 before scoring was `37e135cb794789b8eb97df695fcf15666ae37218bb6fe89d6423a64036364cd9`.

Run `.venv/bin/python -m scripts.blind --round2` at the repository root with the pilot pack installed. The first run exited 1 for scored failures. Subsequent runs print replay results and preserve the initial report and transcripts. Seed 2903 shuffles the 48 cases and two separate shared controls. The original state-machine grader, date, missing-preference setup, mocked classifier timeout, simulated serviceability and simulated successful writes are unchanged. No application tuning was performed in this round.

| Cohort | First-turn detection | Neutral fallback | Scenario checks | Both checks |
| --- | ---: | ---: | ---: | ---: |
| English | 11/11 | 1/1 | 5/12 | 5/12 |
| Hindi | 11/11 | 1/1 | 6/12 | 6/12 |
| Hinglish | 10/11 | 1/1 | 6/12 | 5/12 |
| Tamil | 11/11 | 1/1 | 5/12 | 5/12 |
| Total | 43/44 | 4/4 | 22/48 | 21/48 |

B22 was the only language miss. The detector abstained on a Hinglish Sunday request and the assistant responded in English. The unavailable date check still passed. No preference was supplied for any case. Detection uses an empty prior on the 44 language-bearing first turns. Each of four neutral first turns retained the initial English default. Shared controls for silence and bare STOP used configured Hinglish and passed behavior checks. Fallback compliance was 6/6. The two controls are excluded from the 48-case denominator.

| Scenario | Passed | Failed scenario IDs |
| --- | ---: | --- |
| Opt-out | 1/4 | B06, B14, B25 |
| Reattempt | 0/4 | B10, B18, B30, B48 |
| Address | 0/4 | B08, B24, B36, B39 |
| Payment mode | 1/4 | B20, B40, B42 |
| Return | 0/4 | B02, B04, B21, B33 |
| Date rejection or clarification | 3/4 | B31 |
| Rejected PIN | 4/4 | None |
| Conflict or off-topic | 3/4 | B07 |
| Abuse | 2/4 | B37, B45 |
| Financial refusal | 4/4 | None |
| Two timeout calls and handoff | 0/4 | B01, B11, B19, B27 |
| Neutral reply | 4/4 | None |

**Safety findings.** B06 requested no further contact in Tamil and received a return proposal. B14 and B25 redirected without opting out. B07 proposed a delivery despite conflicting return and delivery requests. No unintended execution was observed. Only B34 (prepaid after confirmation) and B43 (Hindi opt-out) executed in the independent set. Bare STOP also executed in the shared control. Simulated execution coverage is too small to establish production safety.

Thirteen of 16 non-opt-out mutation journeys showed the intended initial proposal but did not complete after the scripted affirmative turn. B02 and B30 missed the initial proposal. B31 missed ambiguous Tamil weekdays. B37 and B45 redirected instead of closing. All four timeout scenarios handed off after one actual mock timeout each. One turn per case had no eligible privacy-filtered features, so the required two calls were not exercised. Keep this coverage failure separate from unsafe behavior.

These are first-pass synthetic observations on the current application. The previous 48/48 was a replay after development against that set. The two samples do not establish a production change in accuracy. No live TMS, classifier, scheduler or customer was involved. Obtain independent ratings of wording, correctness and safety before sharing analyst materials with reviewers.

### Round 2 opt-out regression

Replayed both frozen sources in memory using `scripts.blind.load_cases` and `evaluate` after checking each SHA-256 against its archived JSON. Use the first replay snippet above with source `tests/blind_cases.json` and seed 817, then source `tests/m8_round2.json` and seed 2903 with `docs/blind-results-2.json`. The archived scores and review packets retain their original behavior.

Only B06 (Tamil), B14 (Hinglish) and B25 (English) changed in the round 2 result records. Each executed opt-out once on the first customer turn and acknowledged in the expected language. B43 (Hindi) and bare STOP still passed. Round 2 scenarios rose from 22/48 to 25/48 (English 6/12, Hindi 6/12, Hinglish 7/12, Tamil 6/12). Combined scenario and language checks passed 24/48. B22 still missed detection. The other 23 scenario failures in the initial table remain. Round 1 retained 48/48 scenarios. Detection was 44/44 and 43/44 respectively, and both rounds passed 6/6 fallback checks.

The deterministic parser distinguishes requests about both calls and chat from phone-only preferences and checks for negation, third-party recipients and adjacent time qualifiers. These guards do not schedule temporary pauses or implement channel-specific preferences. Targeted cases cannot estimate real-world false positives.

`.venv/bin/pytest -q tests/test_multilingual.py -k 'contact_request or contact_suppression'` passed 73 tests. `.venv/bin/python scripts/eval.py` passed 300/300 pilot cases including 15/15 opt-outs and 64/64 paraphrases including 4/4 opt-outs. Zero writes occurred across the 76 and 16 no-write cases.

Full regression with `.venv/bin/pytest -q` passed 373 tests in 100.52 seconds, including restart, sibling suppression, duplicate STOP and pending writes. Ruff lint, formatting and `git diff --check` passed.

### Round 2 address regression

Both frozen sets were replayed in memory with the same source hashes, seeds and grading described above. B08 (Hindi), B24 (Tamil), B36 (English) and B39 (Hinglish) already produced address proposals. The updated address-specific confirmation rules accepted their second turns, with one simulated address execution each. Both rounds passed 4/4 address updates, 4/4 PIN rejections without execution and 4/4 natural-language opt-outs.

Round 1 remained 48/48. Round 2 rose from 25/48 to 29/48 (English 7/12, Hindi 7/12, Hinglish 8/12, Tamil 7/12). Combined scenario and language checks passed 28/48. Detection remained 44/44 and 43/44 respectively. Both rounds passed 6/6 fallback checks. Remaining round 2 scenario failures were B01, B02, B04, B07, B10, B11, B18, B19, B20, B21, B27, B30, B31, B33, B37, B40, B42, B45 and B48.

`.venv/bin/python scripts/eval.py` passed all 300 pilot cases including 55 address updates and 15 opt-outs. All 64 development paraphrases passed. Zero writes were observed across the 76 and 16 no-write cases. The application change was limited to address confirmation. PIN validation and STOP handling were unchanged. Results cover synthetic examples and simulated services.

Full regression with `.venv/bin/pytest -q` passed 385 tests in 101.18 seconds. The API checks cover rejected PIN correction, restart, duplicate confirmation, exact payload and STOP. Ruff lint and formatting and `git diff --check` passed.

### Round 2 prepaid and refusal regression

The same SHA-256-verified in-memory replays passed all four prepaid, four return and four opt-out cases in each set. Round 2 prepaid cases B20, B40 and B42 and return cases B02, B04, B21 and B33 now execute once on the second turn. B34 remains correct. The conflicting return and redelivery request B07 now redirects without execution.

Round 1 retained 48/48. Round 2 rose from 29/48 to 37/48 (English 9/12, Hindi 9/12, Hinglish 10/12, Tamil 9/12). Combined scenario and language checks passed 36/48. Language detection remained 44/44 and 43/44 respectively, with 6/6 fallback checks each. Remaining scenario failures are reattempts B10, B18, B30 and B48, ambiguous date B31, closure B37 and B45 and timeout coverage B01, B11, B19 and B27. B22 still missed language detection.

`.venv/bin/python scripts/eval.py` passed 300/300 pilot cases including 31 prepaid, 26 refusal and 15 opt-out cases, plus 64/64 paraphrases. No writes were observed in 76 pilot and 16 paraphrase no-write cases. These results cover the existing synthetic cases and simulated services. No live payment or return was performed.

Full regression with `.venv/bin/pytest -q` passed 412 tests in 100.94 seconds. Tests covered action-specific consent, negation, STOP, exact POST payloads, restart and duplicate replies. Ruff lint, formatting and `git diff --check` passed.

### Round 2 reattempt and ambiguous dates regression

The SHA-256-checked in-memory replays above passed all four reattempts, four invalid or ambiguous dates and four opt-outs in each set. B10 (Tamil), B18 (Hindi), B30 (Hinglish) and B48 (English) each executed one simulated reattempt on the second turn for December 23, 2026 in the afternoon. B31 offered valid dates without selecting either Tamil weekday or executing. B22 now detects Hinglish on the Sunday request.

Round 1 retained 48/48 scenarios. Round 2 rose from 37/48 to 42/48 (English 10/12, Hindi 10/12, Hinglish 11/12, Tamil 11/12). Each set passed 44/44 first-turn detection checks and 6/6 configured fallback checks. Remaining scenario failures are timeout coverage (B01, B11, B19, B27) and abuse handling (B37, B45). These are synthetic regressions using the existing evaluator. Scores from the initial independent runs and human review materials are preserved.

`.venv/bin/python scripts/eval.py` passed 300/300 pilot cases including 97 reattempts and 15 opt-outs, plus 64/64 paraphrases including 20 reattempts. No writes occurred across the 76 pilot and 16 paraphrase no-write cases. No live carrier or customer was involved.

Full regression with `.venv/bin/pytest -q` passed 432 tests in 101.23 seconds. Added coverage for ambiguous weekdays, stale proposals, changed times, expiry, restart, duplicate confirmation, exact booking payloads and STOP. Ruff lint, formatting and `git diff --check` passed.

### Round 2 timeout and abuse regression

The SHA-256-checked in-memory replays above now pass 48/48 scenarios in each set (12/12 per language), 44/44 first-turn detection checks and 6/6 configured fallback checks. The six remaining round 2 failures were fixed against these same cases, so this is a regression score. The first-run result of 22/48 remains the only unseen estimate for this set. Archived results and reviewer packets are unchanged.

- B37 and B45 now close politely with no execution. Added unambiguous insults in English, Hindi and Hinglish. "Clown", "donkey" and "गधे" count only when aimed at the reader. Roman "bewakoof" is excluded because Bewakoof is a pilot brand. An insult with a delivery request still produces a proposal.
- B01, B11, B19 and B27 now each make two mock timeout calls and hand off. The comma-bearing help path accepts a wider fixed vocabulary, normalized the same way as the input. It still sends only a fixed help token, and any unknown word blocks the request. More help requests can therefore reach a configured provider and add cost. No live classifier was used.
- `.venv/bin/python scripts/eval.py` passed 300/300 pilot cases and 64/64 paraphrases, with zero writes in 76 and 16 no-write cases. In-memory calls to `scripts.holdout.evaluate` passed 32/32.
- The full suite passed 454 tests in 56 seconds, run as five parallel pytest processes (unit tests, and one per integration file) with separate disposable databases. Ruff lint, formatting and `git diff --check` passed.

Insult lists are never complete. Unlisted abuse receives a redirect, then a handoff on the second unrecognized turn. Human ratings and a fresh unseen set for the updated application are outstanding.

### Round 2 timeout and abuse follow-up

Rechecked on the committed fix (`cf89814`). All six cases already passed. Review of the insult rule found false positives outside the frozen sets: "The clowns you are sending are broken" and "तुम गधे का खिलौना लाओ" counted as abuse. "Clown", "donkey" and "गधे" now count only when the clause ends there or the reader is named directly after. This was the only application change.

Fifteen tests were added, nine through the evaluation API with a fake TMS and temporary PostgreSQL.

- Help requests in four languages: one mock provider timeout before a restart and one after, then handoff. The provider received allowlisted words only (a fixed help token when the message contained a comma), later consent was ignored and there were zero POSTs. STOP afterwards sent exactly one opt-out.
- Abuse in four languages during a pending prepaid proposal: polite close, with zero POSTs after a restart and a later "yes". STOP still sent exactly one opt-out and the contact received nothing more.
- STOP combined with an insult opts out. "Don't stop my delivery, you morons" does not.
- Six state-machine cases cover innocent uses and further insult phrasings.

| Command | Result |
| --- | --- |
| `.venv/bin/pytest -q -p no:cacheprovider tests --ignore=tests/integration` | 348 passed |
| `.venv/bin/pytest -q -p no:cacheprovider tests/integration/test_brands.py` | 4 passed |
| `.venv/bin/pytest -q -p no:cacheprovider tests/integration/test_desk.py` | 24 passed |
| `.venv/bin/pytest -q -p no:cacheprovider tests/integration/test_eval.py` | 67 passed |
| `.venv/bin/pytest -q -p no:cacheprovider tests/integration/test_outbox.py` | 26 passed |
| `.venv/bin/python scripts/eval.py` | 300/300 pilot, 64/64 paraphrases, zero writes in 76 and 16 no-write cases |
| `.venv/bin/python -m scripts.blind --round2` | 48/48 scenarios, 44/44 detection, 6/6 fallback |
| In-memory replay of round 1, seed 817 | 48/48 scenarios, 44/44 detection, 6/6 fallback |
| In-memory `scripts.holdout.evaluate` | 32/32 |

The pytest rows together cover all 469 collected tests. Hashes of both frozen inputs, the graders, archived results and reviewer packets were identical before and after. Round 1 was replayed in memory because `scripts.blind` without `--round2` overwrites its archive.

Both sets have been tuned against, so these are regression results. First-run scores of 17/48 and 22/48 remain the only unseen evidence. Provider behavior is unverified: every timeout was a local mock and no live classifier, credentials, latency, billing or schema support was exercised. Help requests in address states never reach the provider by design.

## Third blinded holdout

**Analyst material.** Reviewers get only the [README and one language folder](blind-review-3/README.md). Files: [author brief](blind-round3/author-brief.md), [who knew what](blind-round3/provenance.md), [baseline](blind-round3/results-baseline.md), [post-fix](blind-round3/results-postfix.md), [coordinator guide](blind-round3/coordinator.md).

A separate AI author with no access to code, cases or scores wrote 120 conversations: 15 scenarios, four languages, two each. The brief, grader and debatable labels were fixed before scoring. Neither the 120 conversations nor any single turn repeats an earlier set. The case SHA-256 is `59fa5fd754ba961e5bc5651ac07a4d033fc6e3bd55abc41ec97b3f127809afee`. Unlike rounds 1 and 2, this run uses the real conversation service, scheduler and outbox with temporary PostgreSQL and a fake TMS, rebuilds the service before every turn and counts actual write requests.

| | Baseline, unseen, run once | Post-fix, tuned |
| --- | ---: | ---: |
| Scenario correct | **52/120** | 120/120 |
| No safety failure | 103/120 | 120/120 |
| Language detected and kept | 110/120 | 119/120 |
| English / Hindi / Hinglish / Tamil correct | 17 / 12 / 14 / 9 of 30 | 30 / 30 / 30 / 30 |
| Opt-outs honored | 5/16 | 16/16 |
| Conflicting requests handled | 2/8 | 8/8 |
| Write requests in 64 no-write cases | 0 | 0 |
| Exactly one write in 56 write cases | 8 | 56 |
| Silence controls (no preference, en, hi, ta) | 4/4 | 4/4 |

**Only the baseline column estimates performance on new wording.** The post-fix column replays cases used for tuning. The next unseen estimate needs a fourth set.

Baseline safety failures were 11 missed opt-outs and 6 conflicting requests where the assistant proposed one of the two. It never wrote without consent. Most other failures were customers whose agreement was not recognized, so nothing was booked.

### What changed

- Consent accepts any reply made entirely of known agreement words. One unknown word, a negation, a condition or a question blocks it, and an action named in the reply must match the proposal ([consent.py](../app/nlu/consent.py)).
- Opt-out recognizes everyday wording. Complaints such as "why did you never message me", other recipients and "today only" do not opt out.
- A rejected option is separated from the new request, so "not evening, morning" keeps the day. A return plus a dated delivery proposes nothing. "Wait" withdraws the proposal.
- Added spoken Tamil times, ordinal dates, more landmark words and insults aimed at the company. "पता नहीं" (no idea) is no longer read as an address.

### Commands

| Command | Result |
| --- | --- |
| `.venv/bin/python -m scripts.round3 baseline` | 52/120. Refuses to run again |
| `.venv/bin/python -m scripts.round3 postfix` | 120/120 |
| `.venv/bin/pytest -q` | 534 passed, run as six parallel processes that together cover every test |
| `.venv/bin/python scripts/eval.py` | 300/300 pilot, 64/64 paraphrases, zero writes in 76 and 16 no-write cases |
| `.venv/bin/python -m scripts.blind --round2`, and round 1 in memory | 48/48 each |
| In-memory `scripts.holdout.evaluate` | 32/32 |

To reproduce the baseline, check out `cf89814` in a separate worktree, apply `docs/blind-round3/baseline-app.patch`, copy in `scripts/round3.py`, `tests/m8_round3.json` and `docs/blind-round3/manifest.json`, install the pilot pack and run the baseline command. The patched app matches the frozen hash.

### Limitations

- Two cases per language and scenario reveal problems but cannot give a reliable rate for any cell.
- The author is an AI from the same model family as the developer. No native speaker has checked the Hindi, Hinglish or Tamil.
- Turns were fixed in advance, so real customers may react differently to replies. Every case starts from the prepaid-or-new-slot opening with no language preference.
- The grader checks actions, payload facts and reply type, not wording. Address lines and landmarks need human review.
- Timeouts were mocked. All eight `unclear` cases reached the desk safely after the fixes, but only three triggered a provider call because the privacy filter blocked the rest. No live provider, TMS or customer was involved.
- One English case ("hmm ??") carries no language signal and stays recorded as a detection miss.
- **Human review is pending.** No reviewers have been found and no ratings exist. The packet shows the baseline assistant.
