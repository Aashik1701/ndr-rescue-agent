# Discovery: Dellivery NDR rescue pilot

## Problem
About 18% of COD shipments fail on the first attempt (NDR). Each return to origin (RTO) costs the brand ₹150–200. The NDR desk reaches about 35% of customers, usually after the shipment is already marked for return.

## Users
| User | Needs |
|---|---|
| Customer | Fix the delivery quickly, in their own language and script |
| NDR desk (40 people; lead: Fatima) | See every conversation, take over, pick up non-responders |
| Ops head (Ritu) | Rescued shipments and cost per rescue |
| TMS team (Karan) | No duplicate bookings, no overload |
| Brands | Lower RTO, no unauthorised promises |

## Today and proposed
**Today:** courier fails → desk calls from a spreadsheet → most are not reached → RTO.

**Proposed:** NDR event → chat message in the customer's language → collect outcome → confirm → write to TMS → courier sees it on the next run. No reply: one reminder, then the desk.

## What the data says (2,000 NDR events)
| Reason | Count | Share | Agent goal |
|---|---|---|---|
| Customer not reachable | 757 | 38% | New date and slot |
| Address issue | 462 | 23% | House number, landmark, serviceable pincode |
| Future delivery requested | 270 | 14% | New date and slot |
| Customer refused | 266 | 13% | Confirm intent: re-attempt or RTO |
| COD not ready | 245 | 12% | Switch to prepaid (TMS sends the link) or new slot |

- All events are COD.
- 613 (31%) have no preferred language. The opening message for these is bilingual (English and Hindi), then follows the customer's reply.
- The preference field has no Hinglish value, so language and script are detected from each reply.
- The 300 sample conversations are heavily templated. A high score on them does not show the agent handles free phrasing, so evaluation also needs a hand-written paraphrase set.

## Success metrics
| Metric | Definition | 4-week target |
|---|---|---|
| RTO rate, pilot brands | RTO ÷ shipments dispatched (denominator to confirm) | 31% → below 24% |
| Re-attempt success | Delivered ÷ agent-scheduled re-attempts | Above 70% |
| Median time to resolve | Failed attempt → outcome accepted by the TMS, resolved cases only | Under 2 hours |
| Time to first message | Failed attempt → first message | Within 30 minutes |
| Cost per rescued shipment | (Model + messaging + hosting) ÷ delivered after agent action | ₹10 or less |

Also tracked: reply rate, duplicate re-attempts (target 0), wrong-outcome rate from a daily sample, messages sent after opt-out (target 0).

A scheduled re-attempt is not a rescue. A shipment counts as rescued only once it is delivered.

## Scope
**In:** NDR intake by webhook and polling; text chat in English, Hindi, Hinglish and Tamil; re-attempt, address, prepaid, RTO and opt-out write-backs; one reminder; ops console with takeover; timeline; PII masking.

**Out for the pilot:** voice calls, payment collection, refunds or discounts, courier routing, order changes, live WhatsApp Business onboarding (a web chat stands in).

## Decisions and trade-offs
1. **Code decides, the model reads.** Rules handle STOP, yes/no, pincodes, dates and slots. A model is called only for messages the rules cannot parse, and returns structured data. It never calls the TMS.
2. **Confirm before writing.** One extra turn, in exchange for fewer wrong bookings. STOP is the exception and applies at once.
3. **Addresses stay away from the model.** Address replies are parsed locally. Unparsed ones go to the desk. This lowers automation but meets the legal constraint.
4. **Idempotent writes.** One Idempotency-Key per intended action, stored before the first call and reused on every retry. The TMS team says it dedupes on this header.
5. **Poll as well as subscribe.** The webhook drops events. Events are deduplicated by NDR id.
6. **Shared rate budget per key (30/min).** Live conversations first, polling second, backfill last.

## Rules
- Re-attempt: today to 3 days ahead in IST, never Sunday; morning, afternoon or evening. If "tomorrow" or "day after" lands on Sunday, offer another day.
- Pincode is checked for serviceability before any address write.
- "I never ordered this": confirm once, then RTO. No arguing.
- Abuse: one polite close with a desk contact, no write-back.
- No refunds, discounts or free delivery. Replies come from approved templates.

## Risks
| Risk | Mitigation |
|---|---|
| Write succeeds but the response is lost | Same Idempotency-Key on retry |
| TMS down or returning 500s | Persisted outbox with backoff; customer is told the request is noted, not booked |
| Misread intent leads to wrong date or false RTO | Confirmation turn; low confidence goes to the desk |
| 30-minute target missed during a spike or outage | Priority queue; alert on oldest unmessaged NDR |
| Desk and agent reply at once | Takeover locks the agent out of that conversation |
| Low reply rate | Measure it in week 1; voice is the next step |

## Status, 24 December 2026
Built and tested on sandbox data. None of the success metrics has been measured with real customers. The current definitions and unknowns are in [pilot measures](pilot-measures.md), and the [evidence matrix](audit-m10.md) covers each requirement.

## Open questions for the client
1. The RTO rate (31%) is higher than the first-attempt failure rate (18%). What are the two denominators, and are pilot brands different from the average?
2. How many attempts happen before automatic RTO, and what is the cut-off time for the next run?
3. Who sends the first WhatsApp message in production, and what does each template cost?
4. If a prepaid link goes unpaid, does the shipment revert to COD?
