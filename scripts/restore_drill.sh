#!/bin/sh
# Exercise the runbook's container commands in a separate, disposable Compose project.
# It never reads .env and removes only what it created.
set -eu
cd "$(dirname "$0")/.."
umask 077
work=$(mktemp -d)
project="rescue-drill-$$"
new_key() { openssl rand -base64 32 | tr '+/' '-_'; }
secrets() {
  printf 'POSTGRES_PASSWORD=%s\nAPP_DB_PASSWORD=%s\nOUTBOX_KEY=%s\nAPP_PORT=%s\nCOMPOSE_PROJECT_NAME=%s\nTMS_API_KEY=\nMODEL_API_KEY=\n' \
    "$password" "$limited" "$1" "$port" "$project"
}
password=$(openssl rand -hex 24)
limited=$(openssl rand -hex 24)
port=${DRILL_PORT:-18080}
key=$(new_key)
secrets "$key" > "$work/env"
secrets "$(new_key)" > "$work/wrong"
dc() { docker compose -p "$project" --env-file "$work/env" "$@"; }
trap 'dc down -v --remove-orphans >/dev/null 2>&1; docker image rm "$project-app" >/dev/null 2>&1 || true; rm -rf "$work"' EXIT
ok() { echo "PASS $1"; }
sql() { dc exec -T db psql -U rescue -d "$1" -Atc "$2"; }

dc up -d --build --wait >/dev/null 2>&1
curl -fsS "http://127.0.0.1:$port/api/health" >/dev/null
ok "health check on a fresh stack"
[ "$(sql rescue "SELECT DISTINCT usename FROM pg_stat_activity WHERE usename = 'rescue_app'")" = rescue_app ]
[ "$(sql rescue "SELECT count(*) FROM pg_stat_activity WHERE usename = 'rescue' AND backend_type = 'client backend' AND pid <> pg_backend_pid()")" = 0 ]
ok "app traffic uses the restricted login only"
if dc exec -T app sh -c 'touch /srv/probe' 2>/dev/null; then exit 1; fi
[ "$(dc exec -T app id -u)" = 10001 ]
[ "$(dc exec -T app sh -c 'tr "\0" "\n" < /proc/1/environ | grep -c -e ^APP_DB_PASSWORD= -e //rescue:' || true)" = 0 ]
ok "read-only container, unprivileged user, no owner password in the server process"

if dc run --rm --no-deps -T app python -m app.services.restore > "$work/out"; then exit 1; fi
grep -q "Another worker" "$work/out"
ok "a second process is refused while the app runs"

dc exec -T app python -m app.config.operators asha agent | grep -q "^asha:agent:[0-9a-f]*$"
ok "operator entry created in the container"

sql rescue "INSERT INTO suppressions VALUES ('drill-contact')" >/dev/null
dc restart app >/dev/null 2>&1
dc up -d --wait >/dev/null 2>&1
ok "healthy again after a restart"

# Backup, then lose the row that was written before it.
dc exec -T db pg_dump -U rescue -Fc rescue > "$work/rescue.dump"
dc stop app >/dev/null 2>&1
sql rescue "DELETE FROM suppressions" >/dev/null
dc exec -T db createdb -U rescue rescue_restored
dc exec -T db pg_restore -U rescue --exit-on-error --no-owner --no-privileges -d rescue_restored < "$work/rescue.dump"
dc exec -T db psql -U rescue -d postgres -c 'ALTER DATABASE rescue RENAME TO rescue_before_restore' \
  -c 'ALTER DATABASE rescue_restored RENAME TO rescue' >/dev/null
[ "$(sql rescue "SELECT count(*) FROM suppressions WHERE contact = 'drill-contact'")" = 1 ]
ok "backup restored into a new database"

if docker compose -p "$project" --env-file "$work/wrong" run --rm --no-deps -T app \
  python -m app.services.restore > "$work/out"; then exit 1; fi
grep -q "OUTBOX_KEY does not match" "$work/out"
if docker compose -p "$project" --env-file "$work/wrong" run --rm --no-deps -T app \
  uvicorn app.main:app > "$work/out" 2>&1; then exit 1; fi
grep -q "OUTBOX_KEY does not match" "$work/out"
if grep -q -e "$key" -e "$password" "$work/out"; then exit 1; fi
ok "the wrong key is refused, with a readable reason and no secret in the log"
dc run --rm --no-deps -T app sh -c 'alembic upgrade head && python -m app.services.restore' 2>/dev/null
dc up -d --wait >/dev/null 2>&1
curl -fsS "http://127.0.0.1:$port/api/health" >/dev/null
ok "app serves the restored database"
