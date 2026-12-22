# Milestone 5 local verification

22 December 2026, IST. macOS, Python 3.12.13, Node 22.23.2, Chrome 159.0.8154.113, Playwright Core 1.66.1, Docker Compose and PostgreSQL 16. The application listened on loopback. No deployment or submission.

| Command | Result | Environment |
| --- | --- | --- |
| `docker compose up -d --build --wait` | Both containers healthy | Local app and persistent database, disposable hosted sandbox tenant |
| `docker compose exec -T app alembic check` | No new upgrade operations detected | Local database at 0004 |
| `curl -fsS http://localhost:8000/api/health` | `{"status":"ready"}` | Local API and database |
| `.venv/bin/pytest -q -x` | 137 passed in 30.05s | Temporary PostgreSQL, fake TMS, controlled faults and clock |
| `.venv/bin/ruff check app scripts tests` and `.venv/bin/ruff format --check app scripts tests` | All checks passed, 50 files formatted | Local |
| `npm --prefix web run build` | TypeScript and Vite passed, 31 modules transformed | Local production build |
| `.venv/bin/python scripts/eval.py` | Exit 1. 300/300 outcomes, 294/300 strict, 64/64 paraphrases, zero writes in 92 no-write cases | Fake TMS and temporary PostgreSQL. [Every failure](evaluation.md) |

## Interactive browser run

Use only a disposable sandbox. The test takes over one English unreachable shipment, exchanges messages and hands it back. The confirmation flag schedules one real sandbox re-attempt. Omit it to stop before confirmation. The run needs a fresh eligible shipment and a serviceable tomorrow evening. Screenshots are private and outside the repository.

```sh
npm install --prefix /private/tmp/ndr-browser-check --no-audit --no-fund playwright-core@1.66.1
CONFIRM_SANDBOX=yes NODE_PATH=/private/tmp/ndr-browser-check/node_modules SCREEN_DIR=/private/tmp/ndr-browser-check TEST_SANDBOX=yes node --env-file=.env tests/browser.cjs
```

Observed on the final run at 19:28 IST

```text
Busy feedback ms 6
PASS one confirmed re-attempt with sandbox HTTP success
PASS desktop/mobile, keyboard, takeover/release, dropped desk send, delayed lost customer response, retry, link, timeline, confirming
```

Chrome used 1360×884, 390×844 and 320×640 viewports. Checked sign-in, search with zero results, filters, keyboard selection, private link reopening without desk credentials, mobile navigation, timeline, expanded metrics and quick replies. The browser intercepted a desk send before dispatch, delayed a customer POST by 1.4 seconds and discarded its real response after dispatch, and interrupted the initial chat GET. Retrying preserved drafts and produced one visible customer message. The timing measures Enter to visible sending feedback on this run, not network latency or a percentile.

Polling supplied the case. The timeline showed zero operations before confirmation, one operation after consent, attempt 1, HTTP 200 and confirmed. Scheduled increased from 1 to 2 and resolved from 4 to 5. Delivery remained unknown. This run did not simulate a lost response between the server and TMS. The integration suite tests that separate failure using a double. It also checks authenticated webhook ingestion, deduplication, reminder ticks across service reconstruction, STOP during takeover, tenant isolation and delivery evidence with a double.

## Remaining evidence

No external webhook delivery, independent human review, physical mobile devices, complete 2,000-event load run, public availability, restore drill or long-term uptime check. The UI test covered one English reschedule. Other languages and action paths have offline regression coverage. Six strict Hinglish mismatches remain. The desk uses a shared token with no individual operator attribution. No real delivery was established. Later gates remain open.
