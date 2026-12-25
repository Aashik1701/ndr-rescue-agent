# Discovery: Dellivery NDR rescue pilot

**Problem.** About 18% of COD shipments fail on the first attempt (NDR). Each return (RTO) costs the brand ₹150–200. The desk reaches about 35% of customers, usually after the parcel is already marked for return.

## Users
| User | Needs |
|---|---|
| Customer | Fix the delivery quickly, in their own language and script |
| NDR desk, 40 people (lead: Fatima) | See every chat, take over, pick up customers who stay silent |
| Ops head (Ritu) | Rescued shipments and cost per rescue |
| TMS team (Karan) | No double bookings, no overload |
| Brands | Fewer returns, no unauthorised promises |

## Process
**Today:** courier fails → desk calls from a spreadsheet → most are not reached → RTO.

**Proposed:** NDR → chat in the customer's language → agree an outcome → confirm → write to the TMS → courier sees it on the next run. No reply: one reminder, then the desk.

## What the 2,000 NDR events say
| Reason | Share | Agent's goal |
|---|---|---|
| Customer not reachable | 38% | New date and slot |
| Address issue | 23% | House number, landmark, serviceable pincode |
| Future delivery requested | 14% | New date and slot |
| Customer refused | 13% | Confirm: re-attempt or RTO |
| COD not ready | 12% | Prepaid link from the TMS, or a new slot |

31% have no stored language, so their first message is in English and Hindi. The 300 sample chats follow templates, so a high score on them does not prove that free wording is understood.

## Success metrics
| Metric | Definition | 4-week target |
|---|---|---|
| RTO rate, pilot brands | RTO ÷ dispatched shipments | 31% → below 24% |
| Re-attempt success | Delivered ÷ re-attempts the agent booked | Above 70% |
| Median time to resolve | Failed attempt → outcome accepted by the TMS | Under 2 hours |
| First message | Failed attempt → first message | Within 30 minutes |
| Cost per rescue | All running costs ÷ deliveries after agent action | ₹10 or less |

Only a **delivered** parcel is a rescue. A booked re-attempt is not. Messages after STOP and double bookings must stay at 0.

## Scope
**In:** intake by webhook and polling; chat in English, Hindi, Hinglish and Tamil; new slot, address, prepaid, RTO and opt-out; one reminder; ops console with takeover; timeline; PII masking.

**Out:** voice calls, payment collection, refunds or discounts, courier routing, order changes, live WhatsApp (a web chat stands in).

## Key decisions
1. **Code decides.** Rules read the message and fixed templates reply. An optional model sees only recognised delivery words, never names, numbers or addresses.
2. **Confirm before writing.** One extra turn, fewer wrong bookings. STOP applies at once.
3. **One idempotency key per action**, stored before the first call and reused on every retry.
4. **Poll as well as subscribe.** The webhook drops events. Live chats come first within 30 calls a minute.
5. **Client rules.** Today to 3 days ahead, never Sunday. Pincode checked before any address write. "I never ordered this" is confirmed once, then RTO. Abuse gets one polite close.

## Risks
| Risk | Mitigation |
|---|---|
| A write succeeds but the response is lost | Read back, then retry with the same key |
| TMS down | Saved queue with backoff. The customer hears "noted", not "booked" |
| Reply misread | Confirmation turn. After two failed tries, the desk |
| Desk and agent reply at once | Takeover silences the agent |
| Few customers reply | Measure in week 1. Voice is the next step |

**Status:** built and tested on sandbox data. Nothing has been measured with real customers. See [pilot measures](pilot-measures.md).

## Questions for the client
1. The RTO rate (31%) is above the first-attempt failure rate (18%). What are the two denominators?
2. How many attempts come before automatic RTO, and when is the cut-off for the next run?
3. Who sends the first WhatsApp message in production?
4. If a prepaid link goes unpaid, does the shipment go back to COD?
