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

## Known gaps

- Delivery is polled every 10 minutes for resolved cases that are not returns. The time recorded is when we saw it.
- `DELIVERED` shows the parcel arrived. It does not prove our booking caused it.
- Cases the desk resolves directly in the TMS are not counted as resolved here.
