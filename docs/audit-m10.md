# Evidence matrix, milestone 10

24 December 2026, IST. Checked against the client brief, the kick-off call and `INSTRUCTIONS.md`, on commit `c0f958b` plus uncommitted deployment files, one log line and documents.

**Verdict: a strong local build, not a finished submission.** Four of the "done" conditions depend on a public deployment that does not exist. This audit was made by the same AI that wrote the code, so it is a fresh check but not an independent review.

**Where:** *Sandbox* is the hosted TMS sandbox with disposable tenants. *Double* is a local stand-in for the TMS. *Rehearsal* is the production setup on a disposable local server. Every result is from 24 December unless dated.

## Done conditions

| Requirement | Status | Evidence | Owner | Missing |
| --- | --- | --- | --- | --- |
| Both hooks work on the **public URL** against the sandbox | **Not met** | Work in the rehearsal | You: approve a host. Then me | Deployment |
| No duplicate bookings in failure tests | Met | Lost answers, crashes, five simultaneous confirmations: one change each | – | How long the TMS remembers a key |
| Evaluation from a real run, in the README | Met | [Summary](evaluation-summary.md) | – | – |
| README: setup, settings, diagram, deployment, limits | Met | README, [architecture](../ARCHITECTURE.md), [deployment](deployment.md) | You | Your check of the AI usage section |

## What the client asked for

| Requirement | Where it is built | Tested | Result | Owner | Gap |
| --- | --- | --- | --- | --- | --- |
| Reach every customer within 30 minutes | `services/intake.py`, `channel.py` | Double, accelerated clock | Every case sent in time up to 10 arrivals a minute. 670 of 803 at 20 | Dellivery | **Real reach unknown.** The inbox is simulated |
| In the customer's language | `nlu/`, `agent/templates.py` | Double: all four, all actions. Sandbox: one language for each action | 30 of 30 browser journeys | You: find reviewers | No fluent review. First runs on unseen wording: 35 to 46% |
| New slot, address, prepaid, return, written to the TMS | `agent/machine.py`, `services/outbox.py` | Sandbox | All four written and read back | – | – |
| Never double-book | `services/outbox.py`, unique index | Sandbox and double | One TMS change in every case | – | Relies on the TMS read-back being current |
| Today to 3 days ahead, no Sundays | `agent/slots.py` | Sandbox | Sunday refused with valid dates | Me, if wanted | "After 10 days" gets a general reply and the valid dates only on the next turn. Slot cut-off times are assumed |
| House number, landmark, serviceable pincode | `agent/machine.py` | Sandbox | 999999 refused, correction accepted | Dellivery: TMS team | The TMS returns no city, so the old city stays: "Mumbai, 560038" |
| STOP is final | `services/conversations.py` | Sandbox and double | Applied at once, one reply, then silence, on all the customer's shipments | – | Opt-outs do not follow a change of TMS key |
| One reminder, then the desk | `services/intake.py` | Double, and the rehearsal on a real clock | One reminder at 30 minutes for each of 9 silent customers, across restarts. The later handoff only with a double | – | – |
| No refunds, discounts or free delivery | Templates only | Sandbox | Refused, nothing written | – | – |
| Abuse ends politely, a request inside it counts | `nlu/rules.py` | Sandbox | Both correct | – | – |
| No numbers or addresses in AI logs | `nlu/privacy.py` | pytest, server logs | None found. No model is used | – | Never tried with a real model provider |
| The desk sees everything and can take over | `web/`, `services/desk.py` | Browser, double and rehearsal | Two operators, viewer, filters, hand back | – | Not tried by a real operator |
| Rescues and cost for each | `services/pilot.py` | pytest | *Not yet known* without a delivery | Dellivery | **No delivery has ever been seen** |
| Returns below 24%, re-attempts above 70%, under 2 hours | [Pilot measures](pilot-measures.md) | – | **Unknown** | Dellivery | No pilot. No dispatch counts. 31% unverified |

## Engineering requirements

| Requirement | Tested | Result | Gap |
| --- | --- | --- | --- |
| Hook shapes, 404 when off, caller's key only | pytest, sandbox | Exact. Another tenant's shipment gives 404 | – |
| Under 30 calls a minute, live chat first | Sandbox, 4 minutes | 92 calls, peak 28 in any 60 s | – |
| Restart with work waiting | Sandbox: killed, and restarted while offline | Settled 5 s after the TMS returned | – |
| 2,000-event backlog | Double, virtual clock | All read, peak 26 a minute, 19 of 19 live requests written | Not run in full on the sandbox. It needs over an hour |
| Webhook and polling | Polling: sandbox. Webhook: our own calls | Accepted, repeats ignored | **The TMS has never called us.** Needs a public address |
| Sign-in on every desk route, roles | pytest, live check | 401 and 403 as expected | No sign-in limit or token expiry |
| Backup, restore, rollback, alerts | Rehearsal | [All drills passed](deployment.md#rehearsal) | `setup.sh` and real alert services not run |
| Available through 31 January | – | – | **Not started** |
| Accessibility and layouts | axe, desktop and two phone widths in Chrome | 28 scans, no violations | No real phone, Safari, Firefox or screen reader |

## Test runs

| Command | Result |
| --- | --- |
| `pytest -q` in this checkout | 580 passed |
| `pytest` in a clean clone of the public repository | 422 + 158 = 580 passed. Page build and lint clean |
| `scripts/eval.py`, `scripts.holdout`, `scripts.blind`, `scripts.round3 postfix` | 300/300, 64/64, 32/32, 48/48 twice, 120/120 |
| `scripts.recheck --confirm-writes`, sandbox | All journeys passed |
| `scripts.backlog`, `scripts.steady`, `scripts/restore_drill.sh` | Passed, same figures as on 23 December |
| `tests/journeys.cjs`, double | 30 of 30 |
| `scripts.live_check`, rehearsal | 38 of 38 checks |
| `tests/walkthrough.cjs`, rehearsal, private window | 7 of 7 steps |
| 12 awkward conversations through the hooks, sandbox | No wrong or repeated write. The two gaps above |

## Secrets and personal data

| Check | Result |
| --- | --- |
| gitleaks, all 14 public commits | No leaks |
| gitleaks, current files | One finding, an empty `WEBHOOK_TOKEN=` line in `.env.example`. False alarm |
| Values from the local `.env` in history or files | None |
| The pack's 2,000 phone numbers in history or files | None |
| `.env` and the pilot pack | Ignored by git, never committed |
| Visible in public history | The author's email address, on every commit |

## Public repository

`github.com/Aashik1701/ndr-rescue-agent` **is already public**, at `c0f958b`. It does not contain today's work. The instructions say to publish after the brief unlocks, so check that this timing is allowed. `prompt.md`, `INSTRUCTIONS.md` and the root `discovery.md` are not committed. Decide whether they should be.

## Remaining actions, in order

| # | Action | Who | Evidence that closes it |
| --- | --- | --- | --- |
| 1 | Approve host and cost, create the account and server, choose a hostname | You | Server reachable |
| 2 | Deploy, then run the live check and walkthrough on the public address | Me, after 1 | Saved output, trusted certificate |
| 3 | Register the webhook and look for `Webhook accepted` | Me, after 2 | Log line, or a note that the sandbox does not send |
| 4 | Turn on alerts, off-server backups and the uptime monitor | You create the accounts, I connect them | One test alert, one restored copy, public status page |
| 5 | Try it on a real phone, and in Safari | You | Notes and screenshots |
| 6 | Fluent review of Hindi, Hinglish and Tamil | You find reviewers | Completed rating sheets |
| 7 | Review and commit today's work, then push | You authorise | Clean clone of the new commit passes |
| 8 | Check the repository's publishing date, the AI usage section and your self-attestation | You | – |
| 9 | Submit the link, repository and judge token | You | – |
| 10 | Keep it running and check weekly until 31 January | Both | Uptime record |

A real pilot also needs Dellivery to name brands, supply the baseline, choose a messaging channel and approve retention.
