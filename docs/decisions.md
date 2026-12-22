# Pilot decisions

## Milestone 1

- The active project follows INSTRUCTIONS.md. The earlier local experiment is excluded from Git, Docker and all tests. The root discovery note is preserved and copied to docs/discovery.md.
- Keep the pilot pack outside version control in data/pack. The supplied folder contains the same five files as the linked ZIP.
- Run one Uvicorn worker. PostgreSQL is internal to Compose. The service binds to localhost on port 8000. The only application feature at this stage is a database readiness check and its React view.
- The probe creates a disposable tenant. No tenant credentials are retained. Registration used a reserved invalid callback domain to avoid disclosing sandbox events. Webhook delivery, payload shape, authentication and retries remain unverified.
- Limit probe traffic to 27 attempts per rolling minute. The advertised 30/minute and Retry-After behavior are documented inputs. We did not deliberately exceed the quota. Replay testing covers identical bodies and keys in immediate succession. Key retention, collisions across resources, concurrent execution and lost responses still require testing.
- Use IST for date selection. The sample timestamps do not establish live slot cutoffs. Confirm morning, afternoon and evening deadlines with operations before enforcing a production schedule.
- The sandbox observations showed no successful final delivery. Delivered counts and cost per delivered rescue remain unknown. No scheduling or prepaid action qualifies by itself.

## Milestone 2

- Use one shared async HTTP client, limiter and outbox worker per Uvicorn process. A tenant is identified by the SHA-256 digest of the API key. Each bucket starts with four tokens and refills at 24/minute. Live requests can spend the reserved final token. Waiting callers are served in priority order, then FIFO. The bucket resets at process startup.
- Retry transport failures, HTTP 5xx, 429 and malformed or inconsistent success responses up to four total attempts per dispatch. Backoff starts at 250 ms and doubles with jitter. A 429 pauses the tenant bucket. If its wait exceeds the remaining request budget, store the next eligible time in PostgreSQL. Other HTTP 4xx are terminal. Cache successful PIN lookups, including unserviceable results, per key for 15 minutes.
- The database commit precedes network I/O. Outbox identity is the SHA-256 digest of a compact, sorted JSON array of tenant hash, AWB, NDR id, endpoint action and validated payload. The key and payload are encrypted together using Fernet. Keep OUTBOX_KEY stable across restarts and backups. AWB, NDR id, action, tenant hash and processing status are queryable metadata.
- One conversation is identified by tenant, AWB and NDR id. A per-conversation lock serializes dispatch. A partial unique index additionally rejects any second re-attempt identity for that conversation, including a changed slot. An exact duplicate returns the stored result. A conflicting request returns handoff, even after rejection, for manual review.
- The default dispatch budget is 10 seconds after the durable insert. Pending requests return an unconfirmed notice. The worker scans up to 16 due operations every two seconds between batches, with a 15-second dispatch budget per row. The attempts column counts completed dispatch cycles, not individual HTTP calls. A cancelled operation remains replayable.
- The TMS must retain its idempotency records for the retry window. Its retention period is unknown. The local tests simulate deduplication and lost responses. They do not establish indefinite exactly-once execution in the sandbox. Production multi-worker support would require shared rate coordination and distributed locking.
- There are no customer-facing message routes yet. Milestone 3 will use the returned statuses and notice during conversation handling. Milestone 5 owns webhook registration, intake and UI.
