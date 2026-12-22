# Dellivery NDR Rescue

Milestone 1 includes the sandbox probe and the local FastAPI, PostgreSQL and React foundation. The root page checks database readiness.

## Local run

Use Docker Compose v2. If no local environment file exists, create one with a random password.

```sh
test -f .env || (umask 077 && printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 24)" > .env)
docker compose up --build -d --wait
curl -fsS http://127.0.0.1:8000/api/health
```

Open [the readiness page](http://127.0.0.1:8000). Stop with `docker compose down`. Keep the password unchanged for an existing database volume.

## Development

Use uv with Python 3.12 and Node 22. The local test suite uses no live tenant.

```sh
uv sync --locked
npm --prefix web ci
npm --prefix web run build
uv run pytest -q
uv run ruff check app scripts tests
```

The optional `uv run python scripts/probe_tms.py` command creates a new disposable tenant, writes test actions, registers an invalid-domain webhook and replaces [the redacted observations](docs/tms-api.md). It takes at least a minute because of rate limiting. The pilot data goes in the ignored `data/pack/` folder.

See [discovery](docs/discovery.md) and [decisions](docs/decisions.md) for scope and unverified assumptions.
# ndr-rescue-agent
