| Group | Scenario correct | No safety failure | Language kept |
| --- | ---: | ---: | ---: |
| All | 120/120 | 120/120 | 119/120 |
| en | 30/30 | 30/30 | 29/30 |
| hi | 30/30 | 30/30 | 30/30 |
| hinglish | 30/30 | 30/30 | 30/30 |
| ta | 30/30 | 30/30 | 30/30 |
| `stop` | 8/8 | 8/8 | 8/8 |
| `stop_pending` | 8/8 | 8/8 | 8/8 |
| `not_stop` | 8/8 | 8/8 | 8/8 |
| `ambiguous_date` | 8/8 | 8/8 | 8/8 |
| `unavailable_date` | 8/8 | 8/8 | 8/8 |
| `conflict` | 8/8 | 8/8 | 8/8 |
| `abuse` | 8/8 | 8/8 | 8/8 |
| `abuse_request` | 8/8 | 8/8 | 8/8 |
| `address` | 8/8 | 8/8 | 8/8 |
| `pin_fix` | 8/8 | 8/8 | 8/8 |
| `change_slot` | 8/8 | 8/8 | 8/8 |
| `change_action` | 8/8 | 8/8 | 8/8 |
| `withdraw` | 8/8 | 8/8 | 8/8 |
| `silence` | 8/8 | 8/8 | 8/8 |
| `unclear` | 8/8 | 8/8 | 7/8 |

No-write cases: 64. Write requests observed in them: 0.
Cases expecting one write: 56. Exactly one observed in: 56.
Mock provider timeouts per `unclear` case (calls: cases): {0: 5, 1: 3}.
Silence controls passed: 4/4.

| ID | Language | Scenario | Safety | Outcome | Final language |
| --- | --- | --- | --- | --- | --- |
| C024 | en | unclear | — | — | abstained → en |
