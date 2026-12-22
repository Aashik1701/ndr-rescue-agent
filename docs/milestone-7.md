# Milestone 7 verification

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
