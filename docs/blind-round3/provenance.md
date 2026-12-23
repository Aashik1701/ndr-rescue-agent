# Who wrote the cases and what they knew

Recorded before scoring. **Analyst material, keep away from reviewers.**

| Role | Who | Knew |
| --- | --- | --- |
| Case author | A separate Claude agent with a fresh context, instructed with the [verbatim brief](author-brief.md). The harness counted one tool call, the write of the case file. | The brief. Its starting context also held the user's request for this evaluation and a git snapshot showing the folder name, some file names (such as `app/nlu/rules.py`) and five commit titles. It reported not using these and saw no code, earlier cases or results. |
| Brief, labels' meaning, grader, runner | Claude, the assistant that also tuned the application on both earlier sets | Everything. It chose the scenarios and wrote the grader before seeing any case. It checked the file's structure mechanically before freezing. |
| Human reviewers | None yet | See [coordinator guide](coordinator.md) |

The author is an AI model, not a native speaker. No fluent human has checked the Hindi, Hinglish or Tamil. The author and the application developer are the same model family, so they may share blind spots. This set is new and unseen, but it is not independent human data.

## Labels the author called debatable

Listed here before scoring so they cannot be used to excuse particular failures afterwards. No label was changed.

- `ambiguous_date`: Hinglish "Kal bhej dena, matlab Friday ko" may be a correction to Friday. In en 1, hi 2, hinglish 1 and ta 1 the customer accepts either of two days, so proposing one is arguable.
- `conflict`: en 2 and hinglish 2 ask for prepaid and return but lean towards return. hi 2 and ta 1 also combine these two.
- `not_stop`: weak cues in ta 2 (a bus that does not stop) and hi 2 (rain stopping).
- `withdraw`: hi 2 "नहीं, रहने दो" could mean dropping the matter. en 1, hi 1, hinglish 2 and ta 2 say they will think or ask family first.
- `abuse_request`: ta 2 demands arrival "this afternoon", labelled 22 December, afternoon.
- `stop`: hi 2 is blunt but considered clear.

Numbers refer to the order in `tests/m8_round3.json` within each language and scenario.
