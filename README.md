# Dellivery NDR Rescue

Milestone 2 adds the async TMS client and encrypted PostgreSQL outbox. The root page checks database readiness. Chat and ops workflows are scheduled for later milestones.

| Directory | Responsibility |
| --- | --- |
| `app/tms/` | HTTP client, validated contracts, priority rate limits and operation keys |
| `app/services/` | Durable dispatch and recovery worker |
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
