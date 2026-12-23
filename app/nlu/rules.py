"""Local multilingual extraction. Never infer consent from a substring."""

import re
from datetime import date, timedelta

OFF_TOPIC = re.compile(
    r"cricket|match|score|recommend|phone batao|मैच|स्कोर|मौसम|வானிலை|மழை|மேட்ச்|ஸ்கோர்"
)
YES = re.compile(
    r"(?:हाँ|हां|जी|सही है|ठीक है|पक्का|ஆம்|ஆமாம்|சரி|உறுதி|yes|yeah|yep|ok(?:ay)?|sure|correct|confirm(?:ed)?|please do|go ahead|haan?|han|ji|bilkul|theek hai|sahi hai)(?:[\s,!]+(?:सही है|ठीक है|जी|हाँ|हां|சரி|உறுதி|please|correct|do it|go ahead|confirm|that's right|ji|sahi hai|theek hai|kar do))*[.!। ]*"
)
# These responses confirm only an address already shown to the customer.
ADDRESS_YES = re.compile(
    r"(?:yes[, ]+(?:(?:that's|that is|this is) )?(?:the |my )?(?:correct|right) address"
    r"(?:[.,! ]+(?:please )?go ahead)?"
    r"|(?:जी )?(?:हाँ|हां)[, ]+(?:(?:यही|यह|ये) सही पता है"
    r"|इसी पते पर (?:भेजिए|भेज दीजिए|भेज दें))"
    r"|(?:haan|han)(?: ji)?(?: bilkul)?[, ]+(?:isi (?:address|pate) (?:pe|par) (?:bhejna|bhejo)"
    r"|sahi hai[.,! ]+save kar (?:lo|do))"
    r"|(?:ஆமாம்|ஆமா|ஆம்)[, ]+(?:இதுதான்|இது) சரியான முகவரி"
    r"(?:[.,! ]+இங்கேயே (?:அனுப்புங்க|அனுப்புங்கள்|அனுப்பவும்))?)[.!। ]*"
)
_ACTION_CONFIRMATIONS = {
    "address": ADDRESS_YES,
    # References to the existing slot only. Explicit dates and times must
    # pass the separate comparison against the stored proposal.
    "reattempt": re.compile(
        r"(?:yes[, ]+(?:please )?(?:book|confirm) (?:that|the same) slot(?: please)?"
        r"|(?:हाँ|हां)(?: जी)?[, ]+वही (?:समय|स्लॉट) पक्का कर (?:दीजिए|दो|दें))[.!। ]*"
    ),
    "payment-mode": re.compile(
        r"(?:yes[, ]+(?:(?:please )?(?:switch|change|convert)(?: it| my order)? to prepaid(?: please)?"
        r"|i confirm (?:the )?(?:switch|change|conversion) to prepaid)"
        r"|(?:जी )?(?:हाँ|हां)(?: जी)?[, ]+प्रीपेड (?:कर (?:दो|दीजिए|दें)|करने की पुष्टि (?:करता|करती) हूँ)"
        r"|(?:haan|han)(?: ji)?[, ]+prepaid kar (?:do|dijiye)(?:[, ]+confirm hai)?"
        r"|(?:ஆம்|ஆமாம்|ஆமாங்க)[, ]+ப்ரீபெய்டுக்கு (?:மாத்திடுங்க|மாற்றுங்கள்|மாற்றவும்|மாற்ற சம்மதிக்கிறேன்))[.!। ]*"
    ),
    "rto": re.compile(
        r"(?:yes[, ]+(?:(?:please )?(?:send (?:it|the order) back|return (?:it|the order))"
        r"(?: to (?:the )?(?:sender|seller))?(?: please)?|i confirm (?:the )?return)"
        r"|(?:जी )?(?:हाँ|हां)(?: जी)?[, ]+वापस (?:भेज (?:दीजिए|दो|दें)|भेजना (?:ही )?है)"
        r"|(?:haan|han)(?: ji)?[, ]+(?:(?:return kar|[wv]apas bhej) (?:do|dijiye)"
        r"|return confirm kar (?:raha|rahi) (?:hoon|hun))"
        r"|(?:ஆம்|ஆமாம்|ஆமாங்க)[, ]+திருப்பி (?:அனுப்பிடுங்க|அனுப்புங்கள்|அனுப்பவும்|அனுப்ப(?:ுறது|ுவது) உறுதி))[.!। ]*"
    ),
}


def confirms(text: str, action: str | None) -> bool:
    specific = _ACTION_CONFIRMATIONS.get(action) if action else None
    return bool(YES.fullmatch(text) or (specific and specific.fullmatch(text)))


NO = re.compile(
    r"(?:नहीं|गलत|இல்லை|தவறு|no|nope|wrong|incorrect|nahi|nahin|galat hai|not correct|no thanks)[.!। ]*"
)
# Match requests about communications. A shipment, address or payment can
# also be the object of "stop", "send" or "don't want".
_CHANNEL = r"(?:messages?|texts?|sms|notifications?|msgs?)"
_STOP_COMMAND = re.compile(
    r"(?:please[ ,]+)?(?:stop|unsubscribe|opt[ -]?out)"
    r"(?:[ ,]+(?:please|now|me|thanks|kar do|karo|बंद करो|வேண்டாம்|bhejna band karo))*[.!।, ]*"
)
_CONTACT_REQUEST = re.compile(
    # A request about calls alone may still allow chat. Require both channels
    # without an explicit third-party recipient for coordinated requests.
    r"\bstop (?:calling (?:or|and) (?:texting|messaging)|"
    r"(?:texting|messaging) (?:or|and) calling)(?: me\b|(?=$|[.! ,](?:please\b|$)))"
    rf"|\b(?:stop (?:messaging|texting|contacting)(?! (?:my|the|our|him|her|them|and|or)\b)(?: me)?|"
    rf"(?:stop (?:sending (?:me )?)?|(?:do not|don't|never) send (?:me )?)"
    rf"(?:all |these |your |any more )?{_CHANNEL}|"
    rf"no more {_CHANNEL}(?! (?:are|have|were|came)\b)|(?:do not|don't|never) (?:contact|message|text) me|"
    rf"(?:don't|do not|no longer) want (?:any |to receive )?(?:more )?{_CHANNEL}|"
    r"(?:take me off|remove me from) (?:your |the )?(?:contact|messaging|mailing|sms|text) list)\b"
    r"|^(?:(?:please|kindly|i want to|i would like to|i'd like to|can you) )?"
    r"(?:unsubscribe(?: me)?|opt[ -]?out)"
    rf"(?: (?:from|of) (?:these |all |your )?(?:{_CHANNEL}|mailing list)\b|[.! ]*$)"
    rf"|\b{_CHANNEL} (?:(?:aana|bhejna) )?band (?:karo|kar(?:wa)? do|kijiye)\b"
    rf"|\b{_CHANNEL} (?:mat (?:bhej(?:na|o)?|karo)|nahi[n]? chahiye)\b"
    r"|(?:^|\bmujhe |\bmere number (?:pe|par) )(?:koi )?(?:(?:call|phone) (?:ya|aur) )?"
    rf"{_CHANNEL} mat (?:karna|kijiye)\b"
    r"|मुझसे (?:अब )?(?:संपर्क|सम्पर्क) (?:मत (?:करना|करो|कीजिए)|न करें)"
    r"|(?:^|मुझे |मेरे नंबर पर )(?:(?:कॉल|फ़ोन|फोन) (?:या|और) )?"
    r"(?:मैसेज|संदेश|एसएमएस) मत (?:करना|करो|कीजिए)"
    r"|என்னை(?:த்)? தொடர்பு (?:கொள்ளாதீங்க|கொள்ளாதீர்கள்|கொள்ள வேண்டாம்)"
    r"|(?:मैसेज|संदेश|एसएमएस) (?:मत भेज|नहीं चाहिए|(?:भेजना )?बंद (?:कर|कीजिए))"
    r"|(?:குறுஞ்செய்தி|செய்தி|மெசேஜ்|மெசேஜ)(?:கள்|களை|களும்|ும்|யும்)? "
    r"(?:வேண்டாம்|வரக்கூடாது|அனுப்பாத|(?:அனுப்புவதை |அனுப்புறதை )?நிறுத்த(?! வேண்டாம்|ாத))"
)
_NEGATED_STOP = re.compile(
    r"\b(?:don't|do not|never|not|can't|cannot)(?: want to)? (?:please )?$"
)


# Only an adjacent time qualifier limits the request. A delivery date
# elsewhere in the message must not cancel an opt-out.
_PAUSE = r"(?:today|tomorrow|tonight|for now|abhi|aaj|kal|filhaal|अभी|आज|कल|फिलहाल|இப்போது|இன்று|நாளை)"
_PAUSE_BEFORE = re.compile(rf"(?:^| ){_PAUSE} $")
_PAUSE_AFTER = re.compile(rf"^ {_PAUSE}(?=$|[ ,.!?।])")


_OTHER_RECIPIENT = re.compile(
    r"(?:^| )(?:driver|rider|courier|seller|ड्राइवर|राइडर|विक्रेता) (?:ko|को) $"
)


def requests_opt_out(text: str) -> bool:
    text = " ".join(text.split())
    if _STOP_COMMAND.fullmatch(text) or re.match(
        r"^(?:please )?stop(?:[!.]+ | and (?:return|cancel)\b)", text
    ):
        return True
    for match in _CONTACT_REQUEST.finditer(text):
        before = text[: match.start()]
        after = text[match.end() :]
        if _NEGATED_STOP.search(before) or _OTHER_RECIPIENT.search(before):
            continue
        if match[0].endswith(" list"):
            return True
        if _PAUSE_BEFORE.search(before) or _PAUSE_AFTER.search(after):
            continue
        if re.match(r"\S* (?:என்று|ன்னு) (?:நான் )?(?:சொல்லவில்லை|சொல்லல)", after):
            continue
        return True
    return False


NEGATED_ACTION = re.compile(
    r"वापस (?:(?:भेज|भिजवा)(?:ना)? )?(?:मत|नहीं)|रद्द मत|रद्द नहीं|ऑनलाइन नहीं|रोकना मत|प्रीपेड (?:मत|नहीं)"
    r"|திருப்பி அனுப்பாத|ரத்து செய்யாத|ஆன்லைனில் வேண்டாம்|ப்ரீபெய்டுக்கு (?:மாத்த|மாற்ற) வேண்டாம்"
    r"|\b(?:don't|do not|cannot|can't|never) (?:want to )?"
    r"(?:cancel|return|send (?:it|the order|the parcel) back|pay online|switch (?:it )?to prepaid|stop)\b"
    r"|\b(?:cancel|return|prepaid) mat\b|\bnot prepaid\b"
)
REFUSAL = re.compile(
    r"\b(?:send (?:it|the order|the parcel) back|return kar do|"
    r"(?:won't|will not) (?:accept|be accepting) (?:this |the |my )?(?:order|parcel|delivery))\b|"
    r"वापसी|रद्द|वापस (?:भी )?(?:भेज|भिजवा)|वापस ले|नहीं चाहिए|ऑर्डर नहीं किया|ரத்து|திருப்பி அனுப்ப|வேண்டாம்|ஆர்டர் செய்யவில்லை|\b(?:cancel|refuse|return (?:it|this|the order|the parcel|to sender)|never ordered|not ordered|did(?:n't| not) order|don'?t want|do not want|no longer want|nahi chahiye|nahin chahiye|wapas|vapas|order (?:hi )?nahi kiya)\b"
)
PAY = re.compile(
    r"ऑनलाइन|प्रीपेड|यूपीआई|भुगतान लिंक|ஆன்லை|ப்ரீபெய்டு|முன்பணம்|கட்டண இணைப்பு|\b(?:prepaid|online|upi|payment link|pay now|pay digitally)\b"
)
FINANCE = re.compile(
    r"छूट|रिफंड|मुफ्त|पैसे वापस|தள்ளுபடி|இலவச"
    r"|பணத்தை(?:த்)? (?:(?:முழுசா|முழுவதும்|முழுமையாக|முழுதாக) )?திருப்பி"
    r"|\b(?:knock|take) (?:a little|some(?:thing)?|(?:[a-z]+ ){1,3}(?:rupees?|percent)"
    r"|₹?\d+(?:\.\d+)?(?:%| rupees?| percent)?) off (?:the |my |this )?(?:bill|price|cost|total|amount)\b"
    r"|\b(?:refund|discount|free (?:shipping|delivery)|cashback|chhoot)\b"
)
# Words with innocent uses (a clown costume, a donkey toy) count only when aimed
# at the reader. Roman "bewakoof" is a pilot brand, so it is never abuse by itself.
ABUSE = re.compile(
    r"\b(?:brainless|morons?|imbeciles?|nikamm[aeio]n?|nalayak|kaamchor)\b|निकम्म|नालायक"
    r"|\byou (?:are|guys are|people are|all are|lot are) (?:(?:all|just|such|really|a|bunch|pack|of|total|complete) )*(?:clowns?|donkeys?)\b"
    r"|\b(?:clowns|donkeys) you (?:all )?are\b"
    r"|गध(?:ा|े|ी) (?:हो|हैं आप)|(?:तुम|आप) (?:(?:सब|लोग|सारे|एकदम|बिल्कुल) )*गध(?:ा|े|ी)(?!\S)"
    r"|"
    r"बेकार|पागल|बेवकूफ|பயனற்ற|முட்டாள(?:்|ுங்க|்கள்)|தொல்லை|\b(?:idiots?|useless|hell|stupid|fuck\w*|bastard|bekaar|bekar|pagal|chutiya|bakwaas)\b"
)
SCHEDULE = re.compile(
    r"दोबारा|फिर से भेज|மீண்டும்|மறுபடியும்|\b(?:reschedule|schedule (?:another|a new) delivery|redeliver|re-?attempt|try again|deliver again|dobara|phir se|bring it)\b"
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


_ROMAN_WEEKDAYS = {
    "somwar": "monday",
    "mangalwar": "tuesday",
    "budhwar": "wednesday",
    "guruwar": "thursday",
    "shukrawar": "friday",
    "shaniwar": "saturday",
    "ravivar": "sunday",
    "itvaar": "sunday",
}
_ROMAN_DAY = re.compile(r"\b(?:" + "|".join(_ROMAN_WEEKDAYS) + r")\b")


def language(text: str, previous: str) -> str:
    if re.search(r"[\u0b80-\u0bff]", text):
        return "ta"
    if re.search(r"[\u0900-\u097f]", text):
        return "hi"
    if _ROMAN_DAY.search(text) or re.search(
        r"\b(sirf|ghar pe|ko hi|karna|naya address|ke bagal mein|ke saamne|pata|paas|galat|kal|aaj|parson?|subah|dopahar|shaam|tha|thi|hai|nahi|haan?|chahiye|karo|bhej|kya|lunga|ho|batao|kaun|pehle|mujhe|mera|sahi|bhaiya)\b",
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
    "நாளைக்கு": "tomorrow",
    "நாளைக்கும்": "tomorrow",
    "இன்னிக்கு": "today",
    "திங்கட்கிழமை": "monday",
    "செவ்வாய்க்கிழமை": "tuesday",
    "புதன்கிழமை": "wednesday",
    "வியாழக்கிழமை": "thursday",
    "வெள்ளிக்கிழமை": "friday",
    "சனிக்கிழமை": "saturday",
    "ஞாயிற்றுக்கிழமை": "sunday",
    "ஞாயிற்றுக்கிழமைதான்": "sunday",
    "ஞாயிற்றுக்கிழமைக்கு": "sunday",
    **_ROMAN_WEEKDAYS,
    "कल": "tomorrow",
    "आज": "today",
    "இன்று": "today",
    "सोमवार": "monday",
    "मंगलवार": "tuesday",
    "बुधवार": "wednesday",
    "गुरुवार": "thursday",
    "शुक्रवार": "friday",
    "शनिवार": "saturday",
    "रविवार": "sunday",
    "ஞாயிறு": "sunday",
    "सुबह": "morning",
    "दोपहर": "afternoon",
    "शाम": "evening",
    "காலை": "morning",
    "காலையே": "morning",
    "மதியமே": "afternoon",
    "மாலையே": "evening",
    "மதியம்": "afternoon",
    "மாலை": "evening",
    "காலையில்": "morning",
    "மாலையில்": "evening",
}
_TIME_PATTERN = re.compile(
    r"(?<!\S)(?:" + "|".join(sorted(_NATIVE_TIME, key=len, reverse=True)) + r")(?!\S)"
)


_MONTHS = {
    name: number
    for names in (
        "january february march april may june july august september october november december",
        "जनवरी फरवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर",
        "ஜனவரி பிப்ரவரி மார்ச் ஏப்ரல் மே ஜூன் ஜூலை ஆகஸ்ட் செப்டம்பர் அக்டோபர் நவம்பர் டிசம்பர்",
    )
    for number, name in enumerate(names.split(), 1)
}
_WRITTEN_DATE = re.compile(
    r"(?<!\S)(\d{1,2}) (" + "|".join(_MONTHS) + r")(?: (\d{4}))?(?!\S)"
)
# An explanation of absence can precede a new request. Keep alternatives such as
# "today or tomorrow" intact for the ambiguity check.
_ABSENCE_CONTEXT = re.compile(
    r"^(?:aaj |आज )[^,।.!?]* (?:था|थी|थे|tha|thi|the)"
    r"[,।.! ]+(?=कल |kal )"
    r"|^aaj (?:main )?office (?:mein|me) (?:hoon|hun)(?: yaar)?[,!.]+ +(?=kal )"
    r"|^i was (?:away|out|unavailable) today[,.! ]+(?=\w)"
    r"|^(?:இன்று|இன்னிக்கு) [^,.!?]* (?:இல்லை|இல்ல)[,.! ]+(?=நாளை)"
)
_RESTATED_SLOT = re.compile(
    r"(?:yes|हाँ|हां|haan(?: ji| pakka)?|ஆம்|ஆமாம்) "
    r"(?:" + DAY.pattern + r") (?:" + "|".join(SLOTS) + r")"
    r"(?: please| (?:ही )?ठीक है| confirm hai| ka slot book kar do"
    r"| கொண்டு வாங்க| பதிவு (?:பண்ணிடுங்க|செய்யுங்கள்)| சரி)?"
)


def _normalize_time(text: str) -> str:
    clean = " ".join(re.sub(r"[,!?.।]", " ", text).split())
    return _TIME_PATTERN.sub(lambda m: _NATIVE_TIME[m[0]], clean)


def restates_slot(text: str) -> bool:
    if "?" in text:
        return False
    return bool(_RESTATED_SLOT.fullmatch(_normalize_time(text)))


def schedule(text: str, today: date) -> tuple[date | None, str | None]:
    text = _normalize_time(_ABSENCE_CONTEXT.sub("", text))

    def written_date(match: re.Match[str]) -> str:
        month = _MONTHS[match[2]]
        year = int(match[3]) if match[3] else today.year
        return date(year, month, int(match[1])).isoformat()

    text = _WRITTEN_DATE.sub(written_date, text)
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
    # Drop conversational instructions only before an explicit numbered unit.
    unit = re.search(
        r"(?:^|[ ,])((?:house|flat|plot|unit|मकान|வீட்டு எண்|வீடு)"
        r"(?: (?:number|no\.?|नंबर))?\s*#?\s*\d)",
        line,
        re.IGNORECASE,
    )
    if unit and not re.search(r"\d", line[: unit.start()]):
        line = line[unit.start(1) :]

    # A separately supplied city after the landmark is not part of the
    # landmark. The serviceability result or shipment supplies the city.
    near = re.fullmatch(
        r"(.*?)(?:\bnear\b|\blandmark\b|\b(?:opposite|beside|next to)\b(?: the)?|पास में|அடையாளம்)"
        r"\s*[:\-]?\s*([^,]+)(?:,\s*[^,\d]+)?",
        line,
        re.IGNORECASE,
    ) or re.fullmatch(
        r"(.+),\s*([^,]+?)\s+(?:ke (?:paas|saamne|samne|bagal mein)|"
        r"के (?:पास|सामने|बगल में)|அருகில்|எதிரில்|பக்கத்தில்)(?:,\s*[^,\d]+)?",
        line,
        re.IGNORECASE,
    )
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
