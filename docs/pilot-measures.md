# Four-week pilot measures

**No pilot has run.** This fixes the definitions before any result exists. The desk shows the same measures under **Metrics**, from `GET /api/ops/pilot?start=&end=&brand=`. Everything there today is sandbox data.

## Setup

| Item | Rule |
| --- | --- |
| Pilot group | NDRs received in the four weeks from launch, for brands Dellivery names. *Brands not chosen yet* |
| Baseline | The same brands over the four weeks before launch, from Dellivery's own records. **The 31% in the brief is unverified** and its denominator is unknown |
| Comparison | If possible, similar brands without the agent over the same weeks. Before and after alone cannot separate our effect from season or courier changes |
| One shipment | One AWB. Repeat NDRs on an AWB count once, from the first failed attempt |
| Outcome cutoff | A re-attempt has 7 days from booking to show `DELIVERED`. Report on day 35 so the last week can finish |
| Left out | Sandbox and evaluation tenants, and NDRs already closed on arrival. Opt-outs and unreachable customers **stay in** |

## Measures

| Measure | Formula | Target | Today |
| --- | --- | --- | --- |
| Returns | Returned / dispatched shipments | below 24% | **Unknown.** The TMS API gives no dispatched count and we only see returns asked for in chat. Needs a weekly export |
| Re-attempt success | `DELIVERED` / re-attempts booked by the agent, at least 7 days old | above 70% | Unknown until bookings mature and the TMS reports delivery |
| Time to resolve | Median from failed attempt to the TMS accepting the outcome, resolved cases only | below 2 hours | Computed. Read it with the unresolved count, because hard cases are missing from it |
| First contact | Greeting received within 30 minutes / eligible NDRs | every customer | Computed for the simulated inbox only. The desk also reports sending separately |

Each measure carries its own *pending* and *unknown* counts. Pending may still change. Unknown means the evidence does not exist. An unknown is never shown as zero or left out silently.

## Cost

Model spend per delivered shipment = model cost of all cases / distinct delivered AWBs. It stays unknown until a delivery is confirmed. Staff, hosting and messaging are **not measured**, so this is not the cost of a rescue. With no model configured it is ₹0.

### Estimate for finance

**An estimate, not a result.** Ritu asked what a rescue costs and named ₹10 as the limit. No delivery has been seen, so this shows what would have to be true.

| Cost for each failed delivery | Assumption | ₹ |
| --- | --- | ---: |
| WhatsApp messages | 3 delivered messages at ₹0.145. The supplied chats average 2.7: a greeting and one reply for each customer message | 0.44 |
| Server | ₹1,000 a month shared by 2,000 failed deliveries. Both are assumptions | 0.50 |
| Model | None is used | 0.00 |
| **Total without staff** | | **0.94** |

Cost per rescue = cost for each failed delivery ÷ share that ends in a delivery because of the agent.

| Share rescued | Cost per rescue, no staff | Left for desk time within ₹10, for each failed delivery |
| ---: | ---: | ---: |
| 5% | ₹18.80 | None |
| 10% | ₹9.40 | ₹0.06 |
| 20% | ₹4.70 | ₹1.06 |
| 30% | ₹3.13 | ₹2.06 |

- **Messages and server fit the limit** once about 1 failed delivery in 10 is rescued.
- **Desk time decides the rest.** If one case handled by a person cost ₹10, then at 20% rescued only about 1 case in 10 could need a person.
- **Above ₹10 can still pay.** Each return avoided saves the brand ₹150 to ₹200.

[Meta charges](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing) for each delivered business message, replies included, after 1,000 free replies a month. The rupee rate is the higher of two published figures: [₹0.145](https://m.aisensy.com/blog/whatsapp-pricing-update-october-2026/) and [₹0.115](https://www.freepressjournal.in/tech/how-much-does-india-have-to-pay-for-whatsapp-messages-from-october-1). Check Meta's own rate card, any provider's fee and GST before using this. Replace every assumption with real figures in week one.

## Known gaps

- Delivery is polled every 10 minutes for resolved cases that are not returns. The time recorded is when we saw it.
- `DELIVERED` shows the parcel arrived. It does not prove our booking caused it.
- Cases the desk resolves directly in the TMS are not counted as resolved here.
