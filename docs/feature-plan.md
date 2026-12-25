# Website baseline and feature plan

25 December 2026, IST. Audit of the customer and desk screens, on commit `fd85405`. The audit itself changed no product code. [Entry and links](#entry-and-links-done) are now done.

**The main journeys work. The gaps are around them:** wrong links, getting a person, finding the most urgent case, and losing your place.

**Results:** pytest 422 + 158 = 580 passed. Browser journeys 30 of 30. Page build clean.

**How it was checked.** Chrome on this Mac, the real app, a disposable database and a TMS double. All people and shipments were synthetic. **The live site was not part of this audit**, and its desk has never been tested end to end. This was made by the same AI that wrote the code. No customer or operator took part.

## What works

| Flow | Evidence |
| --- | --- |
| Reschedule, address, prepaid, return and STOP in four languages. Nothing is written before a yes, except STOP | `tests/journeys.cjs`, 20 journeys |
| Choose a language, change the slot, say no, then book | Same file |
| Customer offline, lost answer, double Enter. No repeated message | Same file |
| Lost TMS answer and TMS outage shown as noted, not booked | Same file |
| Desk filters, no results, paging, two operators and a viewer, keyboard only | Same file |
| Wrong reschedule traced in the timeline, taken over and handed back | Same file |
| Layout and automated accessibility at three sizes | 28 axe scans, no violations |

## Gaps, most important first

A ✓ means fixed since the audit.

**Seen** means reproduced in the browser. **Code** means read in the source, not tried.

| # | Gap | How known | Where | Area |
| --- | --- | --- | --- | --- |
| 1 ✓ | **Customers cannot reliably reach a person.** Only set English phrases work. "Can I speak with someone from support?" and requests in Hindi, Hinglish and Tamil got the general menu. No button offers it. A second unclear message does reach the desk | Seen, 4 of 5 requests failed | `machine.py:300` | Help |
| 2 ✓ | **A mistyped chat link shows raw code**, `{"detail":"Invalid request"}`. An unknown page shows `{"detail":"Not Found"}` | Seen | `main.py:135`, `main.py:162` | Entry |
| 3 ✓ | **The inbox does not put urgent cases first.** It sorts by last update. A row does not say how long the customer has waited, although the database records it | Seen | `desk.py:148` | Queue |
| 4 ✓ | **Refreshing the desk loses the open case and all filters.** Back leaves the desk, because the address never changes | Seen | `Desk.tsx:111` | Navigation |
| 5 ✓ | **Times follow the device, not India.** A New York browser showed 24 Dec, 08:54 pm for a message sent 25 Dec, 7:24 am IST. Slots are always IST, and nothing says so | Seen | `api.ts:149` | Reschedule, Detail |
| 6 ✓ | **When the desk session ends, a half-written reply is lost** and nothing explains the return to sign-in | Seen | `api.ts:77`, `Thread.tsx:160` | Takeover |
| 7 ✓ | **The desk cannot see the shipment itself:** TMS status, booked slot, payment mode. It must be read from the event list | Code, and the API fields | `desk.py`, `detail` | Detail |
| 8 ✓ | **Any crash or failed script leaves a blank page**, with no message or reload button | Seen | `main.tsx:175` | Conversation |
| 9 ✓ | Address confirmation is one long sentence. A new slot gets a clear summary card | Seen | `desk.py:214` | Address |
| 10 ✓ | The same sign-in message covers a wrong token and no connection | Seen | `main.tsx:149` | Entry |
| 11 ✓ | An unknown chat link says "Conversation unavailable", offers a pointless Retry and keeps asking the server every 4 seconds | Seen | `api.ts:134` | Entry |
| 12 ✓ | The entry form waits for the health check. With a 5-second delay it appeared after 5.4 seconds | Seen | `main.tsx:184` | Entry |
| 13 ✓ | A lead takes a case from a colleague with one click and no warning. The colleague's reply box closes, and only the footer says who has it | Seen | `Thread.tsx:341` | Takeover |
| 14 ✓ | A customer's unsent text is lost on refresh | Seen | `Thread.tsx:160` | Conversation |
| 15 ✓ | Summary figures have no definitions or time window. The pilot API accepts dates and a brand, but the screen does not offer them | Code | `desk.py:91`, `Queue.tsx:186` | Metrics |
| 16 ✓ | After asking for help, further messages get no sign that anyone has seen them. The line stays "Our delivery desk will reply here" | Seen | `Thread.tsx` | Help |
| 17 ✓ | The assistant writes dates as `2026-12-26`. Changing this touches replies used in the evaluation | Seen | `machine.py`, `proposal` | Reschedule |

## Empty, loading and error states

| Screen | Empty | Loading | Error |
| --- | --- | --- | --- |
| Entry | – | Blocks the form (12) | Too vague (10) |
| Chat | Good | English only until the case loads | Good when offline. Weak for a bad link (2, 11) |
| Simulated inbox | Good | Good | No way out |
| Desk inbox | Good, separates "none yet" from "no match" | Good | Good |
| Case | Good | Good | Good. Sign-out loses work (6) |
| Queue and measures | Good, unknown stays unknown | Good | Good |

## Plan

Size is relative: S is a small change, M touches the API or several screens, L is several of those.

| Area | Do this | Size | Keep safe |
| --- | --- | --- | --- |
| Entry | Friendly pages for bad, unknown and missing links. Separate sign-in errors. Show the form at once. Explain "private link" and "desk token" | S | Do not reveal whether a link once existed |
| Conversation | Recovery screen for crashes. Keep a customer's draft for this tab only | S | Never store sent messages. Clear the draft on STOP |
| Address | Summary card for the address before Yes | M | Address stays out of logs and any model. Do not offer a "current address" the TMS does not return |
| Reschedule | Show India time everywhere, with a label. Card for expired choices | S | Leave the evaluated reply wording alone, unless you choose otherwise |
| Help | "Talk to a person" button, and the same request in four languages. Show requested, waiting and with a named role | M | STOP first. No promised reply time. Language rules need new tests, and the frozen sets must still pass |
| Queue | "Needs attention" order, waiting time on each row, a "mine" filter | M | Same tenant and role checks |
| Detail | Shipment panel from data we already store, marked with its age | M | No phone or full address for viewers. No extra TMS call for each view |
| Takeover | Ask before taking a colleague's case. Keep the draft and explain a sign-out | M | Audit entry stays. Draft cleared on sign-out by choice |
| Navigation | Case, filters and page in the address. Back closes the case | M | Search text and the customer link must not enter browser history. Use the desk-only case reference |
| Metrics | Definitions, a date range and brand filter | M | Rescued only when the TMS confirms delivery |
| Access | Missing names on filters, reduced motion check, languages on early screens | M | No invented translations. Native review still needed |
| Review | Turn each "Seen" gap into a permanent browser test, then run everything | M | Report local and live results apart |

**Recommended order:** entry, help, queue, navigation, then the rest as listed. Gaps 1 to 4 affect the most people.

**Decided:** the assistant writes "Saturday 26 December" instead of `2026-12-26`. See [Reschedule](#reschedule-done).

## Entry and links, done

| Before | Now |
| --- | --- |
| A mistyped link or unknown page showed raw code | A page says what to do next. Programs still get JSON, and the status is still 404 |
| An unknown chat link offered Retry and asked every 4 seconds | Same page, asked once. It never says whether a link once existed |
| One message for every sign-in problem | Wrong token, no connection and service down each have their own. The typed text stays and gets the focus |
| The form waited for the health check | It shows at once |
| Nothing explained a private link or a desk token | A line under each box does. The page also says that no real messages are sent and no parcels move |
| A link with a trailing slash or tracking text was refused | It opens |
| After scheduled deletion, a chat said "No messages yet" | It says that older messages were deleted |

Chat links do not expire in this product, so there is no expiry message. The four translations of the last line need a native review. The page for a wrong link is in English only, because the customer's language is not known there.

Tested with `entry and wrong links` in `tests/journeys.cjs`, `tests/test_app.py` and `test_operations.py`, on this Mac only.

## Help, done

| Before | Now |
| --- | --- |
| Only set English phrases reached a person | Common requests in English, Hinglish, Hindi and Tamil do. "The agent was rude" and "I don't want to talk to an agent" do not |
| No button offered it | "I want to talk to a person" is always among the suggestions. It fills the box, and the customer sends it |
| The line under the chat never changed while waiting | It says: waiting for a person, message saved but not answered, a person has joined, or the assistant is back. No reply time is promised |
| The desk could not see why a case arrived | The timeline says "Customer asked for a person" |

STOP still comes first, and a "yes" sent while waiting books nothing. No phrase in the saved test sets changes behaviour.

Limits: a request for a person sent while a booking is still being saved gets the "being saved" reply, so the customer must ask again. Rules cannot catch every wording, but the button always works. The new Hindi, Hinglish and Tamil lines need a native review.

Tested with `tests/test_person.py`, `test_desk.py` and `asking for a person` in `tests/journeys.cjs`, on this Mac only.

## Queue, done

The inbox now puts the most urgent cases first, in this order. Within a group, the longest wait is first.

| Order | Row says | Meaning |
| ---: | --- | --- |
| 1 | Opt-out not accepted | The TMS refused a STOP and nobody has reviewed it |
| 2 | Waiting 12m, "Needs help" | A customer is with the desk and nobody has taken the case |
| 3 | Waiting 12m, "With asha" | Somebody took the case, but the customer has no answer yet |
| 4 | Update delayed | A TMS update has been pending for over 5 minutes |
| 5 | Failed 2d ago, "No reply" or "Not contacted yet" | The reminder ran out. Nobody is waiting. If the customer writes later, the assistant answers and the case leaves this group |

Everything else follows, newest first. "Needs attention" shows groups 1 to 4 and "Mine" your own cases, each with a count. Group 5 is left out: on the live sandbox data 1,997 of 2,000 customers had never replied, which made the filter useless. Viewers have no "Mine", because they cannot take a case.

The wait comes from the messages, not from the stored handoff time, which only keeps the first handoff. It stops when the desk replies and starts again with the customer's next message. No database change was needed.

Measured on this Mac with 20,000 cases and 6,000 of them waiting: about one second per refresh. On the live server, with 2,000 cases: about 0.1 seconds.

Limits: the "oldest handoff" figure in the Queue view and its alert still use the first handoff time, so they can show a longer wait than the inbox. When the order changes while someone moves between pages, a case can appear twice or be missed until the next refresh.

Tested in `test_desk.py` and `urgent cases first` in `tests/journeys.cjs`, on this Mac only.

## Navigation, done

The desk's address now holds the view (Inbox or Queue), filters, page and open case. Refresh keeps them, and Back undoes them one at a time. No database change was needed.

- **Case links:** the address uses the desk's own reference, not the id that opens the customer's chat. A colleague can open the link after signing in. Another company's case gives the same "not available" answer as a case that does not exist.
- **Search text** stays in the browser tab, not in the address or history. It survives a refresh and is forgotten on sign-out. Back does not undo it.
- **Case to case** is one step, so Back always closes the case and returns to its row in the list.
- **Bad addresses:** unknown values are ignored, and a page past the end moves to the last page.

Limits: paging still counts rows, so a case can move between pages when the order changes. If a session ends by itself, the desk opens at the start after sign-in.

Tested in `refresh, back and links` in `tests/journeys.cjs` and `test_operations.py`, on this Mac only.

## Conversation, done

| Before | Now |
| --- | --- |
| A crash or failed script left a blank page | A short message and a reload button. If the script never starts, the message appears after 5 seconds |
| Unsent text was lost on refresh | It stays in that browser tab. It is removed once sent, on STOP, and when the chat is deleted |
| When a message arrived but its answer was lost, the page still said it could not check | The page finds the message in the chat and empties the box |
| Times followed the device | Every time is India time, on the desk too. The day heading says IST |

The unsent text keeps its submission ID, so sending it again after a refresh cannot repeat the message.

Limits: unsent text can include an address, and it stays on the device until the tab closes. Desk drafts are still lost on refresh. The new line for a crashed page needs a native review in Hindi, Hinglish and Tamil. The page that never starts is in English only.

Tested in `unsent text`, `page fails to load`, `times in India` and `customer connection loss` in `tests/journeys.cjs`, on this Mac only.

## Address, done

- **Card before Yes:** the new address is shown on its own card, with the city and PIN on a separate line. It is taken from the assistant's own question, so it cannot differ from what a yes confirms. The API sends no extra address text.
- **Correction:** "My address is wrong" is offered beside Yes and No. The customer can send a new address, or only a new PIN.
- **An old yes confirms nothing.** Each message says what was last on the customer's screen. If the proposal changed since then, in another tab for example, the assistant asks again and sends nothing. This covers every action. STOP and No always work.

These already worked and now have their own tests:

| Case | What the customer sees |
| --- | --- |
| PIN is incomplete or not served | Asked again. The third bad PIN goes to the desk |
| TMS refuses the address after a yes | Asked for another PIN. Never "confirmed" |
| No answer, or an answer without the new address | "Request noted", not confirmed, or a person takes over |
| The same tap twice | One message, one change |

Limits: the current address is not shown, because the customer page does not receive it. The parts are not labelled. A page opened before this release does not send its position, so its yes works as before.

Tested in `test_address.py`, and in `address card and old yes` in `tests/journeys.cjs`, on this Mac only.

## Reschedule, done

- **Readable dates.** The assistant writes "Saturday 26 December", and the same in Hindi and Tamil. The buttons fill the message box the same way. The TMS still gets the exact date.
- **Copying a date back works.** Each written date is read back as the same day in all four languages, for a full year of start days, in `test_multilingual.py`.
- **India time** is named on the slot buttons and on the card.
- **A slot that passes while the customer decides** is crossed out. "Yes" is no longer offered, and the days still open are shown. The server checks again before it books, asks for another slot and never picks one itself.
- **Two screens with different slots:** a yes only counts for the latest question, so one slot is booked, once.

A lost TMS answer already showed "Request noted", not "booked". That did not change.

**Evaluation after the change:** pilot cases 300/300, paraphrases 64/64, holdout 32/32, round 3 120/120 with language kept in 119 of 120 (C024 fails, as before). No writes in no-write cases. All of these cases were used for tuning before, so this shows that nothing broke. It is not proof on unseen messages. The grading does not look at how a date is written. The review transcripts were rebuilt with the new dates.

Limits: slots are only named morning, afternoon and evening, because the TMS gives no exact hours. The Hindi and Tamil dates and the new "no longer available" line need a native review.

Tested in `test_reschedule.py`, and in `slot that has passed` in `tests/journeys.cjs`, on this Mac only.

## Detail, done

Each case now has a "Shipment" panel. Closed, it shows the newest change and its state. Open, it shows when and why the delivery failed, the new slot, the payment type, whether it was delivered, and every change we asked the TMS to make.

| State | Meaning |
| --- | --- |
| Queued, Retrying | Not accepted by the TMS yet. It sends by itself |
| Uncertain | It was sent and we do not know if it landed. If a lead checked, the finding is shown |
| Confirmed | The TMS showed the change back to us |
| Rejected | The TMS did not accept it, or it can no longer be sent |
| Cancelled | A STOP or a brand rule ended it before it was sent |
| Blocked | The stored request cannot be read |

These are the same states as in the Queue view. The timeline now says "Confirmed by the TMS", "Not confirmed yet" or "Not accepted by the TMS" instead of raw codes.

- **Our records only.** Opening a case never calls the TMS. The panel says when the TMS last answered, and that the shipment may have changed since.
- **Unknown stays unknown.** A booking is never shown as a delivery. A payment link is never shown as paid.
- **No new personal data.** The panel has no name, phone or address. All three roles see the same facts. The customer's page gets none of this.
- **Partial data** says "Not recorded", for example after scheduled deletion.

Limits: the live TMS status is not shown, because we do not store it. The payment type is from the day the delivery failed. A STOP sent from the customer's other parcel is shown in the line above the panel, not in it.

Tested in `test_detail.py`, and in the `wrong reschedule`, `TMS outage` and `layouts` journeys, on this Mac only.

## Takeover, done

- **A lead is asked first.** Taking a colleague's case shows who has it, when they last replied, and what happens next. "Leave it" is selected at first, so Enter alone moves nothing.
- **An old screen cannot act.** Each button sends the name that was on screen. If somebody else has the case now, the server refuses and says who has it. This also stops a lead's old tab from ending another person's takeover.
- **The person who loses a case is told**, and still sees their unsent reply to copy or discard.
- **A half-written reply is kept** through a refresh or an ended session, in the same browser tab. Signing in again opens the same case. It is removed on sign-out, when somebody else signs in, or when the customer opts out.
- **Consequences are written next to the controls:** the assistant stops, and a change the customer has not agreed to is dropped.
- A refused reply no longer says "Retry with Send". A takeover that worked but lost its answer no longer shows an error.

Unchanged: the states, roles, STOP, and the record of each takeover. A client that does not send the name works as before.

Limits: people who share one desk token cannot be told apart, so they can see each other's draft in the same tab. A draft does not move to another tab or computer. After an ended session, the draft stays in that tab until it is closed or somebody signs in.

Tested in `test_takeover.py` and in the `takeover between operators` journey, on this Mac only.

## Contact and silence, done

A reviewer saw "Greeting reached: 3" beside "No reply: 1,997". Nobody can ignore a greeting they never got. The reminder timer also ran for customers who had never opened it, and all of them were counted as silent.

| Now shown as | Means |
| --- | --- |
| Not contacted yet | The customer has not opened the greeting and has not written |
| No reply | The customer opened it, then answered neither the greeting nor the reminder |
| Needs help | A customer is waiting for a person. Silent customers no longer carry this badge |

- **One rule for every screen.** The figures, the badges, the status filter and the Queue page ask the same question in `services/desk.py`, so they cannot disagree.
- **Queue shows the work.** It lists the same cases as "Needs attention" in the inbox, with their waiting time. Below them are the two groups in which nobody is waiting, each with a button to see its cases.
- **What these numbers mean** opens over the inbox and no longer changes the page. On a phone, the Metrics page explains them.

"Not contacted yet" is large on the sandbox because the inbox is simulated: a greeting counts only when somebody opens the link. No greeting was made up to improve the number. Customers who sent STOP, or whose case the desk took, are not in this group.

Tested in `test_metrics.py`, `test_desk.py` and the `contact and silence agree` journey, on this Mac only.

## Metrics, done

A new **Metrics** page explains every figure. The strip above the inbox uses the same numbers, so the two cannot disagree.

| Figure | Counts | Out of |
| --- | --- | --- |
| Greeting reached | The greeting opened in the simulated inbox, or the customer wrote | All shipments |
| Not contacted yet | Neither of these has happened | All shipments |
| Accepted by the TMS | A new slot, address, prepaid or return the customer agreed to and the TMS accepted | All shipments |
| Re-attempt scheduled | New slots the TMS accepted. Never called a delivery | All shipments |
| Rescued | The TMS shows `DELIVERED` | New slots booked at least 7 days ago |
| Time to accept | Median from the failed delivery to the TMS accepting a change | Shipments with both times |
| Needed a person | Sent to the desk, or taken over by it, at least once | All shipments |
| No reply | Reached, but no answer to the greeting or the reminder, and nobody has taken the case | Shipments reached |
| Model cost | Usage the provider reports | – |

- **Period and brand.** Today, 7 days, 28 days or chosen dates, by the day the shipment first arrived. Days start at midnight in India. The choice is in the address.
- **One parcel counts once**, even when its delivery fails twice.
- **Silence is no longer a handoff.** On the live sandbox desk, "Handoffs" showed 1,997 and the Queue view said that they were waiting for the desk. All of them were customers who never replied.
- **Time to accept used to start when we imported the shipment**, which looked much faster. It now starts at the failed delivery, as in the [pilot measures](pilot-measures.md).
- **No evidence means "Not yet known"**, never zero.

Limits: replies sent through the evaluation hooks are not in "Replied". A model call that reports no usage counts as zero cost. A shipment stays in the period it first arrived in, so an old period can still change. The inbox detail at the bottom covers all time and all brands.

Tested in `test_metrics.py` and the `honest metrics` journey, on this Mac only.

## Demo entry, done

The home page offered only a private link or a desk token, so a visitor could not get in. **Start a demo chat** now makes a parcel and opens its chat, with no link or token.

- **Kept apart.** Every chat gets its own disposable sandbox company. It never appears on the desk, and STOP in one does not end another.
- **Limited.** 10 a minute and 120 an hour, for all visitors together. The page explains a refusal and a sandbox failure.
- **The address question** no longer asks for a landmark as if it were required, in all four languages.

Tested in `test_demo.py`, the `demo chat from the first page` journey, and on the live site after the release of 25 December 2026: the button, all four address questions, an address without a landmark, a booking, and STOP in one chat while another stayed open.

## Phones, accessibility and languages, done

Checked in Chrome at 1360×884, 390×844 and 320×640, plus 844×390 (a phone on its side) and 320×256 (a laptop at 400% zoom). The axe scans were already clean. These problems were found by measuring.

| Found | Now |
| --- | --- |
| Focus went back to the top of the page after *New delivery time*, *Change day or time*, STOP, *Clear filters* and other buttons that go away or turn off | It moves to the nearest control still there. Paging, sign-in and queue buttons stay in reach while they work |
| At 400% zoom the messages had 8 px, the reply box was partly off screen, and the opt-out and "nothing changes" lines were hidden | The page scrolls, and nothing is hidden |
| On a phone on its side, a line of the desk covered the top bar | Fixed |
| The edges of fields had a contrast of 1.0 to 1.4 | At least 3 to 1 |
| Fields below 16 px make Safari on iPhone zoom the page | 16 px on phones |
| Screen readers were told that English brand names were Tamil or Hindi, and that some Tamil and Hindi was English | Each line says its own language |
| The status line appeared together with its box, which some screen readers do not announce | The box is always there |
| High contrast mode did not show which view was chosen | It has a line |
| English and Hinglish customers read "TMS payment link" | "Payment link", as in Hindi and Tamil |

Nothing on the pages moves, so there is no motion to reduce.

**Gaps that remain**

- The home page, the desk, the simulated inbox, and the pages for a wrong link or a chat that does not load are in English only. The first screen of a chat is too, because the language is not known yet.
- An error while changing the language uses the general "connection lost" line.
- Text sizes are fixed. Browser zoom works. A larger default text size in the browser settings has no effect.
- A customer who mixes English into a Hindi or Tamil chat is read in an English voice, even if they wrote Hindi in Latin letters.

Tested in `test_words.py` and the journeys `focus is never lost`, `zoom, landscape and spacing` and `voices, fields and high contrast`, on this Mac only.

## Not checked

Real phones, Safari, Firefox, a real screen reader, real users, and the live site's desk. Native speakers have not reviewed the Hindi, Hinglish or Tamil text.
