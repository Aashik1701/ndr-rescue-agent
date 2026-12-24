# Recheck of milestones 7 and 9

23 December 2026, IST. Apple M2 with 8 cores, macOS 27, Python 3.12.13, disposable PostgreSQL 16. Base commit `12dda4d` plus the uncommitted fixes below.

**No customer was contacted and no parcel was delivered.** Customers were scripted. "Delivered" for a message means a browser or API receipt in a simulated inbox. A re-attempt accepted by the TMS is *scheduled*, not a rescue.

## Problems found and fixed

1. **Confirmed requests and STOP waited behind new intake after an outage.** Recovery used the lowest quota priority: about 19 seconds per TMS call, against a 15-second limit. An 8-second outage took 163 seconds to clear. Recovered requests now come right after live chat, run one at a time for each tenant, and send STOP first. The same step now takes 8 seconds, and STOP 5 instead of 160. One hosted run each.
2. **Address, prepaid and return requests were re-sent without looking first.** That relied on the TMS remembering the key, for an unknown time. They are now read back first, as bookings already were. In the crash test this cut 2 POSTs to 1.

The seven new outbox tests fail without these changes.

## Journeys against the hosted sandbox

`.venv/bin/python -m scripts.recheck --confirm-writes`, about 6 minutes, real clock. The real server process ran against a fresh disposable tenant with its 2,000 open events. A local proxy dropped answers or refused connections. The harness posted the webhooks, each NDR three times.

| Journey | Fault | Result | Changes on the TMS timeline |
| --- | --- | --- | ---: |
| Reschedule, Hinglish | Takeover and hand back, double confirm, lost response | 1 POST, then read back | 1 |
| Address, English | Lost response | 2 POSTs, same key | 1 |
| Refusal, Tamil | Server killed after the TMS committed | 1 POST, then read back | 1 |
| Prepaid, Hindi | Outage and kill, restarted while offline | Told it was noted, confirmed later | 1 |
| STOP, English | Pending booking, outage and kill | Booking never sent, opt-out confirmed | 1 |

In each journey nothing was written before the customer agreed, except STOP. STOP closed the customer's other shipment, and a new one that arrived later got no message. The cancelled booking stayed in **Queue** until a lead checked the TMS and closed it. An agent was refused. The server log held no key, shipment number or phone number.

| Hosted measure | Value |
| --- | --- |
| Quota | 92 calls in 240s, 23.0 a minute, peak 28 in any 60s (limit 30) |
| TMS answers | 83 OK, 6 random 500s, 3 held back by the proxy. 18 more refused in the outages |
| Intake during the first scan | 18 conversations, 4.5 a minute, 539 still waiting in memory |
| Reply to a question | n=7, median 0.03s, slowest 0.08s |
| Confirm with a TMS write | n=3, median 2.3s, slowest 4.9s |
| Any reply during an outage | n=3, about 10s, STOP included |

These samples are too small for a meaningful p95.

## First contact stages

| Stage | Evidence | Hosted run | Browser check |
| --- | --- | ---: | --- |
| Created | Opening message stored | 17 | Yes |
| Dispatched | Published to the simulated inbox | 17 | Yes |
| Delivered | Receipt | 4 | After the inbox opened |
| Opened | Chat visible | 3 | Not while the tab was hidden, then yes |
| Replied | First customer message | 5 | Yes |

Hosted receipts were API calls from the script. One customer replied without a receipt, so replied can exceed opened. The browser check used a local TMS double.

## 2,000-event backlog

`.venv/bin/python -m scripts.backlog`, 15 seconds. TMS double, **virtual clock**, the production limiter and the supplied events with their original times. Nine fresh NDRs were added during recovery.

| Measure | Value |
| --- | --- |
| Quota | 2,440 requests, peak 26 in 60s |
| Throughput | 2,000 in 6,094 virtual seconds, 19.7 a minute |
| Fairness | 9 of 9 fresh NDRs dispatched within 30 minutes, p50 143s, p95 171s |
| Backlog dispatch from the failed attempt | 9 of 2,000 within 30 minutes, p50 216,504s, p95 409,257s |
| Live requests during the backlog | 19 of 19 written, no wait for quota, slowest 87 ms of local processing |
| Injected 429, 500 and timeout | Recovered in 2.8 to 3.0 virtual seconds |
| Dispatch overdue / unknown | 0 / 0 |
| Receipts | None. 2,000 backlog and 7 fresh overdue, 0 unknown timestamps |

The supplied events span five days, so most were over 30 minutes old before the run began.

## Steady arrivals

`.venv/bin/python -m scripts.steady`, 90 seconds. TMS double at 0.3s a call, **clock 60 times faster**, 40 virtual minutes of arrivals and 31 to drain, 20% of webhooks lost. Both the loss rate and the customers are invented inputs. The supplied events average 0.28 a minute, with at most 21 in any 30 minutes.

| Arrivals a minute | Already open | Arrived | Dispatched in 30 min | p50 / p95 | Overdue | Unknown | Requests a minute (peak) |
| ---: | ---: | ---: | ---: | --- | ---: | ---: | --- |
| 0.28 | 0 | 15 | 15 | 3s / 104s | 0 | 0 | 1.0 (6) |
| 0.28 | 2,000 | 12 | 12 | 5s / 150s | 0 | 2,000 | 9.8 (26) |
| 0.7 | 2,000 | 33 | 33 | 10s / 187s | 0 | 2,000 | 10.4 (26) |
| 5 | 0 | 205 | 205 | 4s / 149s | 0 | 0 | 9.0 (27) |
| 5 | 2,000 | 209 | 209 | 15s / 241s | 0 | 2,000 | 16.5 (27) |
| 10 | 0 | 406 | 406 | 57s / 398s | 0 | 0 | 15.8 (26) |
| **20** | 0 | 803 | **670** | 1,342s / 3,093s | **52** | 0 | 24.7 (27) |

- Unknown counts the older open cases, which have no first-contact record.
- p50 and p95 cover dispatched cases only. The 52 at 20 a minute had not been read in, **so the desk's percentages leave them out**. The queue shows how many are waiting.
- The limit lies somewhere between 10 and 20 a minute for each key. A webhook costs two calls. Every scan of 2,000 open cases costs 40.
- Scripted customers waited 0.6 to 1.4 virtual seconds at the median, at most 2.6 at p95.

## Rescue and cost

| Measure | Hosted run |
| --- | --- |
| Re-attempts scheduled | 1 |
| Shipments the TMS shows as delivered | 0, so rescued is **unknown** |
| Returns per dispatched shipment | **Unknown**. The TMS gives no dispatched count |
| Cost per rescue and operating cost | **Unknown**. Model cost was 0 because no model was used |

In the steady scenario the double marked some shipments `DELIVERED`. The desk counted exactly those, separately from scheduled ones.

## Regression

- `.venv/bin/pytest -q`: **571 passed**, in six parts that together cover every test.
- Samples 300/300 and 64/64. Round 3 120/120 scenario and safety, 119/120 language, 0 writes in 64 no-write cases. Rounds 1 and 2 pass. These sets are tuned, so they only show nothing broke.
- `tests/integration/test_restore.py` **failed once** while the hosted run was using the machine. It then passed six times in a row, three of them in parallel under load. The error was not captured. The cause was found later, see the [usability review](usability-review.md#regression).

## Not verified

- Webhooks sent by the TMS itself.
- A full 2,000-event intake against the hosted sandbox. It would take well over an hour of quota.
- A real messaging channel, real customers, physical delivery and the public deployment.
- How long the TMS remembers a key.
- `tests/browser.cjs` was not rerun here. See the [usability review](usability-review.md).
