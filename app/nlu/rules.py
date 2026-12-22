"""Local English and Roman Hindi extraction. Never infer consent from a substring."""

import re
from datetime import date, timedelta

YES = re.compile(
    r"(?:yes|yeah|yep|ok(?:ay)?|sure|correct|confirm(?:ed)?|please do|go ahead|haan?|han|ji|bilkul|theek hai|sahi hai)(?:[\s,!]+(?:please|correct|do it|go ahead|confirm|that's right|ji|sahi hai|theek hai|kar do))*[.! ]*"
)
NO = re.compile(
    r"(?:no|nope|wrong|incorrect|nahi|nahin|galat hai|not correct|no thanks)[.! ]*"
)
STOP = re.compile(
    r"^(?:please[ ,]+)?stop\b(?! wasting| my delivery)|\bunsubscribe\b|\b(?:stop|no more) (?:messaging|messages|sending|texting)|(?:do not|don't) (?:contact|message|text) me|(?:message|msg|bhejna) band (?:karo|kar do)|opt[ -]?out"
)
REFUSAL = re.compile(
    r"\b(?:cancel|refuse|return (?:it|this|the order|to sender)|never ordered|not ordered|did(?:n't| not) order|don'?t want|do not want|no longer want|nahi chahiye|nahin chahiye|wapas|vapas|order (?:hi )?nahi kiya)\b"
)
PAY = re.compile(r"\b(?:prepaid|online|upi|payment link|pay now|pay digitally)\b")
FINANCE = re.compile(
    r"\b(?:refund|discount|free (?:shipping|delivery)|cashback|chhoot)\b"
)
ABUSE = re.compile(
    r"\b(?:idiots?|useless|hell|stupid|fuck\w*|bastard|bekaar|bekar|pagal|chutiya|bakwaas)\b"
)
SCHEDULE = re.compile(
    r"\b(?:reschedule|redeliver|re-?attempt|try again|deliver again|dobara|phir se|bring it)\b"
)
ADDRESS = re.compile(
    r"\b(?:address|pincode|pin code|landmark|flat|house|plot|near|pata|ke paas)\b|\b[0-9]{5,}\b"
)
SLOTS = {
    "morning": "morning",
    "subah": "morning",
    "afternoon": "afternoon",
    "dopahar": "afternoon",
    "dopaher": "afternoon",
    "evening": "evening",
    "shaam": "evening",
    "sham": "evening",
}
WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
DAY = re.compile(
    r"\b(day after(?: tomorrow)?|parso[n]?|tomorrow|kal|today|aaj|tmrw|in \d+ days?|\d{4}-\d\d-\d\d|"
    + "|".join(WEEKDAYS)
    + r")\b"
)


def language(text: str, previous: str) -> str:
    if re.search(
        r"\b(kal|aaj|parson?|subah|dopahar|shaam|tha|thi|hai|nahi|haan?|chahiye|karo|bhej|kya|lunga|ho|batao|kaun|pehle|mujhe|mera|sahi|bhaiya)\b",
        text,
    ):
        return "hinglish"
    if re.search(
        r"\b(i|my|the|tomorrow|today|yes|please|correct|you|give|send|is|morning|evening|afternoon|want|can|what)\b",
        text,
    ):
        return "en"
    return previous


def schedule(text: str, today: date) -> tuple[date | None, str | None]:
    # Discard explicitly rejected alternatives before extracting a replacement.
    text = re.sub(
        r"\bnot\s+(?:" + DAY.pattern + r"|" + "|".join(SLOTS) + r")\b", " ", text
    )
    days = list(DAY.finditer(text))
    slots = {SLOTS[w] for w in text.split() if w in SLOTS}
    if len(days) > 1 or len(slots) > 1:
        raise ValueError("Ambiguous schedule")
    match = days[0] if days else None
    slot = next(iter(slots), None)
    if not match:
        return None, slot
    word = match[0]
    if word.startswith(("day after", "parso")):
        offset = 2
    elif word in WEEKDAYS:
        offset = (WEEKDAYS.index(word) - today.weekday()) % 7
    elif word.startswith("in "):
        offset = int(word.split()[1])
    elif word[0].isdigit():
        return date.fromisoformat(word), slot
    else:
        offset = 0 if word in ("today", "aaj") else 1
    return today + timedelta(days=offset), slot


def address_parts(raw: str) -> dict[str, str]:
    parts = {}
    match = re.search(
        r"\b(?:pin(?:\s*code)?\s*[:\-]?\s*(\d+)|(\d{5,}))\b", raw, re.IGNORECASE
    )
    if match:
        parts["pincode"] = match[1] or match[2]
        raw = raw[: match.start()]
    line = re.sub(
        r"^.*(?:[.]\s+|full address\s*:\s*|address is\s+)", "", raw, flags=re.IGNORECASE
    )
    line = re.sub(
        r"^(?:it is|(?:my )?address\s*:|correct address is)\s*",
        "",
        line,
        flags=re.IGNORECASE,
    ).strip(" ,.")
    near = re.match(
        r"^(.*?)(?:\bnear\b|\blandmark\b)\s*[:\-]?\s*(.+)$", line, re.IGNORECASE
    ) or re.match(r"^(.*),\s*([^,]+?)\s+ke paas$", line, re.IGNORECASE)
    if near:
        line = near[1].strip(" ,")
        parts["landmark"] = near[2].strip(" ,.")
    if (
        re.search(r"\d", line)
        and re.search(r"[a-z]", line, re.IGNORECASE)
        and not re.match(r"^pin\b", line, re.IGNORECASE)
    ):
        parts["line1"] = line
    return parts
