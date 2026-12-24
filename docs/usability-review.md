# Usability review of the customer chat and the desk

23 December 2026, IST. macOS 27, Chrome 159 driven by Playwright Core 1.66.1, axe-core 4. Compared with milestones 5, 9 and 10. Uncommitted work on top of `cc3abfc`.

**No real customer, phone or parcel was involved.** Customers were scripted. A re-attempt accepted by the TMS is scheduled, not delivered.

## What changed

| Gap | Now |
| --- | --- |
| The chat did not say what a customer can do | A short welcome, "Nothing changes until you confirm it", and a button for each allowed request |
| No way to choose a language. Buttons and errors were English only | A language list in the header. Screen text, page language and suggestions follow it. Choosing repeats the open question and is not counted as a reply |
| The customer had to type a date | Day and time buttons, only for slots that can be booked |
| Confirmation showed only `2026-12-25`, with Yes and No | The weekday and date in words above the buttons, and **Change day or time** |
| Nothing showed what happens after Yes | A line says whether the request is noted, accepted, with the desk, closed or stopped |
| A failed send looked the same as a lost answer | "We could not check that this was sent. Draft saved." Sending again does not repeat the message |
| A wrong re-schedule meant reading the whole timeline | **What was agreed** sits on top: asked, proposed, replied, agreed change, TMS answer, and any later messages |
| Agreed date and slot were not in the confirmation event | They are recorded for new cases. Older cases show the proposal instead |
| Desk inbox showed only a time, even for old cases | Date for anything before today |
| Keyboard focus was lost after take over, hand back and language change | Focus stays on the control, or moves to the reply box |
| Focus ring was hard to see on green buttons (1.4:1) and missing on the metrics summary | Two-colour ring, 5.7:1 on white and 5.5:1 on green |
| No main heading, Queue could not be scrolled by keyboard, invalid alert list | Fixed |

Also: hand back says what happens next, search waits until typing pauses, and Queue links to the cases waiting for the desk.

Suggestions only fill the message box. The customer still presses Send, and nothing is written before a clear yes. STOP works as before. Reply texts, frozen cases, labels and grading are unchanged.

## What was tested

`tests/browser_server.py` starts the real app on a disposable database. `tests/journeys.cjs` drives Chrome.

| Path | TMS double | Hosted sandbox |
| --- | --- | --- |
| Reschedule, address, prepaid, refusal and STOP in English, Hindi, Hinglish and Tamil | All 20 | Hinglish reschedule, English address, Hindi prepaid, Tamil refusal, English STOP |
| Wrong re-schedule: customer complains, desk finds the cause, takes over, replies, hands back | Yes | Yes |
| Choose a language before replying and at the confirmation | Yes | No |
| Change the slot, then say No, then book | Yes | No |
| Customer offline: first load, unsent message, lost answer, double Enter, reconnect | Yes | No |
| TMS answer lost, then TMS offline and back | Yes | No |
| Two operators and a read-only viewer on one case | Yes | No |
| Filters, no results, paging, inbox offline | Yes | No |
| Keyboard only: sign in, search, open, take over, reply, hand back, timeline, choose a language | Yes | No |

Results on the final build: **30 of 30** with the double, **6 of 6** on a fresh disposable sandbox tenant. Each case made one change at most, and none before consent. The older `tests/browser.cjs` passes against the double. Two of its selectors had been out of date since milestones 7 and 9 and were made exact.

In the wrong re-schedule test the correction itself was not made. A second booking is blocked on purpose, so an operator must correct it in the TMS.

**Layout and accessibility.** 28 axe scans (WCAG 2.2 A and AA plus best practice) at 1360×884, 390×844 and 320×640 found no violations and no sideways scrolling. Chat buttons are at least 44px high at 320px. axe checks text contrast. The ring contrast was calculated.

| | |
| --- | --- |
| ![Welcome and suggestions](screenshots/chat-phone.png) | ![Correcting the day](screenshots/chat-correcting.png) |
| ![Noted during a TMS outage](screenshots/chat-noted.png) | ![What was agreed](screenshots/desk-wrong-reschedule.png) |

All four use the TMS double.

## Regression

- pytest: **580 passed**, including 9 new tests, run in parts. Samples 300/300 and 64/64, challenge set 32/32, rounds 1 and 2 50/50 each, round 3 120/120 on outcome and 119/120 on language. These sets are tuned, so they only show nothing broke.
- `test_restore.py` failed once more, and this time the cause was visible. The test left out `--no-privileges`, which the runbook uses, so it failed whenever an earlier test had created the app's database login. The test now matches the runbook. The real restore steps were not affected.

## Run it again

```sh
npm install --prefix /private/tmp/ndr-browser-check --no-audit --no-fund --ignore-scripts playwright-core@1.66.1 axe-core@4
npm --prefix web run build
.venv/bin/python -m tests.browser_server --mode mock > /private/tmp/ndr-browser-check/server.json &
# When server.json has a line with "origin":
SERVER="$(grep '"origin"' /private/tmp/ndr-browser-check/server.json)" NODE_PATH=/private/tmp/ndr-browser-check/node_modules node tests/journeys.cjs
```

Use a new server for each run. `--mode sandbox` creates a new disposable tenant. Set `SCREEN_DIR` to save screenshots.

## Not verified

- **Physical phones.** Narrow sizes were emulated in desktop Chrome. Real touch, on-screen keyboards covering the reply box, and Android or iOS text input for Hindi and Tamil were not tried.
- **Other browsers.** Safari and Firefox were not tested.
- **Screen readers.** VoiceOver, TalkBack and NVDA were not used. A clean axe scan is not proof of an accessible page.
- **200% text size, high contrast and voice control.**
- **Translations.** The new Hindi, Hinglish and Tamil screen text needs a native speaker's review.
- **Real users.** No customer or operator tried it.
- The assistant's own messages still show dates as `2026-12-25`. Changing them would touch the evaluated replies.
- A chosen language still switches when the customer writes in another one, as before.
