# Milestone 7 verification

Latest results, including hosted faults and steady arrivals: [recheck](recheck-m7-m9.md).

22 December 2026 IST, macOS, Python 3.12.13, Docker PostgreSQL 16. Each Python command below uses a disposable database and the repository virtual environment. No public server, external model, deployment or submission.

## Real hosted TMS, local FastAPI

Run `.venv/bin/python -m scripts.journeys --confirm-writes` from the project root. This creates six fresh sandbox tenants, adds one test NDR per tenant and leaves five sandbox mutations in place. Credentials are ephemeral. Only use this for a deliberate sandbox run.

```text
Testing reattempt
Read 51 distinct open events across pages
PASS reattempt confirmed and read back
Testing address
PASS address confirmed and read back
Testing payment-mode
PASS payment-mode confirmed and read back
Testing rto
PASS rto confirmed and read back
Testing opt-out
PASS opt-out confirmed and read back
Testing silent
PASS scheduler one reminder then handoff
```

The client read two real open-event pages. For the journeys the harness posted authenticated webhook payloads locally, fetched NDRs from the sandbox and checked deduplication through POST /api/eval/conversations. Customer input used POST /api/chat/{id}. Confirmations used POST /api/eval/conversations/{id}/messages. The harness checked an empty outbox before consent, one confirmed action, ops search, timeline and remote shipment state. It exercised Hinglish scheduling with takeover and release, English address correction with landmark and PIN, Hindi prepaid and Tamil refusal. STOP was acknowledged without confirmation. A subsequent yes produced no reply. The silent case used a 0.6-second due interval with the real three-second scheduler, then verified two customer-visible messages and handoff after seven seconds.

No public webhook receiver was available. Actual TMS-originated delivery remains unverified. A scheduled attempt does not establish delivery. These checks use the API in process and do not measure browser latency or human language quality.

## Failure recovery and local checks

`.venv/bin/pytest -q` reported **147 passed in 51.46s**. The controlled TMS covers 500, 429, timeouts, lost responses after commit, repeated keys, concurrent requests, duplicate messages and events, pending recovery with a fresh pool, and scheduler ticks across service reconstruction. It also covers financial requests, off-topic input and polite closure. Fault injection establishes behavior under the double's idempotency rules. Remote key retention and a live crash during dispatch remain unknown.

STOP now rejects pending non-opt-out operations for the same tenant and contact in the suppression transaction. Recovery shares the contact lock with inbound handling. This assumes one worker. A write already accepted remotely cannot be undone by STOP. Check remote state manually if a previous response was lost.

`.venv/bin/ruff check app scripts tests` passed, `.venv/bin/ruff format --check app scripts tests` reported 55 files already formatted, and `npm --prefix web run build` passed TypeScript and Vite.

## Accelerated backlog

Run `.venv/bin/python -m scripts.backlog` with data/pack/ndr_events.jsonl present. One polling pass plus concurrent backfill used all supplied rows, real PostgreSQL, the production bucket with a virtual clock and an in-process TMS double. Request 100 returned an injected 429 with Retry-After 3. The retry succeeded.

| Persisted events | Simulated seconds |
| ---: | ---: |
| 100 | 370.5 |
| 500 | 1393.0 |
| 1000 | 2640.5 |
| 1500 | 3913.0 |
| 2000 | 5143.0 |

```text
pages 40 persisted after poll 5
persisted 2000 virtual seconds 5143.0 requests 2060 peak 26 confirmed 19 max pair ms 134.6
```

Throughput was 23.33 events per simulated minute. The rolling 60-second peak stayed below 30. At every 100 events through 1,900, a live prepaid proposal and confirmation ran through the conversation service. All 19 writes applied. The slowest pair took 134.6 ms of local wall time with accelerated throttling. This excludes network latency, repeated polling cycles and periodic delivery checks. A sustained hosted 2,000-event run remains unverified.

## Pilot inbox and first contact

22 December 2026 IST, macOS, Python 3.12, disposable PostgreSQL 16, fake TMS and simulated private web inbox. This measures a pilot browser channel only. No external notification, customer identity or physical delivery is established.

The first agent event is creation. Dispatch is publication to the private inbox. A browser receipt confirms simulated delivery. A visible opening message in the chat viewport counts as opened. The first accepted web customer message counts as a reply independently of receipts. Each stage is persisted once. The original NDR attempt is the start time, including time spent awaiting ingestion. Shipment delivery remains a separate TMS field.

The desk denominator is tenant conversations with an opening ID. Pre-suppressed contacts without an opening are excluded. Later STOP cancels pending work without erasing history. A 30-minute share counts evidenced on-time events over all eligible openings, inclusive of exactly 30 minutes. Percentiles use completed stages with usable timestamps only. Overdue means still pending after 30 minutes. Missing or invalid attempt times and legacy conversations without channel evidence are reported as unknown. Pre-migration creation-based contacted values are ignored. Uningested rows cannot enter these aggregates yet.

### Controlled observations

- `.venv/bin/pytest -q tests/integration/test_desk.py -k "steady or inbox or silence or metrics or permissions"` returned 6 passed and 14 deselected in 30.04s. Four scripted arrivals ten minutes apart used a two-minute dispatch delay. Three simulated receipts at four minutes gave 100% dispatch and 75% delivery within 30 minutes at observation time, with one receipt pending. These are fixture expectations, not measured service latency. The boundary test dispatches at exactly 30 minutes and confirms delivery at 32 minutes.
- Headless Chrome against loopback FastAPI and a fake shipment produced one dispatch, delivery, opening and reply. Verified inbox and visible chat receipts, desk counts at 390px, the operator inbox link at 1360px and no horizontal page overflow at both widths.
- `.venv/bin/python -m scripts.backlog` used the 2,000 supplied events with unchanged attempt timestamps, a virtual clock starting at the latest attempt (2026-12-16 18:30:18.719 UTC), one paginated scan and concurrent simulated dispatch. Attempts span nearly five days. No receipt clients were attached. The 19 concurrent service-level payment checks do not count as web replies.

| Stage | Count | Within 30 min | p50 / p95 from attempt | Pending / overdue | Unknown |
| --- | ---: | ---: | --- | ---: | ---: |
| Dispatch | 2,000 | 9 (0.45%) | 216,069 / 411,717 s | 0 / 0 | 0 |
| Browser delivery | 0 | 0 (0%) | unavailable | 2,000 / 2,000 | 0 |

Oldest pending receipt age was 436,837 simulated seconds. The run took 5,143 virtual seconds and 2,060 requests, peaking at 26 per rolling virtual minute. Processing order favors recent attempts among discovered pending rows. At 30 requests/minute, 40 pages plus 2,000 individual suppression checks require at least 68 minutes of quota even without other traffic. The pilot cannot guarantee 30-minute contact for a simultaneous backlog of this size. A live arrival distribution, real channel delivery and sustained hosted capacity remain unverified.

### Mixed backlog and fair scheduling

2026-12-22 controlled rerun with `.venv/bin/python -m scripts.backlog`. This supersedes the single-scan scheduling observations above. One worker used temporary PostgreSQL, an HTTP transport double, accelerated quota time and simulated inbox dispatch. The 2,000 supplied attempts retain their original timestamps. At every 200 historical completions through 1,800, the harness appended one fresh attempt on the last page and started another full scan. This tests discovery during recovery, without modelling the production polling interval.

- The initial 40 pages and nine 41-page rescans yielded 409 successful pages. All 2,009 distinct shipments had exactly one successful opt-out lookup each. With 19 confirmed writes and three failed attempts, the total was 2,440 requests. Peak rolling 60-second traffic was 26 against the limit of 30.
- Historical progress reached 100, 500, 1,000, 1,500 and 2,000 at 380.50, 1,588.27, 3,073.72, 4,646.22 and 6,093.72 virtual seconds respectively, averaging 19.69 historical events per virtual minute.
- Injected 429 (Retry-After 3), 500 and read timeout on requests 100, 600 and 1,200 recovered after 3.00, 2.77 and 2.95 virtual seconds respectively. No outstanding failures remained.
- Every 100 completions through 1,900, a service-level prepaid proposal and confirmation ran during intake. All 19 succeeded. Local wall time per pair was 29.2 ms median and 45.1 ms maximum. Maximum measured quota wait across 19 live acquisitions was zero virtual seconds. The accelerated timer can advance during database work, so these separate measurements cannot predict end-to-end hosted latency.

Latency starts at the original NDR attempt. Each percentage uses all eligible openings in its cohort. Times below are virtual seconds at the end of the run.

| Cohort and stage | Observed | Within 30 min | p50 / p95 | Pending / overdue | Oldest pending | Unknown timestamps |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| Historical dispatch | 2,000 | 9/2,000 (0.45%) | 216,496 / 409,257 | 0 / 0 | — | 0 |
| Fresh dispatch | 9 | 9/9 (100%) | 147.5 / 174 | 0 / 0 | — | 0 |
| Historical browser delivery | 0 | 0/2,000 (0%) | unavailable | 2,000 / 2,000 | 437,788 | 0 |
| Fresh browser delivery | 0 | 0/9 (0%) | unavailable | 9 / 7 | 5,478 | 0 |

No browser clients were attached. Actual reach, opening and customer reply remain unknown. Scripted service calls provide no receipt evidence. Nine arrivals do not establish sustained capacity. The 68-minute minimum quota budget above still applies before rescans and other traffic. Hosted TMS, webhook timing, competing periodic jobs and multi-process quotas were outside this run.

Regression checks with `.venv/bin/pytest -q` passed 177 tests in 75.66 seconds, including queue fairness, cooldown, pagination, concurrent intake, suppression and delivery batch recovery.
