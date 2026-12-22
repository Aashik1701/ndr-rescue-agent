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

## Milestone 3

- The supplied sandbox key determines the tenant. The start endpoint fetches the open NDR by AWB and checks the shipment opt-out flag. Each tenant and NDR pair has one random conversation UUID. The body of each message and the session, including the key, are encrypted using OUTBOX_KEY. Never rotate this secret without migrating encrypted data and suppression identifiers.
- Opt-out scope is the tenant and last ten digits of the Indian customer phone number. A keyed digest identifies the contact. All shipments for that contact share an in-process lock. STOP queues the write and records local suppression in the same transaction, sends one opt-out acknowledgement, then suppresses replies even across restarts. An external opt-out on an unrelated shipment is only known once the app observes that shipment.
- Queueing a confirmed action persists the executing session and operation identity in the outbox transaction. A pending dispatch never produces a booking claim. The worker may complete asynchronously and the next inbound turn reconciles the saved state. Operations requiring review enter HANDOFF. A desk interface is scheduled for milestone 5.
- Today through today + 3 calendar days use Asia/Kolkata. The pilot assumes slot end times of 12:00, 17:00 and 21:00 IST because the sandbox does not supply cutoffs. Sundays are excluded and dates are revalidated at confirmation. Ambiguous dates require a new choice.
- No third-party model is used in this milestone. English and Hinglish replies are templates. Web chat, reminder delivery, full multilingual support and final evaluation remain separate milestones.
