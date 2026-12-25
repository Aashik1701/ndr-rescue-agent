# Release review

25 December 2026, IST. Made by the same AI that wrote the code, so treat it as a careful self-check, not an independent review.

**Verdict: ready to release to the sandbox site, not ready for real customers.** Local checks pass on the new code. The live site still runs `497d433`, one release behind.

## On this Mac, new code

The TMS was a local double, except in the sandbox rows. Every sandbox run used new disposable tenants.
The sandbox runs came just before the two small screen fixes listed under *Found and fixed*. The other checks were repeated after them.

| Check | Result |
| --- | --- |
| Unit tests | 494 passed |
| Database tests | 222 passed |
| Style, types and web build | Clean |
| Browser journeys, Chrome, three screen sizes | 44 of 44, with 57 clean axe scans |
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

## On the live site, `497d433`

| Check | Result |
| --- | --- |
| [Public checks](deployment.md#public-checks) on disposable tenants | 28 of 28. Viewer and agent sign-in skipped, because the tokens are private |
| Demo button, address without a landmark, booking, STOP in one chat only | Passed |
| HTTPS redirect, security headers, desk and webhook without a token, hidden pages | As expected |
| GitHub tests for this commit | Passed |

**Not tested on the live site:** anything behind the desk sign-in, a late reply from a customer who had been silent, and everything in the new code.

## Found and fixed in this review

- After a refresh on the desk, the newest message could be hidden below the edge.
- After a failed send, the customer saw "Press Send to try again" beside a button that only refreshed.
- The README described the old metrics and said that drafts are lost on a refresh.

## Still open

| Issue | Effect | Who |
| --- | --- | --- |
| The live desk was never opened by a tester | A judge could be the first | You |
| No real phone, Safari, Firefox or screen reader | Layout or speech problems could be missed | You |
| Native speakers have not read the Hindi, Hinglish and Tamil | Wording may sound wrong | You |
| Backups exist only on the server | Losing the server loses everything | You |
| STOP covers a phone number, and sandbox shipments made in one company share one | On the desk, try STOP last | By design |
| Anyone can use up the demo's 120 chats an hour | The page asks others to wait | Accepted for judging |
| No delivery, real message or TMS webhook has been seen | Rescue rate and cost stay unknown | Dellivery |
| One server, no failover, and no way to change `OUTBOX_KEY` | An outage stops everything | Before a pilot |

The [evidence matrix](audit-m10.md) has the longer list. The [feature plan](feature-plan.md) has the accessibility gaps.

## Checklist to try by hand

After the release, on <https://16-4-47-126.sslip.io>. Everything is sandbox data.

**On a phone, without signing in**

- [ ] The home page opens, and **Start a demo chat** opens a chat.
- [ ] Choose a day and a time. Nothing is booked until you send **Yes**.
- [ ] In a new demo chat with *Wrong address*, send a house number, street and pincode without a landmark.
- [ ] Refresh before you confirm. The question is still there.
- [ ] Turn on flight mode, send a message, turn it off, and send again. It appears once.
- [ ] Turn the phone on its side. The reply box stays in view.
- [ ] Repeat one chat in Hindi, Hinglish or Tamil with somebody who speaks it.
- [ ] Send **STOP**. The box to write in goes away, and another demo chat still works.

**On a computer, with the judge token**

- [ ] **Operations** opens the desk. A wrong token is refused.
- [ ] Open a case marked *No reply*, then **Pilot inbox** and **Open customer chat**. Write "tomorrow evening". The assistant asks you to confirm.
- [ ] Write "I want to talk to a person". The case appears under **Needs attention**.
- [ ] **Take over**, reply, and see it in the chat. Refresh. The case is still yours. **Hand back**.
- [ ] **Queue** shows no request that failed or is uncertain.
- [ ] **Metrics** shows silent customers under *No reply*, not *Needed a person*. *Rescued* says *Not yet known*.
- [ ] Use only the Tab and Enter keys to open a case and reply.
- [ ] Sign out. The Back button does not show the desk again.
- [ ] Last of all, send **STOP** in one desk chat.
