"""Local multilingual extraction. Never infer consent from a substring."""

import re
from datetime import date, timedelta

OFF_TOPIC = re.compile(
    r"cricket|match|score|recommend|phone batao|मैच|स्कोर|मौसम|வானிலை|மழை|மேட்ச்|ஸ்கோர்"
)
YES = re.compile(
    r"(?:हाँ|हां|जी|सही है|ठीक है|पक्का|ஆம்|ஆமாம்|சரி|உறுதி|yes|yeah|yep|ok(?:ay)?|sure|correct|confirm(?:ed)?|please do|go ahead|haan?|han|ji|bilkul|theek hai|sahi hai)(?:[\s,!]+(?:सही है|ठीक है|जी|हाँ|हां|சரி|உறுதி|please|correct|do it|go ahead|confirm|that's right|ji|sahi hai|theek hai|kar do))*[.!। ]*"
)
NO = re.compile(
    r"(?:नहीं|गलत|இல்லை|தவறு|no|nope|wrong|incorrect|nahi|nahin|galat hai|not correct|no thanks)[.!। ]*"
)
STOP = re.compile(
    r"(?:मैसेज|संदेश) (?:मत भेज|बंद)|(?:செய்தி|குறுஞ்செய்தி)\S* (?:வேண்டாம்|அனுப்பாத|நிறுத்த)|^(?:please[ ,]+)?stop\b(?! wasting| my delivery)|\bunsubscribe\b|\b(?:stop|no more) (?:messaging|messages|sending|texting)|(?:do not|don't) (?:contact|message|text) me|(?:message|msg|bhejna) band (?:karo|kar do)|opt[ -]?out"
)
REFUSAL = re.compile(
    r"वापसी|रद्द|वापस भेज|वापस ले|नहीं चाहिए|ऑर्डर नहीं किया|ரத்து|திருப்பி அனுப்ப|வேண்டாம்|ஆர்டர் செய்யவில்லை|\b(?:cancel|refuse|return (?:it|this|the order|to sender)|never ordered|not ordered|did(?:n't| not) order|don'?t want|do not want|no longer want|nahi chahiye|nahin chahiye|wapas|vapas|order (?:hi )?nahi kiya)\b"
)
PAY = re.compile(
    r"ऑनलाइन|प्रीपेड|यूपीआई|भुगतान लिंक|ஆன்லை|முன்பணம்|கட்டண இணைப்பு|\b(?:prepaid|online|upi|payment link|pay now|pay digitally)\b"
)
FINANCE = re.compile(
    r"छूट|रिफंड|मुफ्त|पैसे वापस|தள்ளுபடி|இலவச|பணத்தைத்? திருப்பி|\b(?:refund|discount|free (?:shipping|delivery)|cashback|chhoot)\b"
)
ABUSE = re.compile(
    r"बेकार|पागल|बेवकूफ|பயனற்ற|முட்டாள்|தொல்லை|\b(?:idiots?|useless|hell|stupid|fuck\w*|bastard|bekaar|bekar|pagal|chutiya|bakwaas)\b"
)
SCHEDULE = re.compile(
    r"दोबारा|फिर से भेज|மீண்டும்|மறுபடியும்|\b(?:reschedule|redeliver|re-?attempt|try again|deliver again|dobara|phir se|bring it)\b"
)
ADDRESS = re.compile(
    r"पता|पिनकोड|के पास|मकान|முகவரி|பின்கோடு|அஞ்சல் குறியீடு|அருகில்|வீட்டு எண்|\b(?:address|pincode|pin code|landmark|flat|house|plot|near|pata|ke paas)\b|\b[0-9]{5,}\b"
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
    r"\b(day after(?: tomorrow)?(?! (?:lunch|dinner|breakfast|work))|parso[n]?|tomorrow|kal|today|aaj|tmrw|in \d+ days?|\d{4}-\d\d-\d\d|"
    + "|".join(WEEKDAYS)
    + r")\b"
)


def language(text: str, previous: str) -> str:
    if re.search(r"[\u0b80-\u0bff]", text):
        return "ta"
    if re.search(r"[\u0900-\u097f]", text):
        return "hi"
    if re.search(
        r"\b(pata|paas|galat|kal|aaj|parson?|subah|dopahar|shaam|tha|thi|hai|nahi|haan?|chahiye|karo|bhej|kya|lunga|ho|batao|kaun|pehle|mujhe|mera|sahi|bhaiya)\b",
        text,
    ):
        return "hinglish"
    if re.search(
        r"\b(i|my|the|tomorrow|today|yes|please|correct|you|give|send|is|morning|evening|afternoon|want|can|what)\b",
        text,
    ):
        return "en"
    return previous


# Translate only temporal tokens. Keep address and confirmation text intact.
_NATIVE_TIME = {
    "நாளை மறுநாள்": "day after",
    "நாளை மறுநாளில்": "day after",
    "மறுநாள்": "day after",
    "परसों": "day after",
    "परसो": "day after",
    "நாளை": "tomorrow",
    "कल": "tomorrow",
    "आज": "today",
    "இன்று": "today",
    "रविवार": "sunday",
    "ஞாயிறு": "sunday",
    "सुबह": "morning",
    "दोपहर": "afternoon",
    "शाम": "evening",
    "காலை": "morning",
    "மதியம்": "afternoon",
    "மாலை": "evening",
    "காலையில்": "morning",
    "மாலையில்": "evening",
}
_TIME_PATTERN = re.compile(
    r"(?<!\S)(?:" + "|".join(sorted(_NATIVE_TIME, key=len, reverse=True)) + r")(?!\S)"
)


def schedule(text: str, today: date) -> tuple[date | None, str | None]:
    text = _TIME_PATTERN.sub(
        lambda m: _NATIVE_TIME[m[0]], " ".join(text.replace("।", " ").split())
    )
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
    raw = raw.translate(str.maketrans("०१२३४५६७८९௦௧௨௩௪௫௬௭௮௯", "01234567890123456789"))
    parts = {}
    match = re.search(
        r"(?:\bpin(?:\s*code)?|पिन(?:कोड)?|பின்கோடு|அஞ்சல் குறியீடு)\s*[:\-]?\s*(\d+)\b|\b(\d{5,})\b",
        raw,
        re.IGNORECASE,
    )
    if match:
        parts["pincode"] = match[1] or match[2]
        raw = raw[: match.start()]
    line = re.sub(
        r"^.*(?:[.।]\s+|full address\s*:\s*|address is\s+)",
        "",
        raw,
        flags=re.IGNORECASE,
    )
    line = re.sub(
        r"^(?:pata\s*:|पता\s*:|முகவரி\s*:|it is|(?:my )?address\s*:|correct address is)\s*",
        "",
        line,
        flags=re.IGNORECASE,
    ).strip(" ,.")
    near = re.match(
        r"^(.*?)(?:\bnear\b|\blandmark\b|पास में|அடையாளம்)\s*[:\-]?\s*(.+)$",
        line,
        re.IGNORECASE,
    ) or re.match(r"^(.*),\s*([^,]+?)\s+(?:ke paas|के पास|அருகில்)$", line, re.IGNORECASE)
    if near:
        line = near[1].strip(" ,")
        parts["landmark"] = near[2].strip(" ,.")
    if (
        re.search(r"\d", line)
        and any(ch.isalpha() for ch in line)
        and not re.match(r"^pin\b", line, re.IGNORECASE)
    ):
        parts["line1"] = line
    return parts
