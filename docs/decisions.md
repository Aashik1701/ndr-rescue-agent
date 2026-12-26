# Pilot decisions

## Milestone 1

- The earlier local experiment is excluded from Git, Docker and all tests. The discovery note is docs/discovery.md.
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

## Milestone 4

- Detect Hindi and Tamil script before Roman-language cues. Temporal phrases are translated locally, longest first. Keep original address spelling while normalizing decimal digits. A missing language preference gets the bilingual opening, then English until the customer provides a language signal.
- Keep the deterministic confirmation gate even for high-confidence model classifications. The optional provider receives a sequence of allowlisted words only. Skip address states, location markers, numbers, links and emails. Discard unknown words. This deliberately loses context and may reduce recall. Never take a generated reply, authorization or tool action from a model.
- Reject extra JSON fields, inconsistent schedule fields, out-of-range confidence and invented dates. The 0.85 threshold is a pilot assumption, not a calibrated probability. Provider failures follow the same clarification and handoff path as an unparsed turn. Token totals and estimated cost are stored in the encrypted session.
- During the app lifespan, redact application, transport and database log content and exception traces before handlers format them. Keep the log level and source location for fault triage. Conversation events stay encrypted in PostgreSQL.
- The local evaluation exercises actual conversation persistence and write dispatch with one simulated tenant per case. It uses the known preference for English, Hindi and Tamil and null for Hinglish to reflect the available shipment fields. Strict language failures remain in the report. No-reply tests call the interval transition directly. They do not exercise worker scheduling or prove delivery of a reminder.

## Milestone 6

- No approved brand exceptions were supplied. Keep the pilot defaults and load exact-name overrides once per process. The first permitted language is the fallback. Preserve the bilingual greeting when English is first, Hindi is allowed and the shipment has no preference. Friendly tone adds a localized greeting. Restricted policies replace broad offers with localized lists of permitted actions. Human-authored desk messages still require operator judgment.
- Reapply policy from the stored brand on incoming messages and scheduler ticks. Recheck before outbox dispatch, including after restart. If an earlier write lost its response and a policy change blocks retry, check the TMS manually before taking further action. Policy changes cannot undo a prior remote write.
- Cost uses all tenant model spend, including failed rescues, divided by distinct delivered AWBs. The same AWB may have multiple NDRs. Keep the existing case-based rescue percentage separate. The fee estimate depends on configured token pricing. No end-to-end operating cost or improvement over baseline has been established.
- On 22 December 2026 IST, macOS with Docker PostgreSQL 16, local FastAPI and a fresh hosted sandbox tenant, ran `.venv/bin/python -m scripts.sandbox_check --confirm-booking`. No model or background polling. Observed output

```text
Created disposable sandbox shipment
Both local eval routes returned 200, no operation before consent
Outbox action, status, attempts: reattempt confirmed 1
Verified next attempt: 2026-12-23 evening REATTEMPT_SCHEDULED
```

This covers one English reschedule through the local evaluation API. The remote shipment read-back establishes a scheduled attempt only. Brand restrictions and delivered-cost calculations use controlled test data.

Additional local checks on 22 December 2026 IST

| Command | Result |
| --- | --- |
| `.venv/bin/pytest -q` | 141 passed in 35.95s with disposable PostgreSQL and fake TMS |
| `.venv/bin/ruff check app scripts tests` | All checks passed |
| `.venv/bin/ruff format --check app scripts tests` | 53 files already formatted |
| `npm --prefix web run build` | TypeScript and Vite passed |
| `docker compose build app` | Image built without restarting the running service |
| `.venv/bin/python scripts/eval.py` | Exit 1 with fake TMS. 300/300 outcomes, 294/300 strict, six known Hinglish mismatches. 64/64 paraphrases passed. See [evaluation](evaluation.md). |

## Milestone 9

- Operators authenticate with individual random tokens and three roles. Only SHA-256 digests are configured, which is safe for 256-bit random tokens and would not be for passwords. Single sign-on is out of scope. The shared token stops working once an individual entry exists.
- The conversation UUID is also the customer's credential. Viewers receive a separate desk reference, so read access cannot become customer consent. Agents still receive the link for sandbox testing.
- A write records `sent_at` just before it leaves. That separates "never sent" from "may have landed" when STOP cancels a pending request.
- Recovery actions never create a TMS operation. Retry only makes the existing row due, so the read-back and idempotency rules still apply. Rejected rows are never replayed.
- Starting with a different `OUTBOX_KEY` would change every contact hash and silently ignore stored opt-outs. The app now stores a keyed fingerprint and refuses to start on a mismatch.
- A PostgreSQL session lock enforces the single-worker rule. Losing it turns the health check red. It does not stop work already running, where booking leases still prevent two workers claiming one booking.
- Retention removes text and keeps the case row. Deleting the row would let the poller open the same NDR and message the customer again. The 90-day default is an assumption.
- After a restore, every case is read back from the TMS before the app starts. Without this step a restored database could repeat a reminder, ignore a recent STOP or make a second booking.
- Recovered writes have their own quota priority, after live chat and before intake. Up to three go ahead of each intake call, one request at a time for each tenant, opt-outs first. Sharing the quota among many at once made each of them time out.
- Any write that may already have left is read back before it is sent again. If the shipment shows the change, it is confirmed without another POST.

## Milestone 10

- Deploy as one server with the existing Compose stack, not on a platform. Overlapping deploys cannot work with the single-worker lock, and shared limits and locks are not worth building at this volume. The accepted cost is no failover. [Comparison and prices](deployment.md).
- Build the image on the developer's computer and send it over SSH. The server needs no source, registry or build memory, and the previous image stays there for a rollback.
- An unhealthy release goes back by itself only if it did not change the database. Otherwise the backup taken just before it is needed.
- The monitor runs on the server with a read-only token and reports to an outside service, which also notices silence. The app gained no alerting code.
- The evaluation hooks have no visitor limit, because one could fail the graders. The disk alert and the off switch cover misuse.
- The operator token for judges is shared privately, although the brief asks for test logins in the README. With it, anybody could answer customers as the desk.
- **The judge gets the lead role once details are hidden.** An agent cannot open the customer's chat then, so judges could not follow a parcel from both sides. The accepted cost is that a judge can also retry or close TMS requests and move a colleague's case. The site holds sandbox data only.
- An accepted webhook writes one fixed log line. Without it, polling would hide whether the TMS ever called.
- GitHub runs the tests but does not release. That would need port 22 open to everyone, or a runner on the server that a stranger's pull request could use, because the repository is public. The accepted cost is one command by hand for each release. [How it works](deployment.md#automatic-tests).
- **STOP keeps covering the whole phone number.** Limiting it to one chat would let us message somebody who asked us to stop. Demo chats are kept apart with one test tenant each instead.
- **A landmark is optional.** The sandbox accepted an address without one and returned `"landmark": null` on 25 December 2026. A house number and a serviceable PIN are still needed.
- **The city follows the PIN.** The PIN check returns no city, so the card used to show the order's old city beside a new PIN, such as "Mumbai 560038". A list of 53 cities, checked against India Post, now gives it. A city the customer names is kept if the PIN fits. A PIN outside the list keeps the order's city only in the same postal region. Otherwise a person takes over, because the TMS needs a city and we would be guessing.
- **A house number is not needed when there is a landmark, an area and a PIN.** Many Indian addresses are written that way, and the customer still confirms it. After three messages that add nothing, a person takes over instead of the same question again.
- **A phone number is set aside before a message is read.** Any long number used to count as a PIN, so "Tomorrow evening please, call 98765 43210" got a question about the PIN. Only Indian mobile and landline shapes count. A long number after the word "pincode" is still a mistyped PIN. If the phone number is all we understand, a person takes over, because the assistant cannot pass it to the driver. Beside a "yes" it does not count as consent, so the question is asked again.
- **The desk hides phone numbers, addresses, order numbers and the customer's chat link from every role.** Masking is on the server, so hidden text never reaches the browser. A message that may hold an address is hidden whole, because free text has no reliable edges. A few harmless messages are hidden too. Only a lead can show one case. That is recorded first, and hidden again after 5 minutes, a refresh or leaving the case.
- **The chat link counts as personal data.** The page behind it shows everything, so giving it to agents would have been a way around the masking. The accepted cost is that an agent must ask a lead for an address.
- **Search needs the whole AWB, its last four characters or a brand.** Matching any part would let somebody guess the hidden rest one character at a time.
- **A customer who writes after the reminder ran out is answered by the assistant**, unless a person has taken the case. Before this they got no reply until the desk handed the case back. The rule "one reminder, then the desk" is unchanged.
- **A clock time picks a slot, and the customer still confirms it.** Morning ends at 12, afternoon at 17, evening at 21, all assumed. "After 4" counts as evening. "7 baje" could be either, "before 5" could be two slots, and a time in a complaint is not a request, so none of these picks a slot.
- **"I already paid" goes to the desk.** Every case is marked cash on delivery and the TMS cannot confirm a payment made elsewhere, so the assistant must not offer prepaid again.
