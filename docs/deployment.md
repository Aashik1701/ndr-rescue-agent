# Deployment plan

25 December 2026, IST. **Live at <https://16-4-47-126.sslip.io>**, deployed by the owner on an AWS server in Mumbai. The plan below recommended DigitalOcean, so its cost and availability figures do not describe this server. See the [public checks](#public-checks) for what was tested and what was not.

## Recommendation

**One DigitalOcean Basic Droplet in Bangalore, 1 vCPU and 1 GB, about US$8 before tax until 31 January.** The existing Compose stack runs on it unchanged, with Caddy in front for HTTPS and encrypted backups sent elsewhere.

```mermaid
flowchart LR
  Visitor -->|HTTPS| Caddy
  TMS[TMS sandbox] -->|webhook| Caddy
  subgraph server [One server, Bangalore]
    Caddy --> App[App, one process: pages, API, intake, outbox, reminders]
    App --> DB[(PostgreSQL volume)]
    Cron[Every minute: check, restart, alert] --> App
  end
  App -->|poll and write| TMS
  Cron -->|pings| Alerts[Alert service]
  DB -->|every 6 hours, encrypted| Store[Storage elsewhere]
  Uptime[Uptime monitor] -->|every 5 minutes| Caddy
```

**Why one process.** Reply locks, the 30-a-minute TMS budget and queued intake live in memory, and a PostgreSQL lock refuses a second process. A second copy would need shared limits and distributed locks for no benefit at this size: the app and database together use about 130 MB, and one process handled 10 arrivals a minute in simulation, against 0.28 in the supplied data. The cost is that there is **no failover**. A restart takes about 6 seconds, during which Caddy holds new requests.

**Why this decides the host.** Platforms that start the new copy before stopping the old one cannot deploy this app, because the new copy waits for a lock the old one still holds.

## Hosts compared

Prices read from the providers' pages on 24 December 2026, in US dollars before tax. Indian GST may be added. Totals to 31 January are my estimates.

| Host | Fits the single process? | Nearest region | To 31 Jan | Notes |
| --- | --- | --- | ---: | --- |
| **DigitalOcean Droplet, 1 GB** | Yes, as rehearsed | Bangalore | **about $8** | [$6 a month](https://www.digitalocean.com/pricing/droplets), billed by the second. [99.99% monthly SLA](https://www.digitalocean.com/sla/cpu-droplets), paid as credit. IPv4 included. Daily host backups add 30% |
| DigitalOcean Droplet, 2 GB | Yes | Bangalore | about $15 | $12 a month. More headroom than measured use needs |
| AWS Lightsail, 1 GB | Yes, same files | Mumbai | about $9 | [$7 a month](https://aws.amazon.com/lightsail/pricing/). Good second choice |
| Hetzner Cloud | Yes, same files | Singapore | not totalled | [From €5.49 a month](https://www.hetzner.com/cloud/). Exact plan and IPv4 price not confirmed |
| Render | Only with a disk attached, which [turns off overlapping deploys](https://render.com/docs/deploys) | Singapore | about $17 | $7 app + $6 database + storage. Managed point-in-time recovery of 3 days. Not rehearsed. The free tier sleeps and its database expires |
| Railway | Only with a volume attached, which [prevents overlap](https://docs.railway.com/guides/healthchecks) | Singapore | about $10 | [$5 a month](https://docs.railway.com/reference/pricing/plans) including $5 of usage. Not rehearsed |
| Fly.io | Probably, with auto-stop off. Not tested | Singapore | about $10 to $55 | Small machine from about $4 (US price). [Managed PostgreSQL](https://docs.fly.io/mpg) $4 or $38 a month |
| Vercel | **No** | – | – | [Functions stop at 300 s on Hobby and 800 s on Pro](https://vercel.com/docs/functions/limitations). Hobby [cron runs once a day](https://vercel.com/docs/cron-jobs/usage-and-pricing). It could host only the pages, which adds a second deployment and nothing else |

**Other costs.** Backup storage: [Cloudflare R2](https://developers.cloudflare.com/r2/pricing/) is free to 10 GB. The project needs a few MB. Alerts: [Healthchecks.io](https://healthchecks.io/pricing/) free plan. Public uptime record: [UptimeRobot](https://uptimerobot.com/pricing/) free plan, every 5 minutes, kept 3 months. Model: none, rules only. Domain: free if you own one, otherwise a free dynamic DNS name.

**Availability.** 99.99% is the provider's promise for the server, not a measurement of this service. Expect a few seconds of delay for each update. If the server is lost, rebuilding takes a new server, the last backup (up to 6 hours old) and one TMS read for each case, about 24 a minute.

## What the owner must do

1. Approve the host and cost.
2. Create the hosting account, enter payment details and create an Ubuntu 24.04 server with an SSH key. I cannot create accounts or enter payment details.
3. Point a hostname at the server.
4. Create the R2 bucket, the alert checks and the uptime monitor, and put their values in `monitor.env`.
5. Keep `.env`, the operator tokens and the `age` private key in a password manager.

## Deploy

On your computer, once. Keep `rescue-backup.key` off the server.

```sh
age-keygen -o rescue-backup.key
```

```sh
ssh root@SERVER 'bash -s' < deploy/setup.sh
```

```sh
deploy/ship.sh root@SERVER --prepare
```

The next command creates a new sandbox tenant and passes its key straight to the server. It never appears on screen.

```sh
curl -fsS -X POST https://d2fx6o52qv8n2b.cloudfront.net/v1/sandbox/tenants -H 'content-type: application/json' -d '{"name":"NDR rescue pilot"}' | jq -r .api_key | ssh root@SERVER /opt/rescue/deploy/rescue init HOSTNAME
```

Fill in `/opt/rescue/monitor.env`, run `rclone config` on the server for the storage, then start it.

```sh
ssh root@SERVER '/opt/rescue/deploy/rescue release $(cat /opt/rescue/.release)'
```

Every later update is one command. It backs up, starts the new image, runs migrations as the database owner, then serves with the restricted login. If the new image is unhealthy, it returns to the old one by itself.

```sh
deploy/ship.sh root@SERVER
```

## Automatic deploys

`.github/workflows/deploy.yml` runs lint, the page build and all tests on every push to `main` and on pull requests. A push to `main` that passes is then built and released. Changes to documents only are skipped. It works only after these two steps.

1. On your computer, allow GitHub to release. This creates a separate key at `~/.ssh/rescue_deploy`. If you do not log in as root, set `REMOTE` as shown at the top of the script.

   ```sh
   deploy/autodeploy.sh root@SERVER
   ```

2. In the GitHub repository, open Settings, Secrets and variables, Actions. Add the contents of that key file as `DEPLOY_SSH_KEY`.

| Question | Answer |
| --- | --- |
| What can the key do? | Send one app image and release it. It has no shell, file copy or forwarding, and cannot read the server's secrets directly. **It can run new app code, and that code can use the app's secrets**, so treat the key and write access to `main` as production access |
| What if the new version is broken? | Failed tests stop it before the server. If it does not become healthy, the old version is started again and the GitHub run fails |
| What if it changed the database first? | It is not reverted by itself. The run fails and names the backup to restore |
| What is not released? | Changes to `docker-compose.yml` or `deploy/`. The run shows a warning. Use `deploy/ship.sh` |
| Does it interrupt users? | The app restarts for a few seconds and Caddy holds new requests |
| What must stay open? | Port 22, because GitHub's addresses change. Sign-in is by key only |
| How is it turned off? | `deploy/autodeploy.sh root@SERVER --off`, or disable the workflow in GitHub |

If the server is replaced, update `deploy/known_hosts` and the two addresses in the workflow.

**Rehearsed on 25 December 2026** on a disposable Ubuntu 24.04 server with real SSH: a good release took 12 seconds. Shell, file copy, forwarding, reading `.env`, a wrong image, a cut-off upload and a release during a restore hold were all refused. A broken app was replaced by the old one. The workflow's checks passed there, 580 tests. The key was allowed on the live server on 25 December and refused a shell, `.env` and an empty upload there. **No release has run from GitHub yet.**

## Operate

All on the server, as `/opt/rescue/deploy/rescue COMMAND`.

| Command | Use |
| --- | --- |
| `status` | Release, containers, database version, disk and newest backup |
| `restart` | Restart and wait until healthy. Saved work continues |
| `rollback` | Previous image. Refused if the database has moved on, because the old code could not read it |
| `backup` | Also runs every 6 hours. Kept 3 days on the server, 14 days encrypted elsewhere |
| `restore` | Dump on standard input. Keeps the replaced database, then reads every case back from the TMS. The app stays stopped if that fails. `resume` tries again |

Restore from the encrypted copy. The private key never reaches the server.

```sh
age -d -i rescue-backup.key FILE.dump.age | ssh root@SERVER /opt/rescue/deploy/rescue restore
```

| Alert | Raised when | How you hear |
| --- | --- | --- |
| Health | The app fails three checks a minute apart. It is restarted too. Also when pings stop, so a dead server is noticed | Alert service |
| Desk | Anything in the [runbook](runbook.md) alert table, or the disk is 85% full | Alert service |
| Backup | A backup or its copy fails, or none arrives | Alert service |
| Public address | The site cannot be reached from outside | Uptime monitor |

Set the expected ping period to 1 minute for health and desk with 5 minutes of grace, and 6 hours with 1 hour of grace for backup.

## Secrets and exposure

- `.env`, `monitor.env` and `operators.txt` are readable by root only. The image contains no secrets. The monitor has a read-only token.
- Only ports 22, 80 and 443 are open, SSH by key only. PostgreSQL has no public port. The app port listens on the server itself only.
- Chat links and the webhook token are part of web addresses, so Caddy logs no requests and removes them from errors.
- **The two evaluation hooks are public by design.** Each caller supplies a TMS key and can reach only that key's data. There is no per-visitor limit, so somebody could fill the database with test cases. The disk alert covers that. Turn the hooks off after judging with `EVAL_HOOKS=false`.
- Use sandbox data only. **Give operator tokens to judges privately.** One in the public repository would let anybody answer as the desk.

## Live check, after approval

```sh
AGENT_TOKEN=… VIEWER_TOKEN=… TMS_API_KEY=… WEBHOOK_TOKEN=… uv run python -m scripts.live_check https://HOSTNAME --confirm-writes --webhook --restart-command "ssh root@SERVER /opt/rescue/deploy/rescue restart"
```

```sh
URL=https://HOSTNAME TOKEN=… node tests/walkthrough.cjs
```

| Check | Evidence to record | Rehearsed locally | Public |
| --- | --- | --- | --- |
| Pages, HTTPS, headers, no API listing | Live check | Pass, local certificate | Pass |
| Desk refuses missing and wrong tokens | Live check | Pass | Pass |
| Desk sign-in and roles | Live check | Pass | **Not done**, needs tokens |
| Both hooks: four actions and STOP, write and read-back | Live check, hosted sandbox | Pass | Pass |
| Restart between proposal and confirmation | Live check | Pass | **Not done** |
| Customer chat in a private window | Browser, phone width | Pass | Pass |
| Full demo with the desk | Walkthrough | Pass | **Not done**, needs a token |
| Webhook sent by the TMS itself | `Webhook accepted` in the app log | Not possible without a public address | **Not done** |
| Trusted certificate | Browser | Not possible | Pass, Let's Encrypt to 24 March 2027 |
| Stays up when idle, through 31 January | Uptime monitor and `uptime.log` | Not possible | **Not done** |

## Public checks

Run from outside on 25 December 2026, 00:04 IST, without signing in to the server or the desk.

| Check | Result |
| --- | --- |
| `scripts.live_check https://16-4-47-126.sslip.io --confirm-writes` | 28 of 28. Fresh sandbox tenants. Viewer, agent, webhook and restart parts not run |
| Customer chat, private window, 390 px wide | Nothing written before Yes, then one evening re-attempt read back from the TMS. The chat survived a reload |
| Page files | Same as this checkout's build. This does not prove which server code is running |
| Ports from outside | 22 open. 5432, 8000 and 2019 closed |
| Health, 8 requests | All answered in about 0.1 s |

**Seen on the server at 00:29 IST, read-only:** set up with `deploy/`, Ubuntu 24.04, x86_64, 1 GB of memory, release `20261224-1824-298a47b`, database `0006_operations`, all three containers up, disk 32% used, SSH by key only, schedule file in place. The first scheduled backup ran at 05:47 IST. Its cost, the alert services and off-server copies were not checked. The hostname contains the server's IP address, so it **stops working if that address changes**.

## Rehearsal

A disposable Docker-in-Docker server limited to 1 GB ran the real scripts and the production Compose files, with a fresh tenant on the hosted sandbox. It was arm64 with a local certificate. The amd64 image was built and started separately. `setup.sh` was **not** run, because it needs a real Ubuntu server.

| Drill | Result |
| --- | --- |
| First release, with migrations | Healthy |
| Live check, with a restart in the middle | 38 of 38 checks. The restart took 6.5 s, and a page request during it was answered after 4 s |
| Broken image | Backed up, refused, old release serving again |
| Update, then rollback | Both healthy, 7 to 8 seconds each |
| Rollback to an image with an older database | Refused with the backup to use |
| App frozen | Restarted at the third failed check, health alert sent |
| App down while requests arrive | Held up to 25 s, then 502. No address or token in the log |
| Backup encrypted, copied, decrypted and restored after deleting data | 19 cases, 6 confirmed requests and 1 opt-out back in 32 s |
| Server restarted | Answering again after 4 s |
| Failed backup copy, and an app on hold after a restore | Alert sent for each, to a local stand-in for the alert service |
| Reminders | 9 silent customers got one reminder each, 30 minutes after the greeting, although the app had been restarted, updated, restored and rebooted in between. None was missed. The later handoff to the desk was not waited for |

The rehearsal found two faults, now fixed: a scheduled backup was skipped if the minute check was running, and Docker took about 90 seconds to notice a frozen app, so the check now asks the app directly.

## Blockers

1. Desk, restart and backup checks need the operator tokens and access to the server.
2. The sandbox may never send webhooks. If so, polling covers intake and this stays unverified.
3. An uptime record until 31 January can only exist after 31 January.
