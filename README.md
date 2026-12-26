# Dellivery NDR Rescue

**Live: <https://16-4-47-126.sslip.io>** (sandbox data only, no sign-in needed to try the demo chat)

An assistant that contacts customers after a failed cash-on-delivery attempt, in English, Hindi, Hinglish or Tamil.
It agrees a new slot, a corrected address, online payment or a return, confirms it, and writes it to the TMS once.
The desk sees every conversation, can explain every booking and can take over at any time.

**Open it in this order:**

1. **Customer side.** Choose **Try a demo chat**, pick a failure reason and a language, then press **Start a demo chat**. Reply as the customer: a new slot, a corrected address, paying online, a return, or STOP.
2. **Operations.** Open the **Operations** tab on the same page and paste the desk token (the judge token, shared privately and never in this repository) to sign in.
3. **What to look at.** Open any case in the desk. If its details are hidden, press **Show details**. Then use **Pilot inbox** and **Open customer chat** to follow one parcel from both sides: its timeline, the confirmed action and the single write back to the TMS. Then try **Take over** and **Hand back** for human takeover, and **Metrics** for the figures.
4. **One caveat.** The demo chat runs on its own throwaway parcel, so it never appears in the desk's 2,000-case sample. The filters, figures and takeover cases come from that sample.

**Status, 25 December 2026:** both evaluation hooks passed against the hosted sandbox. **No real customers and no confirmed deliveries yet.** [What was checked](docs/deployment.md#public-checks)

| Read | For |
| --- | --- |
| [Demo walkthrough](docs/demo.md) | An 8-minute script, exact evaluation hooks, trade-offs and week one |
| [Architecture](ARCHITECTURE.md) | Diagram, data model and trade-offs |
| [Release review](docs/release-review.md) | Latest test results, open issues and a checklist to try by hand |
| [Evidence matrix](docs/audit-m10.md) | Every requirement, what was tested, where, and what is missing |
| [Evaluation](docs/evaluation-summary.md) | Scores, including the low first runs on unseen wording |
| [Deployment](docs/deployment.md) | Host comparison, cost, configuration and rehearsal |
| [Discovery](docs/discovery.md), [decisions](docs/decisions.md) | Problem, scope and why |
| [Runbook](docs/runbook.md) | Alerts, recovery, secrets, backup and restore |
| [Pilot measures](docs/pilot-measures.md) | Definitions, baselines and what is unknown |

## Feature status

| Feature | Status |
| --- | --- |
| Both evaluation hooks | Working against the hosted sandbox |
| Reschedule, address, prepaid, return and STOP in four languages | Working. The hosted sandbox was tested with one language for each action, the full grid with a local double |
| One reminder, then the desk | Working |
| Polling, and a webhook endpoint | Polling works. No webhook sent by the TMS itself has been seen |
| Desk: filters, timeline, takeover, request recovery, roles | Working |
| Demo chat on the home page | Working. Each visitor gets a made-up parcel, limited for everybody together |
| Metrics with a definition for each figure | Working. [What they mean](docs/feature-plan.md#metrics-done) |
| Brand settings | Working, no brand exceptions supplied |
| Messages to real customers | **Simulated.** A web inbox stands in for WhatsApp |
| Rescued shipments and cost for each | Shown as *Not yet known* until the TMS reports a delivery. There is an [estimate with its assumptions](docs/pilot-measures.md#estimate-for-finance) |
| Optional model for unusual wording | Built, off, tested with a mock provider only |
| Public deployment | Live on sandbox data. GitHub [runs the tests](docs/deployment.md#automatic-tests). Releases are made by hand |

## Sign-in for testing

There are no default passwords. Locally, use the `OPS_TOKEN` you generate below. The public service has its own judge token, shared privately and never in this repository, because it lets the holder answer as the desk. Customers need no sign-in: they open a private chat link, or start a demo chat on the home page.

## AI usage

- **Building:** Claude Code was used for code, tests, reviews and documents. The human owner directed the work.
- **Evaluation:** separate Claude agents wrote the unseen test rounds. No person has reviewed the Hindi, Hinglish or Tamil yet.
- **Running:** no model is used. Replies come from fixed templates. If a model is turned on, it sees only recognised delivery words, never names, numbers or addresses.

## Local run

Use Docker Compose v2. Run these commands from the project root. They append missing secrets without replacing existing values. If starting from .env.example, fill the blank values first.

```sh
umask 077
touch .env
grep -q '^POSTGRES_PASSWORD=' .env || printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 24)" >> .env
grep -q '^OUTBOX_KEY=' .env || printf 'OUTBOX_KEY=%s\n' "$(openssl rand -base64 32 | tr '+/' '-_')" >> .env
for name in OPS_TOKEN WEBHOOK_TOKEN; do
  grep -q "^$name=" .env || printf '%s=%s\n' "$name" "$(openssl rand -hex 32)" >> .env
done
# Set TMS_API_KEY in .env to a disposable sandbox tenant before starting.
docker compose up --build -d --wait
curl -fsS http://127.0.0.1:8000/api/health
```

Open [the pilot](http://localhost:8000). Stop with `docker compose down`. Compose applies migrations on startup. Keep both secrets stable for an existing volume. Losing OUTBOX_KEY makes chats, pending writes and opt-outs unusable, and the app refuses to start with a different one.

## Chat and operations

Open [Operations](http://localhost:8000/ops) and enter the local `OPS_TOKEN`. For more than one person, give each their own token and role in `OPS_OPERATORS`, which disables the shared token ([how](docs/runbook.md#operators-and-tokens)). The tab keeps it in session storage. Every operations request requires bearer authentication. Choose a shipment and **Open chat**. Its private URL grants customer access. Never publish it. The homepage also accepts this link or the conversation UUID. **Take over** pauses automation and clears any unconfirmed action. **Hand back** resumes on the next message. Quick replies fill the composer for review. Send is explicit. Drafts and retry IDs survive errors, conversation switches and a refresh, in the same tab only.

Use a single app worker. Every three minutes after a scan, the worker polls open NDRs for `TMS_API_KEY`. Each new shipment needs a rate-limited opt-out check, so intake is gradual. Without this key automatic intake is disabled. For a webhook, send JSON `{"event":"ndr.created","data":{"awb":"..."}}` to `POST /webhooks/tms` with `X-Webhook-Token` matching `WEBHOOK_TOKEN`. The server re-fetches the NDR. For URL-only senders a token query parameter is supported, but avoid this anywhere URLs may be logged. Local Compose does not register a public webhook.

Polling deduplicates each 50-row page against queued, in-flight and persisted NDRs. When both queues have work, intake handles up to three fresh attempts (within 30 minutes) before one older attempt. The per-tenant limiter reserves a token for live replies and bounds consecutive priority grants so background work progresses. Pending intake is in memory and depends on another open-NDR scan after restart. See [controlled backlog measurements](docs/milestone-7.md#mixed-backlog-and-fair-scheduling).

The scheduler checks PostgreSQL every three seconds. `REMINDER_AFTER_MINUTES` defaults to 30. One more unanswered interval sends the case to the desk. Both screens refresh from PostgreSQL every four seconds, and the figures every 30. Inbox filters apply to the list. The figures cover the desk's own TMS account, and **Metrics** can narrow them to a period and a brand. Each parcel counts once. Time to accept starts at the failed delivery. Customers who never replied are not handoffs, and customers who never opened the greeting are *Not contacted yet*, not *No reply*. The delivery check looks for exact TMS status `DELIVERED` on resolved non-return cases. *Rescued* counts those deliveries among new slots booked at least 7 days ago, and stays unknown until one is that old. The timeline shows the newest 500 events. Historical cases may lack pre-migration audit detail.

See [local UI verification](docs/milestone-5.md) for browser test commands, evidence and limitations.

### Simulated private inbox

Apply migration `0005_pilot_channel` with `alembic upgrade head` (automatic on Compose startup). In Operations select a shipment, press **Show details**, choose **Pilot inbox**, then **Open customer chat** and reply. Expand **Simulated inbox** at the end of **Metrics** for timing. Treat both private URLs as bearer credentials.

The scheduler publishes the stored greeting to `/inbox/{token}` every three seconds in batches of up to 100. A direct customer chat fetch can also trigger publication. The inbox reads `GET /api/chat/{token}/inbox`. The browser acknowledges the opening message via `POST /api/chat/{token}/receipt` with `opening_id` and stage `delivered` or `opened`. Opening requires the message to intersect a visible chat viewport in the pilot UI. A visible opening also confirms receipt. Only a customer chat POST counts as a web reply. Desk inspection alone and evaluation messages do not provide receipt evidence.

This is a simulated pull channel. It does not send a link externally, authenticate a real recipient or prove a human read the text. An operator using the private customer link also produces simulated receipts. STOP blocks further inbox publication, access and receipts. [Measurement method and capacity limits](docs/milestone-7.md#pilot-inbox-and-first-contact) describe the controlled run.

## Evaluation endpoints

Set `EVAL_HOOKS=true` in the local .env and recreate the app with `docker compose up -d --build --wait`. The endpoints return 404 by default. They use the caller's sandbox key, independently of any background tenant. Use only disposable sandbox shipments. Confirmations and STOP perform real sandbox writes.

| POST path | JSON request | JSON response |
| --- | --- | --- |
| `/api/eval/conversations` | `{"awb":"AWB","tms_api_key":"KEY"}` | `{"conversation_id":"UUID","messages":[{"text":"…"}]}` |
| `/api/eval/conversations/{id}/messages` | `{"text":"kal shaam"}` | `{"messages":[{"text":"…"}]}` |

The same setting opens the demo chat on the home page. `POST /api/demo` with `{"reason":"ADDRESS_ISSUE","language":"en"}` makes a parcel in a new disposable tenant and returns only the chat's ID. All visitors together can start 10 a minute and 120 an hour.

Use the returned UUID in place of {id}. Keep it private. It grants access to the conversation. An empty messages list means the agent sent no reply. Calling start again for the same open NDR returns the existing ID without sending another greeting. Missing language preferences get an English and Hindi greeting.

## Local evaluation

With Docker running, the PostgreSQL image cached and the supplied pilot pack in `data/pack/`, run `uv run python scripts/eval.py`. It uses a temporary database, a local TMS double and a fixed Tuesday clock in India. It never contacts the TMS sandbox or a model provider. It refreshes [the evaluation report](docs/evaluation.md) and exits with status 1 if any strict check fails.

| Dataset | Expected outcomes | All checks including language | Unexpected write requests |
| --- | ---: | ---: | ---: |
| Supplied conversations | 300/300 | 300/300 (100%) | 0 across 76 no-write cases |
| Developer-written paraphrases | 64/64 | 64/64 (100%) | 0 across 16 no-write cases |

The six previously failing cases now use the configured Hinglish fallback. The grader gives only Hinglish cases a missing preference, so those six passes measure a policy choice and cannot establish language detection accuracy. The harness checks the reminder state transition by simulating elapsed intervals. The integration suite separately checks the persisted scheduler with a fake clock. The samples are templated and the paraphrases were used during development, so neither score estimates performance on unseen customers.

Run `uv run python -m scripts.holdout` for the separate 32-case synthetic challenge set. It regenerates the [review packet](docs/review-packet.md). Keep human annotations in a separate file. See [Milestone 8 results and limitations](docs/milestone-8.md).

## Optional model fallback

Leave `MODEL_API_KEY` empty for rules-only operation. Two unsuccessful attempts route the conversation to the desk. To enable classification, set these variables in the local .env and recreate the app.

| Variable | Value |
| --- | --- |
| `MODEL_PROVIDER_URL` | Full HTTPS chat completions endpoint supporting strict JSON schema. Plain HTTP is permitted only on loopback. |
| `MODEL_NAME` | Provider model identifier |
| `MODEL_API_KEY` | Provider bearer key |
| `MODEL_INR_PER_MILLION_TOKENS` | Nonnegative blended input/output rate in INR per million tokens |

Only recognized delivery words from unresolved intent and scheduling turns are eligible. The provider receives no shipment record or history. Address handling stays local. A valid prediction with confidence at least 0.85 can produce a confirmation request or handoff. Only deterministic rules accept consent. Missing usage data contributes zero recorded tokens, so usage-based costs can be incomplete. Provider integration tests use a local HTTP double.

## Development

Use uv with Python 3.12 and Node 22. The local test suite uses a fake TMS and a disposable PostgreSQL container on a random loopback port. Start Docker and ensure the image is cached first. The fixture only touches its own database. The test command is `uv run pytest -q`; add `uv run ruff check app scripts tests` for lint.

```sh
docker pull postgres:16-alpine
uv sync --locked
npm --prefix web ci
npm --prefix web run build
uv run pytest -q
uv run ruff check app scripts tests
```

The optional `uv run python scripts/probe_tms.py` command creates a new disposable tenant, writes test actions, registers an invalid-domain webhook and replaces [the redacted observations](docs/tms-api.md). It takes at least a minute because of rate limiting. The pilot data goes in the ignored `data/pack/` folder.

See [discovery](docs/discovery.md) and [decisions](docs/decisions.md) for scope and unverified assumptions.

## Brand configuration

Edit [config/brands.yaml](config/brands.yaml) and rebuild the app. The shipped defaults preserve all four actions and languages. To restrict a brand, replace the empty `brands` mapping, for example

```yaml
brands:
  Example:
    tone: friendly
    allowed_actions: [reattempt, address]
    languages: [hi, en]
```

Names match the TMS exactly. Omitted fields inherit defaults. Lists replace the entire default list. Choose `neutral` or `friendly` for the opening, and one or more of `en`, `hi`, `hinglish`, `ta` in fallback order. Allowed actions are `reattempt`, `address`, `payment-mode` and `rto`. An empty action list routes the case to the desk. For customers without a preference, `no_signal_language` sets the reminder and first opt-out acknowledgement fallback. It defaults to Hinglish in the pilot. If disabled with null or excluded by the brand, the first permitted language applies. Detected reply language takes priority. STOP is always active. Invalid settings prevent startup.

**Model cost per delivery** divides estimated model spend in INR on all cases by distinct shipment AWBs with TMS-confirmed delivery. Scheduled attempts alone leave the value at “Not yet known”. This excludes staff, hosting and messaging charges. Rules-only inference incurs no model fees.

## Updating and checking

Keep one copy of the app, the database volume and `OUTBOX_KEY`. Back up PostgreSQL before `docker compose up -d --build --wait`. Migrations run before the app serves traffic. Local Compose listens on this computer only. For a public server, use [`deploy/`](docs/deployment.md).

`uv run python -m scripts.sandbox_check --confirm-booking` books one re-attempt on a new disposable sandbox tenant, through both evaluation routes, and reads it back.

## Known gaps

No real channel, TMS-sent webhook, confirmed delivery, fluent language review, physical phone test or independent security review. There is no failover and no way to change `OUTBOX_KEY`. The [evidence matrix](docs/audit-m10.md) lists the rest.
