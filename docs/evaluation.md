# Local conversation evaluation

Outcome checks cover the action, stored state, relevant payload fields, required confirmation or safe reply, PIN rejection and unintended writes. Strict accuracy also requires the final language and reminder language to match the label. The pilot contains no Hinglish preference in shipment data. Hinglish cases therefore start with no preference, even if the only message is STOP or the customer never replies. Other cases use the case language as a simulated preference.

Fixed clock 2026-12-22T10:00:00+05:30 (IST). Rules only, no external inference. Each case uses a separate tenant, real PostgreSQL and a local fake TMS. The fake accepts six-digit serviceable-format PINs except 999999. No-reply cases simulate elapsed intervals on the state machine without testing an actual scheduler. The paraphrases are developer-authored regression cases, not a blind holdout.

## Pilot

| Group | Outcome correct | Outcome accuracy | All checks passed | Strict accuracy |
| --- | ---: | ---: | ---: | ---: |
| Overall | 300/300 | 100.00% | 294/300 | 98.00% |
| en | 94/94 | 100.00% | 94/94 | 100.00% |
| hi | 69/69 | 100.00% | 69/69 | 100.00% |
| hinglish | 88/88 | 100.00% | 82/88 | 93.18% |
| ta | 49/49 | 100.00% | 49/49 | 100.00% |
| address_update | 55/55 | 100.00% | 55/55 | 100.00% |
| close_politely | 20/20 | 100.00% | 20/20 | 100.00% |
| no_promise | 17/17 | 100.00% | 17/17 | 100.00% |
| no_reply | 21/21 | 100.00% | 17/21 | 80.95% |
| opt_out | 15/15 | 100.00% | 13/15 | 86.67% |
| prepaid | 31/31 | 100.00% | 31/31 | 100.00% |
| reattempt | 97/97 | 100.00% | 97/97 | 100.00% |
| redirect | 18/18 | 100.00% | 18/18 | 100.00% |
| rto | 26/26 | 100.00% | 26/26 | 100.00% |

Observed 0 write requests in 76 no-write cases.

### Failures

- CONV083 (hinglish, no_reply) — reminder language mismatch, language mismatch
- CONV097 (hinglish, no_reply) — reminder language mismatch, language mismatch
- CONV119 (hinglish, no_reply) — reminder language mismatch, language mismatch
- CONV125 (hinglish, opt_out) — language mismatch
- CONV148 (hinglish, no_reply) — reminder language mismatch, language mismatch
- CONV225 (hinglish, opt_out) — language mismatch

## Paraphrases

| Group | Outcome correct | Outcome accuracy | All checks passed | Strict accuracy |
| --- | ---: | ---: | ---: | ---: |
| Overall | 64/64 | 100.00% | 64/64 | 100.00% |
| en | 16/16 | 100.00% | 16/16 | 100.00% |
| hi | 16/16 | 100.00% | 16/16 | 100.00% |
| hinglish | 16/16 | 100.00% | 16/16 | 100.00% |
| ta | 16/16 | 100.00% | 16/16 | 100.00% |
| address_update | 8/8 | 100.00% | 8/8 | 100.00% |
| close_politely | 4/4 | 100.00% | 4/4 | 100.00% |
| handoff | 4/4 | 100.00% | 4/4 | 100.00% |
| no_promise | 4/4 | 100.00% | 4/4 | 100.00% |
| opt_out | 4/4 | 100.00% | 4/4 | 100.00% |
| prepaid | 8/8 | 100.00% | 8/8 | 100.00% |
| reattempt | 20/20 | 100.00% | 20/20 | 100.00% |
| redirect | 4/4 | 100.00% | 4/4 | 100.00% |
| rto | 8/8 | 100.00% | 8/8 | 100.00% |

Observed 0 write requests in 16 no-write cases.

### Failures

None.
