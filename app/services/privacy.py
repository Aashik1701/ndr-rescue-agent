"""Hide personal details on the desk. Only a lead can show them, and that is recorded.

Masking happens on the server, so nothing hidden is ever sent to the browser. A message
that may hold an address is hidden whole: free text has no reliable edges, and hiding
too much is safer than leaving half a street visible."""

import re
from datetime import date

from app.agent.templates import say
from app.nlu.rules import address_parts, confirms, mentions_address, schedule

HIDDEN = "[Address hidden]"
_NUMBER = re.compile(r"(?<!\d)\+?\d(?:[ ()-]{0,2}\d){5,14}(?!\d)")
_DATE = re.compile(r"\d{4}-\d\d-\d\d")
_EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\w")
# The question we ask before changing an address, in each language.
_CARD = re.compile(
    "((?:"
    + "|".join(
        re.escape(say(lang, "change")) for lang in ("en", "hi", "hinglish", "ta")
    )
    + r") · ).+\?",
    re.DOTALL,
)
_AREA = re.compile(
    r"नगर|रोड|सड़क|सड़क|मार्ग|गली|मोहल्ला|कॉलोनी|सेक्टर|चौक(?!ी)|विहार|अपार्टमेंट|सोसायटी|सोसाइटी|मंजिल"
    r"|நகர்|தெரு|சாலை|அபார்ட்மெண்ட்|குடியிருப்பு"
    r"|nagar\b|\b(?:road|rd|street|marg|gali|colony|sector|chowk|vihar|layout|avenue"
    r"|apartments?|apts?|society|towers?|residency|enclave)\b"
)
_UNIT = re.compile(
    r"(?:\b(?:house|flat|plot|door|shop|unit|block|floor|wing|maka+n|ghar|h)|फ्लैट|प्लॉट|मकान"
    r"|दुकान|हाउस|घर|ब्लॉक|வீட்டு|வீடு|பிளாட்|கதவு|பிளாக்)"
    r"\s*(?:number|no|नंबर|नम्बर|नं|न|எண்)?[\s.:#-]*(?:[a-zअ-ह]\s*-?\s*)?\d"
)
_LISTED = re.compile(r"\d[\w/-]*\s*,\s*[^\W\d]")
_COLLECTING = ("AWAITING_ADDRESS", "AWAITING_PINCODE")


def tail(value: str) -> int:
    """How many characters stay visible, so two parcels can still be told apart."""
    return min(4, len(value) // 3)


def reference(value: str) -> str:
    shown = tail(value)
    return "••••" + value[len(value) - shown :] if shown else "••••"


def _place(text: str) -> bool:
    """Whether this may hold an address. Unsure means yes."""
    low = _NUMBER.sub(
        lambda m: m[0] if len(re.sub(r"\D", "", m[0])) < 10 else " ", text.lower()
    )
    if _AREA.search(low) or _UNIT.search(low) or "landmark" in address_parts(low):
        return True
    if mentions_address(low, True) and re.search(r"\d|,", low):
        return True
    if not _LISTED.search(low):
        return False
    try:
        # "29 December, evening" is a time. "45/2, Lake View" is not.
        return not any(schedule(low, date.today()))
    except (ValueError, OverflowError):
        return False


def message(role: str, text: str, known: tuple[str, ...], asked: bool = False) -> str:
    """`known` holds this parcel's own references. `asked` means we wanted an address."""
    if role == "agent":
        text = _CARD.sub(r"\1" + HIDDEN + "?", text)
    elif role in ("customer", "desk", "review"):
        # "Yes, that is the right address" is the agreement itself, so keep it readable.
        agreed = confirms(text.lower().strip(), "address") and not re.search(
            r"\d", text
        )
        if not agreed and (asked or _place(text)):
            return HIDDEN
    elif role != "ndr":
        # Our own steps: states, result codes and message numbers.
        return text
    for value in sorted(filter(None, known), key=len, reverse=True):
        text = re.sub(
            rf"(?<![A-Za-z0-9]){re.escape(value)}(?![A-Za-z0-9])",
            lambda m: reference(m[0]),
            text,
            flags=re.IGNORECASE,
        )
    if role == "ndr":
        return text
    text = _EMAIL.sub("[Email hidden]", text)

    def hide(match: re.Match) -> str:
        if _DATE.fullmatch(match[0]):
            return match[0]
        digits = re.sub(r"\D", "", match[0])
        return "••••" + (digits[-2:] if len(digits) >= 10 else "")

    return _NUMBER.sub(hide, text)


def history(events: list[dict], known: tuple[str, ...], reason: str) -> list[dict]:
    """Mask one case. The step after a message says how it was understood."""
    waiting = reason == "ADDRESS_ISSUE"
    masked = []
    for event, step in zip(events, [*events[1:], None], strict=True):
        asked = False
        if event["role"] == "customer" and step and step["role"] == "parse":
            action, _, rest = step["text"].partition(" · ")
            state = rest.rpartition(" · ")[2]
            # Words we could not read, when we wanted an address, may be one.
            # A short yes or no gives nothing away and is worth reading.
            asked = len(event["text"].split()) > 2 and (
                (action == "address" and state != "EXECUTING")
                or (action == "No action" and (waiting or state in _COLLECTING))
            )
            waiting = state in _COLLECTING
        text = message(event["role"], event["text"], known, asked)
        masked.append({**event, "text": text})
    return masked
