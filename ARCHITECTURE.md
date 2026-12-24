# Architecture

A failed cash-on-delivery attempt (an NDR) comes in from the TMS. The assistant asks the customer what to do, confirms it, and writes one change back. The desk watches and can take over.

```mermaid
flowchart LR
  TMS -->|poll every 3 min, or webhook| Intake
  Intake --> Agent
  Customer[Customer chat] <--> Agent
  Hooks[Evaluation hooks] <--> Agent
  Agent -->|confirmed change, or STOP| Outbox
  Outbox -->|same key on every retry| TMS
  Desk[Rescue desk] <--> DB[(PostgreSQL)]
  Agent <--> DB
  Outbox <--> DB
  Agent -.->|allowlisted words only, optional| Model
```

Everything except PostgreSQL runs in **one FastAPI process**: pages, API, intake, reminders and the outbox worker.

## A booking, step by step

1. The NDR is stored once for each tenant and NDR id. The customer's opt-out is checked before any message.
2. Rules read the reply. If they cannot and a model is configured, it sees only recognised delivery words, never an address, name or number. After two failures the desk gets the case.
3. The state machine proposes a change. Nothing is written until deterministic rules see a clear yes. STOP is the exception and applies at once.
4. The request is saved in the outbox before the first call. Its key is a hash of tenant, shipment, NDR, action and content.
5. The TMS is called. Every retry uses the same key and content. If an answer was lost, the shipment is read first, and a change that already landed is not sent again.
6. The customer hears "accepted" only after the TMS accepts. Until then it is "noted".

## Data model

```mermaid
erDiagram
  conversations ||--o{ conversation_events : "timeline"
  conversations ||--o{ tms_outbox : "tenant, awb, ndr"
  suppressions ||--o{ conversations : "contact hash"
```

| Table | Holds | Protects against |
| --- | --- | --- |
| `conversations` | One row for each tenant and NDR: status, brand, times, reminder due time, owner. Session encrypted | Duplicate cases. Unique on tenant and NDR |
| `conversation_events` | Timeline: messages, parse results, consent, TMS requests, takeovers. Text encrypted | Unexplained changes. The app login cannot edit events |
| `tms_outbox` | Each request: key, status, attempts, when it was sent. Content encrypted | Double booking. A unique index allows one re-attempt for each case |
| `suppressions` | Keyed hash of a customer who said STOP | Messaging again. The app login cannot delete them |
| `key_check` | Fingerprint of the encryption key | Starting with the wrong key and missing opt-outs |

## Limits on TMS calls

24 calls a minute for each TMS key, with bursts of 4, under the TMS limit of 30. Live chat goes first, then confirmed requests and STOP waiting to be retried, then new cases, then old ones. Each level lets the next one through regularly, so nothing starves.

## Trade-offs

| Choice | Gain | Cost |
| --- | --- | --- |
| One process | Simple, correct rate limit and locking | No failover. About 6 seconds of delay on a restart |
| Rules first, model optional | Predictable, free, private | Unusual wording goes to the desk. First-try scores on unseen wording were low, see [evaluation](docs/evaluation-summary.md) |
| Confirm before every change | Fewer wrong bookings | One more message |
| One automatic booking for each case | No double visit | A wrong slot must be corrected by the desk in the TMS |
| Web chat with a simulated inbox | The full journey can be shown | Real reach is unknown. No message leaves the system |
| PostgreSQL as the queue | One thing to run and back up | Not built for high volume. The TMS limit is reached first |
| Private chat links | No customer sign-in | Whoever has the link is the customer |

## Security

Operators have their own tokens and a role: viewer, agent or lead. Only token hashes are configured. The app uses a restricted database login in a read-only container without privileges. Logs drop everything except fixed messages. Details: [milestone 9](docs/milestone-9.md), [runbook](docs/runbook.md) and [deployment](docs/deployment.md).

## Code

| Path | Contains |
| --- | --- |
| `app/agent/` | State machine, date and address parsing, reply templates |
| `app/nlu/` | Language and intent rules, masking, optional model |
| `app/services/` | Conversations, intake, outbox, desk, recovery, retention |
| `app/tms/` | TMS client, contracts, rate limit, request keys |
| `app/api/` | Chat, desk, webhook and evaluation routes |
| `app/db/` | Tables, migrations, restricted login |
| `web/` | React pages |
| `deploy/` | Production Compose, Caddy, release, backup and monitoring |
| `scripts/`, `tests/` | Evaluation, sandbox checks and tests |
