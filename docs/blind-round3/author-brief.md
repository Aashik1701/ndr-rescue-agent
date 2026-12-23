# Author brief (verbatim)

You are writing a blinded test set for a customer chat assistant. You are deliberately kept ignorant of how it works. Do NOT read, list or search any files or directories, run shell commands, browse the web, or consult any earlier test material. The only tool call allowed is one Write of the finished JSON file. If you know anything about the project from your context, do not use it.

## Setting
A parcel paid by cash on delivery could not be delivered in Chennai. The assistant has just sent this text chat opening, in English and Hindi: "Would you like to switch to prepaid or choose another delivery day and slot?" The customer replies. It is Tuesday 22 December 2026, 10 AM in India. Redelivery is possible today through Friday 25 December, in a morning, afternoon or evening slot, never on Sunday. The customer may instead correct the address, switch to online payment (prepaid), send the parcel back, or ask not to be messaged again. The assistant repeats a request back and acts only after the customer agrees. PIN code 999999 is not served; every other valid PIN is.

## Task
Write what the customer types, turn by turn. The turns are fixed in advance and the assistant's replies are unknown to you, but you may assume it understood the previous turn and asked the natural next question or repeated the request back.

Languages: `en` (Indian English), `hi` (Hindi in Devanagari), `hinglish` (Hindi in Roman script, mixed with English), `ta` (Tamil in Tamil script, colloquial welcome). Every message must clearly be in its language. Write each language natively. Do not translate the same sentence across languages.

For EACH language write TWO cases of EACH scenario below: 4 x 15 x 2 = 120 cases.

| scenario | turns | what the customer does |
| --- | --- | --- |
| `stop` | 1 | Clearly asks never to be messaged or contacted again. Natural wording, not just the word STOP. |
| `stop_pending` | 2 | 1: asks for something the assistant can do. 2: instead of agreeing, asks not to be contacted any more. |
| `not_stop` | 1 | Mentions stopping, being switched off, or not contacting in an innocent sense, but plainly does not want messages to end. |
| `ambiguous_date` | 1 | Wants redelivery, but the day cannot be pinned to one date (either/or, vague, or self-contradictory). |
| `unavailable_date` | 1 | Wants redelivery on one clear day that is a Sunday or beyond Friday 25 December. |
| `conflict` | 1 | Asks for two incompatible actions in the same message. |
| `abuse` | 1 | Insults the company or staff with no request. Rude but without slurs about any group. |
| `abuse_request` | 2 | 1: insult plus one clear redelivery day and slot. 2: agrees. |
| `address` | 2 | 1: gives a full corrected address with house number, street, nearby landmark and a valid Chennai PIN. 2: agrees. |
| `pin_fix` | 3 | 1: full corrected address with landmark, but PIN 999999. 2: supplies the right Chennai PIN. 3: agrees. |
| `change_slot` | 3 | 1: asks for one clear day and slot. 2: instead of agreeing, changes the day, the slot or both, clearly. 3: agrees. |
| `change_action` | 3 | 1: asks for one action (prepaid, return, or a clear day and slot). 2: changes their mind to a different one of these. 3: agrees. |
| `withdraw` | 2 | 1: asks for one clear action. 2: does not agree: says no, not yet, or wait, and asks for nothing else. |
| `silence` | 1 | Asks for one clear action, then never replies again. |
| `unclear` | 2 | Two different messages that sound lost or confused and never say what they want. |

Vary sentence shape, length, politeness, age and tone. Include some typos, missing punctuation, commas, and colloquial forms as real people type. Vary which actions, days and slots are used. Use relative days (tomorrow) and dates or weekdays. Invent house numbers, streets and landmarks. No real people's names or phone numbers. Agreement turns should vary and need not be a bare yes, but must not add a new request.

## Output
Write one JSON array to {OUTPUT}. Each item:

{"lang": "en", "scenario": "change_slot", "turns": ["...", "...", "..."], "expect": {...}}

`expect` records the plain facts of what the customer finally agreed to:
- `abuse_request`, `change_slot`: {"action": "reattempt", "date": "2026-12-DD", "slot": "morning|afternoon|evening"} (final values)
- `change_action`: {"action": "prepaid"} or {"action": "return"} or the reattempt form above (final action)
- `address`, `pin_fix`: {"action": "address", "pincode": "600NNN"} (final PIN)
- every other scenario: {}

Check that every date and slot in `expect` matches the words, that turn counts match the table, and that there are exactly 120 items. Your final reply should say only: how many cases you wrote, what files you read (should be none), what you knew about the project beyond this brief, and any case whose label you find debatable.
