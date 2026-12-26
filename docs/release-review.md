# Release review

25 December 2026, IST. Made by the same AI that wrote the code, so treat it as a careful self-check, not an independent review.

**Verdict: released to the sandbox site, not ready for real customers.** The live site runs `c44902d`: the code reviewed here, `f418274`, the fixes a reviewer asked for afterwards, and the fixes of [26 December](#26-december).

## On this Mac, before the release

The TMS was a local double, except in the sandbox rows. Every sandbox run used new disposable tenants.
The sandbox runs came just before the two small screen fixes listed under *Found and fixed*. The other checks were repeated after them.

| Check | Result |
| --- | --- |
| Unit tests | 494 passed |
| Database tests | 222 passed, and 224 after the later fixes |
| Style, types and web build | Clean |
| Browser journeys, Chrome, three screen sizes | 44 of 44, with 57 clean axe scans. After the later fixes: 45 of 45, with 59 |
| Browser journeys on the hosted sandbox | 6 of 6: new slot, address, prepaid, return, a wrong slot, STOP |
| [Demo walkthrough](demo.md) on the hosted sandbox | 7 of 7 steps |
| Longer walk on the hosted sandbox | 12 of 12 steps, listed below |
| Supplied conversations | 300 of 300, no unwanted write |
| Developer-written paraphrases | 64 of 64 |
| Holdout | 32 of 32. The code was tuned on these, so this shows no regression, not new skill |
| Third unseen round, rerun after its fixes | 120 of 120 outcomes and safety, 119 of 120 language. C024 still fails |
| Backup, restore, restart, wrong key, second worker | 9 of 9 in a separate Docker project |
| Secrets in files or history | None found |

The longer walk, one customer and one operator:

1. A demo chat opens from the home page.
2. A refresh keeps an address that is not confirmed yet.
3. A "Yes" written without a connection is kept, sent once and accepted.
4. Asking for a person sends the case to the desk.
5. The operator's reply reaches the customer.
6. A refresh on the desk keeps the open case and its owner.
7. After the hand back, the assistant books once, and the TMS confirms it.
8. Metrics show one person needed, one booking and no claimed rescue.
9. STOP closes the chat, also after a refresh.
10. STOP covers every parcel on the same phone number.
11. Nothing is sent after STOP.
12. The pages report no errors.

## On the live site, `f418274`

| Check | Result |
| --- | --- |
| [Public checks](deployment.md#public-checks) on disposable tenants | 28 of 28. Viewer and agent sign-in skipped, because the tokens are private |
| Demo chat at phone size: address without a landmark, refresh, lost connection, sent once, STOP | Passed |
| A phone on its side, 360 pixels high | The page scrolls. Tapping the reply box brings it into view |
| HTTPS redirect, security headers, desk and webhook without a token, hidden pages | As expected, checked on the release before, `497d433` |

A reviewer then used the live desk with a token: sign-in, paging over 2,000 cases, search, all four filters, takeover, hand back and the phone layout worked.

**Not tested on the live site:** a late reply from a customer who had been silent.

## Found and fixed in this review

- After a refresh on the desk, the newest message could be hidden below the edge.
- After a failed send, the customer saw "Press Send to try again" beside a button that only refreshed.
- The README described the old metrics and said that drafts are lost on a refresh.

## Fixed later, live as `c49820e`

The reviewer found two contradictions on the desk. [How they were fixed](feature-plan.md#contact-and-silence-done)

- 1,997 customers were counted as *No reply*, although only 3 had ever been reached. The others are now *Not contacted yet*.
- Queue said that nothing needs attention, while the inbox was full of *Needs help* badges. Both now use one rule, and Queue lists the cases.

After this release, the public checks passed again, 28 of 28, and so did the demo chat at phone size. GitHub's tests passed. The owner signed in and confirmed that the numbers now agree.

## 26 December

A check of every requirement found three gaps. They are fixed, and live since `85c382b`.

- **Ordinary replies were misread.** [Scores before and after](evaluation-summary.md#everyday-wording-26-december-2026)
- **The discovery note printed on 3 pages.** It now fits the 2 that were asked for.
- **Cost per rescue had no figure at all.** There is now a labelled [estimate](pilot-measures.md#estimate-for-finance).

Checked on this Mac: 650 unit tests, 224 database tests, 45 of 45 browser journeys with 59 clean axe scans, and every evaluation with the same scores as before. Two journeys had failed because the day was a Saturday, and the assistant refuses a delivery "tomorrow" on a Sunday. The test now picks an open day.

Safari was tried for the first time, in the iPhone 18 Pro simulator with iOS 27.3. The live chat and the keyboard work. After turning the phone with the keyboard open, the keyboard hid the reply box until the next letter. Fixed for upright phones. Sideways, Safari's own bars fill nearly all the room above the keyboard.

After the release, 24 of 24 new chats in four languages ended in the right TMS state on the live site, each on a throwaway test company.

**Added after that release, and live since `c44902d`:**

- **Personal details are hidden on the desk.** Phone numbers, addresses, order numbers and the customer's chat link are masked on the server for every role. A lead can show one case, and the timeline records it. In 1,455 test messages, all 141 with a full PIN were hidden. Four harmless ones were hidden too.
- **The address card shows the city of the new PIN**, not the city on the order.
- **More ways to write an address are understood**, in Hindi first: the PIN at the start, "560 038", a house number in words, or a landmark without one. Of 20 new Hindi addresses, 19 were read on the first try. The last goes to a person, because its PIN is not in our city list. The same AI wrote the addresses and the rules.
- **A phone number is no longer taken for a PIN.** "Tomorrow evening please, call 98765 43210" used to get a question about the PIN. Now the day is kept. If the number is all we understand, a person takes over. The assistant does not pass the number to the driver.

569 recorded chats were replayed through the old and new rules. Ten differ, all only in the corrected city. On this Mac, 725 unit tests, 233 database tests and 46 of 46 browser journeys with 63 clean accessibility scans passed, and every evaluation scores as before. One journey had expected three days to choose from late on a Saturday, when only two are open. The test was corrected.

After that release, 24 of 24 new chats ended in the right TMS state on the live site, now with the right city. So did a phone number beside a day, inside an address and alone. The judge token got the lead role. The owner then signed in to the live desk with it: the order number was hidden, **Show details** brought up the links, and the timeline recorded it.

**Not live yet:**

- **Demo chats say that they are not on the desk.** So do the home page and an empty desk search. A visitor could start a demo, not find it on the desk, and think the desk was broken.
- **The site links to this repository** from the home page, the demo chats, the desk inbox and the *not found* page.
- **A city written before the landmark is no longer repeated** in the street line of the address card.

On this Mac, 728 unit tests, 233 database tests and 46 of 46 browser journeys with 65 clean accessibility scans passed, and every evaluation scores as before. The four journeys that cover these pages ran again after the last layout change.

## Still open

| Issue | Effect | Who |
| --- | --- | --- |
| No real phone, Firefox or screen reader. Safari only in a simulator | Layout or speech problems could be missed | You |
| Native speakers have not read the Hindi, Hinglish and Tamil | Wording may sound wrong | You |
| Backups exist only on the server | Losing the server loses everything | You |
| STOP covers a phone number, and sandbox shipments made in one company share one | On the desk, try STOP last | By design |
| Anyone can use up the demo's 120 chats an hour | The page asks others to wait | Accepted for judging |
| No delivery, real message or TMS webhook has been seen | Rescue rate and cost stay unknown | Dellivery |
| One server, no failover, and no way to change `OUTBOX_KEY` | An outage stops everything | Before a pilot |

The [evidence matrix](audit-m10.md) has the longer list. The [feature plan](feature-plan.md) has the accessibility gaps.

## Checklist to try by hand

On <https://16-4-47-126.sslip.io>. Everything is sandbox data.

**On a phone, without signing in**

- [ ] The home page opens, and **Start a demo chat** opens a chat.
- [ ] Choose a day and a time. Nothing is booked until you send **Yes**.
- [ ] In a new demo chat with *Wrong address*, send a house number, street and pincode without a landmark.
- [ ] Refresh before you confirm. The question is still there.
- [ ] Turn on flight mode, send a message, turn it off, and send again. It appears once.
- [ ] Turn the phone on its side. Tap the reply box, and it comes into view.
- [ ] Repeat one chat in Hindi, Hinglish or Tamil with somebody who speaks it.
- [ ] Send **STOP**. The box to write in goes away, and another demo chat still works.

**On a computer, with the judge token**

- [ ] **Operations** opens the desk. A wrong token is refused.
- [ ] Open a case marked *Not contacted yet*. Its details are hidden. Press **Show details** (lead only), check the timeline, then **Pilot inbox** and **Open customer chat**. Write "tomorrow evening". The assistant asks you to confirm.
- [ ] Write "I want to talk to a person". The case appears under **Needs attention** and in **Queue**.
- [ ] **Take over**, reply, and see it in the chat. Refresh. The case is still yours. **Hand back**.
- [ ] **Queue** and the inbox show the same number for *Needs attention*, and no request failed or is uncertain.
- [ ] *No reply* is never larger than *Greeting reached*. *Rescued* says *Not yet known*.
- [ ] Use only the Tab and Enter keys to open a case and reply.
- [ ] Sign out. The Back button does not show the desk again.
- [ ] Last of all, send **STOP** in one desk chat.
