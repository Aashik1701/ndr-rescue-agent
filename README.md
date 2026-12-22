# Dellivery NDR Rescue

Milestone 3 adds a deterministic English and Hinglish conversation agent and two evaluation endpoints. The root page checks database readiness. Chat and ops workflows are scheduled for later milestones.

| Directory | Responsibility |
| --- | --- |
| `app/agent/`, `app/nlu/` | Conversation state, local parsing and approved reply templates |
| `app/api/` | Flag-gated evaluation routes |
| `app/tms/` | HTTP client, validated contracts, priority rate limits and operation keys |
| `app/services/` | Conversation persistence, opt-out and durable dispatch |
| `app/db/` | SQLAlchemy models, sessions and Alembic migrations |
| `tests/` | Fake TMS, client tests and PostgreSQL integration tests |
| `web/` | React and TypeScript frontend |
| `scripts/`, `docs/` | Probe, observations and decisions |

## Local run

Use Docker Compose v2. Run these commands from the project root. They append missing secrets without replacing existing values. If starting from .env.example, fill the blank values first.

```sh
umask 077
touch .env
grep -q '^POSTGRES_PASSWORD=' .env || printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 24)" >> .env
grep -q '^OUTBOX_KEY=' .env || printf 'OUTBOX_KEY=%s\n' "$(openssl rand -base64 32 | tr '+/' '-_')" >> .env
docker compose up --build -d --wait
curl -fsS http://127.0.0.1:8000/api/health
```

Open [the readiness page](http://127.0.0.1:8000). Stop with `docker compose down`. Compose applies migrations on startup. Keep both secrets stable for an existing volume. Losing OUTBOX_KEY prevents recovery of pending writes.

## Evaluation endpoints

Set `EVAL_HOOKS=true` in the local .env and recreate the app with `docker compose up -d --build --wait`. The endpoints return 404 by default. They use the caller's sandbox key, independently of any background tenant. Use only disposable sandbox shipments. Confirmations and STOP perform real sandbox writes.

| POST path | JSON request | JSON response |
| --- | --- | --- |
| `/api/eval/conversations` | `{"awb":"AWB","tms_api_key":"KEY"}` | `{"conversation_id":"UUID","messages":[{"text":"…"}]}` |
| `/api/eval/conversations/{id}/messages` | `{"text":"kal shaam"}` | `{"messages":[{"text":"…"}]}` |

Use the returned UUID in place of {id}. Keep it private. It grants access to the conversation. An empty messages list means the agent sent no reply. Calling start again for the same open NDR returns the existing ID without sending another greeting. Missing language preferences get an English and Hindi greeting. Full Hindi and Tamil handling is scheduled for milestone 4.

## Development

Use uv with Python 3.12 and Node 22. The local test suite uses a fake TMS and a disposable PostgreSQL container on a random loopback port. Start Docker and ensure the image is cached first. The fixture only touches its own database.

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
# ndr-rescue-agent
