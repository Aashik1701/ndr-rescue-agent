# Operator runbook

For whoever keeps the desk running. Commands are for a local stack and run from the project root. On the production server use the [`rescue` commands](deployment.md#operate). **A scheduled re-attempt is not a delivery.** Only the TMS status `DELIVERED` counts as one.

## Daily check

1. Open **Queue** on the desk. A green line means nobody is waiting and every TMS request is confirmed.
2. If there is an alert, use the table below.
3. Take the cases under **Needs attention**, longest wait first. *Not contacted yet* and *No reply* need nobody now.

| Alert | What it means | What to do |
| --- | --- | --- |
| A background worker has stopped responding | Reminders or TMS requests are not moving | Restart the app. If it returns, read the logs |
| Requests cannot be decrypted | The app has the wrong `OUTBOX_KEY` | Stop the app and restore the key. Never generate a new one |
| A request has waited more than 5 minutes | The TMS is slow, failing or limiting us | Check the TMS, then **Retry now** once |
| The TMS may hold changes we have not confirmed | We sent a request and lost the answer | Follow *Uncertain request* |
| Rejected requests need a review | The TMS refused, or the slot passed | Follow *Rejected request* |
| A customer has waited more than 30 minutes for the desk | Nobody has taken the case | Take it over |
| New shipments cannot be read from the TMS | Polling is failing | Check the TMS key and status. It retries every 3 minutes |

On a server set up from [`deploy/`](deployment.md), `rescue watch` checks every minute, restarts a stuck app and sends these alerts to an outside service. A local stack pages nobody, so somebody has to look.

## Recover a TMS request

Checking, retrying and closing need the **lead** role. None of them creates a new request. A retry reuses the same row, key and content, and a booking is read back from the TMS before anything is sent.

**Uncertain request**
1. **Check TMS.** This only reads.
2. *Applied* and still pending: **Retry now**. The worker sees the booking and confirms it without sending again.
3. *Not applied* and still pending: leave it, or **Retry now**.
4. *Applied*, but the customer sent STOP: the courier may still go. Ask the TMS team to cancel, since the API has no cancel call. Then **Mark handled** with a note.

**Rejected request**
1. **Open case** and read the timeline.
2. Rejected requests are never sent again. If the customer still needs help, take the case over, agree the change and make it in the TMS.
3. **Mark handled** with a short note. Leave out phone numbers and addresses.

**Wrong re-schedule.** Open **Timeline**. **What was agreed** at the top shows the request, our proposal, the reply, the agreed change and the TMS answer. Below it, the timeline shows, in order, what the customer wrote, how it was understood, what we asked, what they agreed to, the saved request and the TMS answer. Compare *Customer agreed* with the message just before it. A second booking is blocked on purpose, so correct it in the TMS.

**Do not** edit `tms_outbox`, delete `suppressions` or resend a request by hand with another key. Those are the three ways to double-book or message somebody who said STOP.

## Takeover

One person owns a taken-over case. Others see the name and cannot reply. A lead can move it by pressing **Take over**. The timeline records who did what.

## Operators and tokens

```sh
docker compose exec app python -m app.config.operators asha agent
```

This prints a token once, for that person only, and an entry for `OPS_OPERATORS` in `.env`. Only the digest is stored. Apply with `docker compose up -d --wait`.

| Role | Can do |
| --- | --- |
| viewer | Read cases, timeline, queue and measures. Phone numbers, addresses, order numbers and the customer's chat link are hidden |
| agent | Viewer, plus take over, reply and hand back. The same details are hidden |
| lead | Agent, plus show the details of one case, check, retry and close TMS requests, and move a takeover |

- **Replace a token on the public server:** run `deploy/new-token.sh root@SERVER judge` on your computer. The old one stops working at once, and the new one is only in `/opt/rescue/operators.txt`. If the app does not start, the old one is put back. Add a role at the end, such as `judge lead`, to change it at the same time.
- **Who looked at a customer's details:** each time is a *Personal details shown* step in that case's timeline, with the name. It stays after the messages are deleted.
- **Rotate without a gap:** add a second entry for the same name, restart, hand over the new token, remove the old entry, restart.
- **Somebody leaves or loses a token:** remove the entry and restart. It stops working at once.
- `OPS_TOKEN` is one shared token for local use, recorded as `shared`. It stops working once `OPS_OPERATORS` has an entry. **Set individual operators before real customers.**

## Secrets

Keep these in a password manager or secret store with at least two people able to reach them, **separate from the database backups**. Never paste values into chat, tickets or logs.

| Secret | If it is lost | If it leaks |
| --- | --- | --- |
| `OUTBOX_KEY` | **Cannot be recovered.** Chats, pending requests and TMS keys in the database become unreadable, and stored opt-outs no longer match customers. The app refuses to start | Whoever also has a database copy can read chats and TMS keys. There is no rotation yet. Replace the TMS key and treat it as a breach |
| `TMS_API_KEY` | Get it from the TMS team | Ask the TMS team to revoke it. See the warning below |
| `POSTGRES_PASSWORD`, `APP_DB_PASSWORD` | Reset in PostgreSQL. The app login is reset at each start | Change it and restart |
| `OPS_OPERATORS` tokens, `WEBHOOK_TOKEN` | Issue new ones | Issue new ones and remove the old |
| `MODEL_API_KEY` | Clear it. The app runs without a model | Revoke it with the provider |

> **Changing the TMS key starts a new tenant.** Cases, opt-outs and duplicate protection belong to the key's hash. After a change the desk looks empty and local opt-outs do not carry over. Do not change it mid-pilot without a migration.

**Key check after storing it.** This prints only whether the stored copy matches the running app. Type the copy at the hidden prompt.

```sh
docker compose exec app python -c "import os,hmac,getpass; print('match' if hmac.compare_digest(getpass.getpass('Stored key: ').strip(), os.environ['OUTBOX_KEY']) else 'DIFFERENT')"
```

## Back up

```sh
umask 077; mkdir -p ~/rescue-backups
```

```sh
docker compose exec -T db pg_dump -U rescue -Fc rescue > ~/rescue-backups/rescue-$(date +%Y%m%d-%H%M).dump
```

Message text, addresses and keys are encrypted inside the dump. AWBs, brands, timestamps and contact hashes are not, so keep it private. The production server does this every 6 hours and keeps an encrypted copy elsewhere. A local stack has no schedule. Anything after the last backup is lost, so take one at least daily and before each update. Delete dumps once they are older than `RETENTION_DAYS`, or deleted text lives on in them.

## Restore

The backup misses whatever happened after it, including opt-outs and bookings. The reconcile step reads every case back from the TMS so those are not repeated. **Do not start the app before it exits cleanly.**

```sh
docker compose stop app
```

```sh
docker compose exec -T db createdb -U rescue rescue_restored
```

```sh
docker compose exec -T db pg_restore -U rescue --exit-on-error --no-owner --no-privileges -d rescue_restored < ~/rescue-backups/FILE.dump
```

```sh
docker compose exec -T db psql -U rescue -d postgres -c 'ALTER DATABASE rescue RENAME TO rescue_before_restore' -c 'ALTER DATABASE rescue_restored RENAME TO rescue'
```

```sh
docker compose run --rm --no-deps app sh -c 'alembic upgrade head && python -m app.services.restore'
```

```sh
docker compose up -d --wait
```

- Reconciling needs one TMS read per case, about 24 a minute. If it reports `unreadable`, run it again.
- Cases booked or closed in the TMS, and cases whose reminder may already have gone out, go to the desk.
- Drop `rescue_before_restore` once the desk has checked the result.
- **Still lost:** customer messages since the backup. Cases created since then are found again if still open, and those customers may get a second greeting. An opt-out is only recovered if the TMS recorded it on a shipment the backup knows about.

## Restart and update

`docker compose restart app` is safe at any time. Saved requests continue. Back up before `docker compose up -d --build --wait`.

If the app will not start:

| Log line | Fix |
| --- | --- |
| `Another worker is using this database` | Stop the other copy. A crashed one frees the lock by itself |
| `OUTBOX_KEY does not match the stored data` | Restore the right key |
| `OPS_OPERATORS must list name:role:sha256 entries` | Fix the entry. The value is not printed |

Application log lines are replaced by a level and source location unless they are fixed text without data. Use the timeline for detail about one shipment.

## Operating limits

- **One app process.** Reply locks, TMS rate limits and queued intake live in memory. A database lock refuses a second process, so there is no failover. It needs a direct PostgreSQL connection, not a transaction-mode pooler.
- About 24 TMS calls a minute for each key.
- The desk queue lists the oldest 100 requests, and a timeline the newest 500 events.
- Text and addresses are deleted `RETENTION_DAYS` after a case last changed (90 by default, an assumption that needs Dellivery's legal sign-off). The case row, technical timeline and opt-out hash stay, so the NDR cannot reopen and STOP still holds.
