# Milestone 9: operations and security

23 December 2026, IST. macOS, Docker PostgreSQL 16, Python 3.12. **Everything here ran locally against a fake TMS and disposable databases.** No sandbox write, deployment or real customer was involved. No delivery is claimed: a scheduled re-attempt stays "not yet known" until the TMS reports `DELIVERED`.

Rechecked later the same day, with two recovery fixes: [recheck](recheck-m7-m9.md).

## Gates

| Gate | Status | Evidence |
| --- | --- | --- |
| Sign-in and roles on every ops route | Passed | Routes are listed from the app itself. Seven kinds of bad credentials get 401, low roles get 403 |
| Per-operator attribution | Passed | Name stored on takeover, reply, hand back, retry, check and close. Customers never see it |
| Tenant isolation | Passed | Another tenant's case and request return 404, and only a count is shown |
| Concurrent takeover | Passed | Four attempts by two people give one owner. The other cannot reply or hand back |
| STOP against pending work | Passed | A cancelled booking that may have landed stays visible until somebody checks the TMS |
| Lost responses and repeated retries | Passed | Five concurrent retries and three concurrent workers give one booking |
| Worker killed after the TMS commits | Passed | Real server process, `kill -9`, new process. One POST, then a read-back |
| Queue age, retries, failures, uncertain results | Passed | **Queue** view and `GET /api/ops/queue` |
| Logs without customer data | Passed | Debug-level journey with an address, a phone number and tokens |
| Retention and deletion | Passed, **period unapproved** | Text and addresses deleted, pending work kept, STOP still works afterwards |
| Backup and restore | Passed | Restored to a second server with matching checksums, then reconciled |
| Least privilege | Passed | Restricted database login, read-only container, no capabilities |
| Metrics match events | Passed | Counts compared with timeline events |
| Automatic alerting | **Open** | Alerts are computed and shown. Nothing sends them |
| Pilot outcomes and targets | **Open** | Defined in [pilot measures](pilot-measures.md). No pilot has run |
| Independent security review | **Open** | Reviewed only by the AI that wrote the code |

## Problems found and fixed

1. Starting with the wrong `OUTBOX_KEY` would have ignored every stored opt-out. It now refuses to start.
2. One unreadable case stopped reminders for everyone. It is now skipped, and a failed worker restarts.
3. After STOP, a booking that had already landed looked cancelled. It now shows as uncertain.
4. Any operator could reply in somebody else's takeover.
5. Read access included the customer's chat link, and so the power to agree on their behalf.
6. Customer text was kept forever.
7. The app used the database superuser and a writable container.

The restore drill also caught a fault in the new reconcile step, which handed the same case over again on each run.

## Commands

| Command | Result |
| --- | --- |
| `.venv/bin/pytest -q` | 563 passed, run as nine parallel parts that together cover every test |
| `.venv/bin/pytest -q -s tests/integration/test_process.py` | Passed. One run was back and settled 9.7s after the kill |
| `.venv/bin/pytest -q tests/integration/test_restore.py` | Passed |
| `./scripts/restore_drill.sh` | Nine checks passed in a separate Compose project. Follows the [runbook](runbook.md) commands |
| `.venv/bin/python scripts/eval.py` | 300/300 and 64/64, zero writes in 76 and 16 no-write cases |
| `.venv/bin/python -m scripts.round3 postfix` | 120/120, tuned set. Rounds 1 and 2 still 48/48, challenge set 32/32 |
| `npm --prefix web run build` | Passed |

The desk was also clicked through in a browser as lead (desktop) and viewer (375 px wide): sign-in, queue, a refused early close, TMS check and timeline.

## Limitations

- **One worker, no failover.** Reply locks, rate limits and queued intake are in memory. A second process is refused by a database lock that needs a direct connection. If the lock is lost while running, the health check fails but the process carries on.
- **`OUTBOX_KEY` cannot be rotated or recovered.** Changing `TMS_API_KEY` starts a new tenant without the old opt-outs.
- Exactly one booking relies on the TMS read-back being current and on it honouring repeated keys. How long it remembers keys is unknown.
- Tokens have no expiry or sign-in limit, and revoking one needs a restart. The browser keeps the token until the tab closes.
- Agents can still open the customer's chat link. Remove that before real customers.
- The TMS key is stored encrypted in each case and stays after retention, so that STOP keeps working. AWBs, brand and timing also stay.
- Erasing one customer on request is not built. Backups need their own deletion.
- A restore loses messages since the backup. An opt-out is recovered only if the TMS recorded it on a known shipment.
- The container restore used an almost empty database. The populated restore ran in the test above.
- The older Playwright journey (`tests/browser.cjs`) and hosted sandbox checks were not rerun.
