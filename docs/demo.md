# Demo walkthrough

About 8 minutes. Everything uses sandbox data. No customer is contacted and no parcel moves. **Say so at the start.**

Open <https://16-4-47-126.sslip.io> and use the judge token, which is shared privately. Locally, open <http://localhost:8000> and use the `OPS_TOKEN` from `.env`.

## A way in for people who try it alone

**The customer side is open to everyone.** On the home page, choose why delivery failed and a language, then **Start a demo chat**. No link or token is needed.

The desk can answer customers, so it needs the judge token. Personal details and the link to a customer's chat need the *lead* role ([how to change it](runbook.md#operators-and-tokens)). Give it privately with the submission. **Never put the token in this repository.**

1. Give these steps: open the site, choose **Operations**, paste the token, pick a shipment, press **Show details**, choose **Pilot inbox**, then **Open customer chat**.

2. If you want ready links too, run `uv run python -m scripts.demo_links https://16-4-47-126.sslip.io`. It prints six chats in four languages.

Each demo chat has its own test company, so **STOP** in one does not end another. These chats are not on the judge's desk, and each one says so at the top.

**On the desk, try STOP last.** It covers a phone number. The shipments imported there have their own numbers, but any that somebody creates in the desk's own test company share one, so STOP would end all of those.

At most 10 demo chats a minute and 120 an hour can start, for all visitors together. After that the page asks people to wait. `EVAL_HOOKS=false` removes the demo from the page.

A link keeps working after the reminder. If the customer writes late, the assistant answers, unless a person has taken the case. Anyone with a link can write in that chat, and its messages are deleted on the normal schedule.

`tests/walkthrough.cjs` runs steps 1 to 5 in a private browser window.

## Script

| # | Do | Say |
| --- | --- | --- |
| 1 | Open the home page in a private window. Choose **Operations** and sign in | "40 people work from a spreadsheet and reach about 35% of customers. This contacts them in chat, in their language" |
| 2 | Set the status to a case waiting for a day, in English. Press **Show details**, then **Pilot inbox** and **Open customer chat** | "Personal details are hidden until a lead asks, and the timeline records who did. This inbox stands in for WhatsApp. Nothing is sent outside" |
| 3 | Pick tomorrow and **evening**, **Send**, then **Yes**, **Send** | "Nothing is written before the yes. *Accepted* appears only after the TMS accepts" |
| 4 | As the customer, write "This is wrong, I wanted the morning". On the desk, open **Timeline** | "*What was agreed* shows what they asked, what we proposed, what they agreed to and the TMS answer. Here the booking matches the request, so the customer changed their mind" |
| 5 | **Take over**, reply, then **Hand back** | "The assistant stays silent while a person has the case. It never books a second visit. The desk corrects the slot in the TMS" |
| 6 | Open **Queue**, then **Metrics** | "Waiting, failed and uncertain requests. On Metrics, every number says what it counts. *Not yet known* means there is no evidence. We never show it as zero" |
| 7 | In another chat, write **STOP** | "It applies at once, to all of that customer's shipments. One acknowledgement, then silence" |

STOP covers a phone number, not one chat. The sandbox gives every created test shipment the same number and ignores any other, so created shipments in one tenant all stop together. A booking the TMS already accepted stays booked.

**Correcting the wrong slot is not demonstrated.** The TMS API offers no change or cancel call, so the desk has to do it in the TMS itself.

## Evaluation hooks

Exact contract. Available only with `EVAL_HOOKS=true`, otherwise 404. They need no sign-in. **They make real sandbox writes, so use a disposable tenant.**

| Request | Body | Answer |
| --- | --- | --- |
| `POST /api/eval/conversations` | `{"awb":"…","tms_api_key":"…"}` | `{"conversation_id":"…","messages":[{"text":"…"}]}` |
| `POST /api/eval/conversations/{id}/messages` | `{"text":"…"}` | `{"messages":[{"text":"…"}]}` |

- The second call returns after the agent has finished, including the TMS write. If the TMS does not answer in about 10 seconds, the reply says the request is noted, not booked, and the worker keeps trying.
- An empty `messages` list means no reply, for example after STOP.
- Starting the same open NDR again returns the same id and no second greeting.
- 404: unknown shipment or conversation. 422: invalid body. 502: the TMS refused the key or could not be read. 503: the TMS is unavailable.

```sh
H=http://localhost:8000; T=https://d2fx6o52qv8n2b.cloudfront.net/v1; J='content-type: application/json'
KEY=$(curl -fsS -X POST $T/sandbox/tenants -H "$J" -d '{"name":"demo"}' | jq -r .api_key)
AWB=$(curl -fsS --retry 5 -X POST $T/sandbox/ndr -H "$J" -H "Authorization: Bearer $KEY" -d '{"reason_code":"CUSTOMER_NOT_REACHABLE","language":"en","customer_name":"Pilot"}' | jq -r .awb)
ID=$(curl -fsS -X POST $H/api/eval/conversations -H "$J" -d "{\"awb\":\"$AWB\",\"tms_api_key\":\"$KEY\"}" | jq -r .conversation_id)
curl -fsS -X POST $H/api/eval/conversations/$ID/messages -H "$J" -d '{"text":"day after tomorrow evening"}'
curl -fsS -X POST $H/api/eval/conversations/$ID/messages -H "$J" -d '{"text":"yes"}'
curl -fsS $T/shipments/$AWB -H "Authorization: Bearer $KEY" | jq '{status, next_attempt}'
```

If the chosen day is a Sunday, the assistant says so and asks for another.

## Trade-offs to explain

- **One process.** Correct limits and locks, no failover.
- **Rules before a model.** Private and free, but unusual wording goes to the desk. First-try scores on unseen wording were 35 to 46%.
- **Web chat, not WhatsApp.** The journey is complete, the real reach is unknown.
- **Left out on purpose:** voice, payments, courier routing, a second automatic booking.

## Week one

**No pilot has run.** Definitions are in [pilot measures](pilot-measures.md).

| Day | Do | Go on only if |
| --- | --- | --- |
| Before | Dellivery names the brands, supplies four weeks of returns and dispatch counts, confirms slot cut-offs and approves retention. Fluent reviewers read the replies. A message channel and its template costs are agreed | The baseline and channel exist |
| 1 | One brand, English and Hinglish, desk hours only. The desk reads every conversation | No message after STOP, no double booking |
| 2 | Correct wording problems. Desk checks each booking against the TMS | Every wrong outcome has a cause |
| 3 | Add Hindi and Tamil if reviewers approved them | Desk handles every handoff within 30 minutes |
| 4 | All hours, and a second brand | First contact and queue age are steady |
| 5 | Review with operations and finance. Decide week two | – |

**Stop at once** after any message following STOP, any double booking, or a promise of money. Turn the assistant off by clearing the brand's `allowed_actions`, which sends its cases to the desk.

| Measure | Baseline | Target | Measured |
| --- | --- | --- | --- |
| Returns, pilot brands | 31%, from the brief, **unverified** | below 24% | **Unknown.** Needs dispatch counts |
| Re-attempt success | Unknown | above 70% | **Unknown.** No delivery seen |
| Time to resolve, median | Unknown | under 2 hours | Scripted customers only, not evidence |
| First contact within 30 minutes | Unknown. The desk reaches about 35% at any time | every customer | **Unknown.** In simulation every case was sent in time up to 10 arrivals a minute |
| Cost for each rescued shipment | Unknown | ₹10 | **Unknown.** An [estimate](pilot-measures.md#estimate-for-finance) without staff is about ₹5 if 1 in 5 is rescued |
| Messages after STOP, double bookings | Unknown | 0 | 0 in tests and sandbox runs |
