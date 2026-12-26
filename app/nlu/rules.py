"""Local multilingual extraction. Never infer consent from a substring."""

import re
from datetime import date, timedelta

from app.nlu.consent import agrees, words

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
    return bool(
        YES.fullmatch(text)
        or (specific and specific.fullmatch(text))
        or agrees(text, action)
    )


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
# Same request with everyday wording: channel, optional fillers, then a refusal.
_HI_FILL = r"(?: (?:भेजना|करना|ही|भी|बिल्कुल|बिलकुल|अब|आगे से|कभी|मुझे|हमेशा के लिए)){0,4}"
_ROMAN_FILL = (
    r"(?: (?:bhejna|karna|hi|bhi|bilkul|ab|aage se|kabhi|mujhe|hamesha ke liye)){0,4}"
)
_TA_FILL = r"(?: (?:எதுவும்|எதுவுமே|எனக்கு|எனக்குத்|எனக்குப்|இனி|இனிமே|இனிமேல்|எப்பவும்|அனுப்புறதை|அனுப்புவதை))*"
_CONTACT_PLAIN = re.compile(
    r"\b(?:remove|delete|take) (?:me|my (?:phone |mobile )?number|this number) (?:off|from) "
    r"(?:your |the |this )?(?:\w+ )?(?:list|database|system|records)\b"
    rf"|\b(?:don't|do not|never|no longer) (?:ever )?(?:want|wish) to (?:receive|get|see) (?:any )?(?:more |further )?{_CHANNEL}"
    r"|\b(?:don't|do not|never) (?:ever |you dare )?(?:text|message|msg|contact|ping) me\b"
    rf"|\b(?:{_CHANNEL}|msg|contact){_ROMAN_FILL} (?:(?:mat|na|naa) (?:kar|bhej|kijiye)|nahi[n]? chahiye|band (?:kar|kijiye))"
    r"|\bnumber (?:\w+ ){0,3}(?:list|database) (?:se|me se|mein se) (?:hata|nikal|delete)"
    rf"|(?:मैसेज|मेसेज|संदेश|एसएमएस|संपर्क|सम्पर्क|कॉन्टैक्ट){_HI_FILL} (?:(?:मत|न|ना) (?:कर|भेज|कीजिए)|नहीं (?:चाहिए|भेजें|करें)|बंद (?:कर|कीजिए))"
    r"|(?:मेरा नंबर|मुझे) (?:\S+ ){0,3}(?:सूची|लिस्ट) (?:से|में से) (?:हटा|निकाल)"
    rf"|(?:மெசேஜ்|மெசேஜே|மெசேஜ|குறுஞ்செய்தி|செய்தி|தொடர்பு|காண்டாக்ட்)(?:கள்|களை|களும்|ும்|யும்|ு)?{_TA_FILL} "
    r"(?:(?:அனுப்ப|பண்ண|செய்ய|கொள்ள)(?:ாத|ாதீ| வேண்டாம்|க் ?கூடாது| கூடாது|வே ?கூடாது)|தேவையில்லை|தேவை இல்லை)"
    r"|(?:நம்பரை|எண்ணை) (?:\S+ ){0,2}(?:லிஸ்ட்|பட்டியல்)\S* (?:இருந்து )?(?:எடுத்|நீக்)"
)
# "Don't message my brother" and "if you don't contact me" are not opt-outs.
_NOT_ME = re.compile(
    r"(?:^| )(?:if|agar|अगर|jab|जब) "
    r"|(?:^| )(?!(?:number|नंबर|mujh|mujhi|मुझ|humko) )\S+ (?:ko|को) (?:\S+ ){0,2}$"
    r"|(?:^| )(?!எனக்கு|நம்பருக்கு|எண்ணுக்கு)\S+(?:ருக்கு|னுக்கு|ளுக்கு|வுக்கு|மாக்கு|பாக்கு) (?:\S+ )?$"
    r"|(?:^| )(?:அவரை|அவனை|அவளை|அவர்களை)(?:த்|க்)? $"
)
# "From today" and "never" are permanent. Any other time word limits the request.
_LIMITED = re.compile(
    r"(?:^| )(?:today|tomorrow|tonight|for now|abhi|aaj|kal|filhaal|अभी|आज|कल|फिलहाल|இப்போது|இன்று|நாளை)"
    r"(?! (?:se|से|முதல்|onwards)\b)(?=$|[ ,.!?।])"
)
_PERMANENT = re.compile(r"\bnever\b|\bever\b|kabhi|hamesha|कभी|हमेशा|எப்பவும்|எப்போதும்|இனி")
# "Why did you never message me" complains about silence. It does not ask for it.
_COMPLAINT = re.compile(
    r"(?<!told )(?<!tell )(?<!telling )(?<!asked )\b(?:you|they|he|she|it|who|nobody|driver|courier|guys?|boy|man|people|team|did|does|do|has|have|had|to) $"
)
_NEGATED_VERB = re.compile(
    r"(?:don't|do not|never) (?:ever )?(?:contact|message|msg|text|ping) me"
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
    text = " ".join(re.sub(r"\bdont\b", "don't", text).split())
    if _STOP_COMMAND.fullmatch(text) or re.match(
        r"^(?:please )?stop(?:[!.]+ | and (?:return|cancel)\b)", text
    ):
        return True
    plain = []
    for match in _CONTACT_PLAIN.finditer(text):
        lead = re.split(r"[.!?।,;]", text[: match.start()])[-1]
        clause = lead + re.split(r"[.!?।,;]", text[match.start() :])[0]
        limited = _LIMITED.search(clause) and not _PERMANENT.search(clause)
        if not limited and not _NOT_ME.search(lead):
            plain.append(match)
    for match in [*_CONTACT_REQUEST.finditer(text), *plain]:
        before = text[: match.start()]
        after = text[match.end() :]
        if (
            _NEGATED_VERB.match(match[0])
            and _COMPLAINT.search(before)
            and not re.match(r" (?:again|any ?more|ever)\b", after)
        ):
            continue
        # "Don't text me the OTP" limits what is sent.
        if _NEGATED_VERB.match(match[0]) and re.match(
            r" (?:the|my|an?|your|this)\b", after
        ):
            continue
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


# Asking for a person. A bare "agent" or "person" is not enough: a delivery person
# can be rude, late or asked to call first.
_STAFF = (
    r"(?:(?:real|live|actual|human|support|customer) )?(?:humans?|human being|person|people"
    r"|agent|operator|someone|somebody|representative|executive|manager|supervisor|staff"
    r"|support|customer (?:care|service|support)|(?:(?:delivery|support) )?(?:desk|team))"
)
_NOT_WANTED = r"(?:don'?t|do not|didn'?t|did not|no need to|never|not)"
_PERSON = (
    re.compile(
        rf"\b(?:talk|speak|chat|connect(?: me)?|transfer(?: me)?|put me through) (?:to|with) "
        rf"(?:an? |the |your |some )?{_STAFF}\b(?! (?:at home|at my|in my|from my|else)\b)"
    ),
    re.compile(
        r"\b(?:need|want|get me|give me) an? (?:(?:real|live|human) (?:person|human|agent)"
        r"|human|agent|operator|representative)\b(?! to (?:deliver|come|bring|pick|collect))"
    ),
    re.compile(
        r"\b(?:kisi|insaa?n|aadmi|human|person|agent|operator|customer care|support(?: team)?"
        r"|executive|manager|staff|desk)(?: ke saath| se)(?: hi)? baat "
        r"(?:karni|karna|kar sak|ho sak|kara(?:o|iye|wao)|karwa(?:o|iye)?|kara (?:do|dijiye))"
        r"(?!\w*(?: hai)? nahi)"
    ),
    re.compile(r"\b(?:insaa?n|agent|operator|human) chahiye\b"),
    re.compile(
        r"(?:किसी|इंसान|इन्सान|व्यक्ति|आदमी|एजेंट|ऑपरेटर|अधिकारी|मैनेजर|कस्टमर केयर|सपोर्ट|सपोर्ट टीम)"
        r" (?:से|के साथ)(?: ही)? बात (?:करनी|करना|कर सक|हो सक|करा|करवा)(?!\S* (?:है )?नहीं)"
    ),
    re.compile(
        r"(?:நபர|மனித|ஒருவர|யார|ஊழியர|அதிகாரி|குழு|ஏஜென்ட்|ஏஜெண்ட்|வாடிக்கையாளர் சேவை)\S*"
        r"(?: கிட்ட)? பேச(?:ணும்|னும்| வேண்டும்| முடியுமா| விரும்ப)"
    ),
)
_PERSON_ONLY = re.compile(
    r"(?:(?:human|agent|operator|customer (?:care|service|support))(?: please)?)[.! ]*"
)


def requests_person(text: str) -> bool:
    text = " ".join(text.split())
    if _PERSON_ONLY.fullmatch(text):
        return True
    for pattern in _PERSON:
        for match in pattern.finditer(text):
            clause = re.split(r"[.!?।,;]| but ", text[: match.start()])[-1]
            # "I don't want to talk to an agent", but "why can't I talk to one?"
            if not re.search(rf"\b{_NOT_WANTED}\b", clause):
                return True
    return False


NEGATED_ACTION = re.compile(
    r"वापस (?:(?:भेज|भिजवा)(?:ना)? )?(?:मत|नहीं)|रद्द मत|रद्द नहीं|ऑनलाइन नहीं|रोकना मत|प्रीपेड (?:मत|नहीं)"
    r"|திருப்பி அனுப்பாத|ரத்து செய்யாத|ஆன்லைனில் வேண்டாம்|ப்ரீபெய்டுக்கு (?:மாத்த|மாற்ற) வேண்டாம்"
    r"|\b(?:don't|do not|cannot|can't|never) (?:want to )?"
    r"(?:cancel|return|send (?:it|the order|the parcel) back|pay online|switch (?:it )?to prepaid|stop)\b"
    r"|\b(?:cancel|return|prepaid) mat\b|\bnot prepaid\b"
    r"|\b[wv]ap[ai]s (?:mat|nahi[n]?) (?:bhej|kar|le)\w*|\b[wv]ap[ai]s (?:bhejna|karna|lena) (?:mat|nahi[n]?)\b"
)
# "I never ordered this", "take it back" and "I don't need it".
_NOT = r"(?:nahi|nahin|nhi)"
_UNWANTED = (
    r"\b(?:nobody|no one|none of us)(?: \w+){0,4} (?:ordered|bought|purchased)\b"
    r"|\b(?:didn't|did not|haven't|have not|never) (?:order|buy|bought|purchase)d?\b"
    r"|\b(?:this|it|that|order|parcel|package) (?:isn't|is not|was not|wasn't|not) (?:mine|ours|my (?:order|parcel|package))\b"
    r"|\b(?:isn't|is not|not) my (?:order|parcel|package)\b"
    r"|\btake (?:it|this|the (?:order|parcel|package)) back\b"
    r"|\b(?:don't|do not|no longer) need (?:it|this|the (?:order|parcel|package|item))\b"
    r"|\b[wv]ap[ai]s\b"
    rf"|\bmang(?:wa|va|a)ya (?:hi )?{_NOT}\b|\b{_NOT} (?:mang(?:wa|va|a)ya|kharida|order kiya)\b"
    rf"|\border (?:hi )?{_NOT} (?:kiya|diya|kara)\b"
    rf"|\b(?:order|parcel|ye|yeh) (?:mera|hamara) {_NOT}\b|\b(?:mera|hamara) (?:order|parcel) {_NOT}\b"
    rf"|(?<!aaj )(?<!kal )(?<!abhi )(?<!cash )\b{_NOT} (?:lena|leni|lunga|lungi)\b"
    r"|(?:मंगवाया|मंगाया|मँगवाया|मँगाया|खरीदा|ख़रीदा) (?:ही |भी )?नहीं"
    r"|नहीं (?:मंगवाया|मंगाया|मँगवाया|मँगाया|खरीदा|ख़रीदा)"
    r"|(?:ऑर्डर|पार्सल) (?:मेरा|हमारा) नहीं|(?:मेरा|हमारा) (?:ऑर्डर|पार्सल) नहीं"
    r"|(?<!आज )(?<!कल )(?<!अभी )नहीं (?:लेना|लूँगा|लूंगा|लूँगी|लूंगी)"
    r"|ஆர்டர் (?:பண்ண|செய்ய|போட)(?:வே|வில்லை|ல|லை|லயே)(?=[ ,.!]|$)"
    r"|(?:வாங்கவே|வாங்கலை|வாங்கவில்லை)(?=[ ,.!]|$)"
    r"|(?:என்னுடைய|என்னோட|எங்க|எங்கள்) (?:ஆர்டர்|பார்சல்) (?:இல்ல|கிடையாது)"
    r"|திருப்பி எடு|திரும்ப எடு"
    # "No need to call" is not a refusal, so the parcel or "now" must be named.
    r"|\bbought (?:it|one|this) (?:elsewhere|somewhere else|from another)\b"
    r"|\b(?:ab|iski|parcel ki|order ki) (?:iski |koi )?(?:zaroorat|zarurat|jarurat|jaroorat) (?:nahi|nahin|nhi)\b"
    r"|(?:अब|इसकी|पार्सल की|ऑर्डर की) (?:इसकी |कोई )?(?:ज\u093c?|\u095b)रूरत नहीं"
    r"|(?:இனி|இனிமே|இனிமேல்|பார்சல்|ஆர்டர்) (?:தேவையில்ல|தேவை இல்ல)"
)
REFUSAL = re.compile(
    _UNWANTED + "|"
    r"लौटा|वापस (?:ही )?कर|ரிட்டர்ன|திருப்பியும் அனுப்ப|\breturn (?:(?:bhi|hi|to) )?kar|\bsend the item back\b|"
    r"\b(?:send (?:it|the order|the parcel) back|return kar do|"
    r"(?:won't|will not) (?:accept|be accepting) (?:this |the |my )?(?:order|parcel|delivery))\b|"
    r"वापसी|रद्द|वापस (?:भी )?(?:भेज|भिजवा)|वापस ले|नहीं चाहिए|ऑर्डर नहीं किया|ரத்து|திருப்பி அனுப்ப|வேண்டாம்|ஆர்டர் செய்யவில்லை|\b(?:cancel|refuse|return (?:it|this|the order|the parcel|to sender)|never ordered|not ordered|did(?:n't| not) order|don'?t want|do not want|no longer want|nahi chahiye|nahin chahiye|wapas|vapas|order (?:hi )?nahi kiya)\b"
)
# "phone pe" also means "on the phone", so the spaced form needs a payment word.
_PAY_APP = (
    r"(?:\b(?:g ?pay|google pay|phonepe|phone ?pe(?= (?:se|payment|upi)\b)|paytm|bhim|net ?banking"
    r"|(?:credit|debit) card|upi|qr)\b"
    r"|जी ?पे(?!\S)|गूगल पे(?!\S)|(?:\u092b\u093c?|\u095e)ोन(?:पे| पे(?= (?:से|पेमेंट)))|पेटीएम|पेटिएम|यूपीआई"
    r"|ஜி ?பே|ஜீபே|கூகுள் ?பே|[ஃ]?போன் ?பே|ஃபோன் ?பே|பேடிஎம்|பேடிஎம|யுபிஐ|யூபிஐ)"
)
PAY = re.compile(
    _PAY_APP
    + r"|\b(?:by|via|with|through) card\b|\bcard (?:se|payment)\b|कार्ड से|கார்டு?(?:ல| மூலம்)"
    r"|\bpayment link\b|"
    r"ऑनलाइन|प्रीपेड|यूपीआई|भुगतान लिंक|ஆன்லை|ப்ரீபெய்டு|முன்பணம்|கட்டண இணைப்பு|\b(?:prepaid|online|upi|payment link|pay now|pay digitally)\b"
)
# Verbs asking for the parcel. Used to notice a return plus a dated delivery.
DELIVER = re.compile(
    r"\b(?:deliver|bring|come|drop it|bhej (?:do|dijiye|dena)|le(?:ke)? aa(?:o|na|iye)|aa jao)\b"
    r"|डिलीवर(?!ी)|भेज (?:दो|दीजिए|दें|देना)|भिजवा|ले ?(?:कर )?आ|पहुँचा|கொண்டு வா|கொண்டு வந்|டெலிவரி (?:செய்|பண்)"
)
# The customer is not ready. This cancels a proposal and never starts a new one.
HOLD = re.compile(
    r"\b(?:wait|hold on|not yet|not now|let me (?:check|ask|think)|ruk(?:o|iye|na)|abhi (?:nahi|mat)|soch|rehne d[oi]|chhodo)\b"
    r"|रुक|अभी (?:नहीं|मत)|सोच|रहने द|பொறுங்|இரு(?:ங்க|ங்கள்)(?=[ ,.!]|$)|இப்போ(?:து|)? வேண்டாம்|இப்ப வேண்டாம்|யோசி|கேட்டுவிட்டு|கேட்டுட்டு"
)
# The parcel is marked cash on delivery, so only the desk can check this claim.
PAID = re.compile(
    r"\balready (?:paid|made (?:the |a )?payment|did (?:the )?payment)\b"
    r"|\b(?:i|we)(?:'ve| have)? (?:already )?paid\b|\bpaid (?:already|online|in advance)\b"
    r"|\b(?:payment|paise|paisa) (?:\w+ ){0,2}(?:kar (?:diya|di|chuk\w+)|ho (?:gaya|gayi|chuk\w+)|de (?:diya|diye|chuk\w+))\b"
    r"|(?:भुगतान|पेमेंट|पैसे) (?:\S+ ){0,2}(?:कर दिया|कर चुक|हो गया|हो चुक|दे दिए|दे दिये|दे चुक)"
    r"|(?:பணம்|பேமெண்ட்|பேமெண்ட) (?:\S+ ){0,2}(?:கட்டிட்ட|கட்டிவிட்ட|செலுத்திட்ட|செலுத்திவிட்ட|கொடுத்துட்ட|பண்ணிட்ட)"
)
FINANCE = re.compile(
    r"\d+ ?(?:%|percent|rs|rupees?) (?:off|kam|discount)\b|"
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
    r"|\byou (?:are|guys are|people are|all are|lot are) (?:(?:all|just|such|really|a|bunch|pack|of|total|complete) )*(?:clowns?|donkeys?)(?=\s*(?:[,.;!?]|$))"
    r"|\b(?:clowns|donkeys) you (?:all )?are(?=\s*(?:[,.;!?]|$))"
    r"|गध(?:ा|े|ी) (?:हो|हैं) (?:तुम|आप)"
    r"|(?:तुम|आप) (?:(?:सब|लोग|सारे|एकदम|बिल्कुल) )*गध(?:ा|े|ी)(?: (?:हो|हैं))?(?=\s*(?:[,.;!?।]|$))"
    r"|\b(?:service|company|staff|people|guys?|boys?|you|team|log)\b[^.!?]*\b(?:pathetic|rubbish(?! bin)|liars?|cheats?|crooks?|fraud|ghatiya|third class)\b"
    r"|\b(?:pathetic|rubbish|ghatiya|third class|worst) (?:service|company|staff|people)\b"
    r"|घटिया|बकवास|झूठ[ाे] (?:है|हैं|और|हो)|शर्म (?:आनी|करो|नहीं)|कामचोर"
    r"|பொய்யன|சோம்பேறி|கேவலமான|உருப்படாத|வெட்கமா|வேஸ்ட் கம்பெனி|அறிவே இல்ல"
    r"|"
    r"बेकार|पागल|बेवकूफ|பயனற்ற|முட்டாள(?:்|ுங்க|்கள்)|தொல்லை|\b(?:idiots?|useless|hell|stupid|fuck\w*|bastard|bekaar|bekar|pagal|chutiya|bakwaas)\b"
)
SCHEDULE = re.compile(
    r"दोबारा|फिर से भेज|மீண்டும்|மறுபடியும்|\b(?:reschedule|schedule (?:another|a new) delivery|redeliver|re-?attempt|try again|deliver again|dobara|phir se|bring it)\b"
)
ADDRESS = re.compile(
    r"पता|पिनकोड|के पास|मकान|முகவரி|பின்கோடு|அஞ்சல் குறியீடு|அருகில்|வீட்டு எண்|\b(?:address|pincode|pin code|landmark|flat|house|plot|near|pata|ke paas)\b|\b[0-9]{5,}\b"
)
# "पता नहीं" means "no idea" and "can't find a house" is a complaint.
_IDIOM = re.compile(
    r"पता (?:नहीं|नही|तक|चल|है क्या|करो|करके)|\bpata (?:nahi[n]?|nai|chal|tak|hai kya)\b"
)
_ADDRESS_WORD = re.compile(
    r"पता|पिन ?कोड|முகவரி|அட்ரஸ்|பின்கோடு|அஞ்சல் குறியீடு|\b(?:address|pin ?code|landmark|pata)\b|\b[0-9]{5,}\b"
)


def mentions_address(text: str, collecting: bool) -> bool:
    """Outside an address turn, 'house' or 'near' needs a number beside it."""
    text = _IDIOM.sub(" ", _tidy(text))
    return bool(
        _ADDRESS_WORD.search(text)
        or (ADDRESS.search(text) and (collecting or re.search(r"\d", text)))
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
    "itwar": "sunday",
    "itwaar": "sunday",
    "itvar": "sunday",
    "shanichar": "saturday",
    "veerwar": "thursday",
    "veervar": "thursday",
}
# One day has many Roman spellings: somwar, somvar, somwaar, somvaar.
for _stem, _meaning in {
    "som": "monday",
    "mangal": "tuesday",
    "budh": "wednesday",
    "guru": "thursday",
    "brihaspati": "thursday",
    "shukra": "friday",
    "shukr": "friday",
    "shani": "saturday",
    "ravi": "sunday",
}.items():
    for _ending in ("war", "var", "waar", "vaar"):
        _ROMAN_WEEKDAYS.setdefault(_stem + _ending, _meaning)
_ROMAN_DAY = re.compile(r"\b(?:" + "|".join(_ROMAN_WEEKDAYS) + r")\b")


def language(text: str, previous: str) -> str:
    if re.search(r"[\u0b80-\u0bff]", text):
        return "ta"
    if re.search(r"[\u0900-\u097f]", text):
        return "hi"
    if _ROMAN_DAY.search(text) or re.search(
        r"\b(sirf|ghar pe|ko hi|karna|naya address|ke bagal mein|ke saamne|pata|paas|galat|kal|aaj|parson?|subah|dopahar|shaam|tha|thi|hai|nahi|haan?|chahiye|karo|bhej|kya|lunga|ho|batao|kaun|pehle|mujhe|mera|sahi|bhaiya|"
        r"ko|kar|aur|isko|dijiye|kijiye|karwa|hoon|hun|bhi|yaar|bhai|abhi|raha|rahi|wapas|dunga|dungi)\b",
        text,
    ):
        return "hinglish"
    if re.search(
        r"\b(i|my|the|tomorrow|today|yes|please|correct|you|give|send|is|morning|evening|afternoon|want|can|what|"
        r"pls|don't|dont|be|this|that|it|and|either|whichever|for|on|not)\b",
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
# Tamil attaches case endings and has spoken forms for the same words.
for _stem, _meaning in {
    "காலை": "morning",
    "மாலை": "evening",
    "செவ்வாய்க்கிழமை": "tuesday",
    "திங்கட்கிழமை": "monday",
    "புதன்கிழமை": "wednesday",
    "வியாழக்கிழமை": "thursday",
    "வெள்ளிக்கிழமை": "friday",
    "சனிக்கிழமை": "saturday",
    "ஞாயிற்றுக்கிழமை": "sunday",
}.items():
    for _ending in ("", "ல", "யில", "யில்", "யிலே", "க்கு", "க்கே", "யே", "லயே", "தான்"):
        _NATIVE_TIME.setdefault(_stem + _ending, _meaning)
_NATIVE_TIME |= {
    "இன்னைக்கு": "today",
    "இன்னைக்கே": "today",
    "நாளைக்கே": "tomorrow",
    "நாளன்னைக்கு": "day after",
    "மத்தியானம்": "afternoon",
    "மதியத்துக்கு": "afternoon",
    "சாயங்காலம்": "evening",
    "சாயந்திரம்": "evening",
    "சாயந்தரம்": "evening",
    "செவ்வாய்": "tuesday",
    "புதன்": "wednesday",
    "வியாழன்": "thursday",
    "வெள்ளி": "friday",
    "சனி": "saturday",
    "बुध": "wednesday",
    "शुक्र": "friday",
    "शनि": "saturday",
    "बृहस्पतिवार": "thursday",
    "वीरवार": "thursday",
    "इतवार": "sunday",
    "सवेरे": "morning",
    "savere": "morning",
    "first half": "morning",
    "sawere": "morning",
    "mon": "monday",
    "tue": "tuesday",
    "tues": "tuesday",
    "wed": "wednesday",
    "thu": "thursday",
    "thur": "thursday",
    "thurs": "thursday",
    "fri": "friday",
    "tmr": "tomorrow",
    "tomorow": "tomorrow",
    "tommorow": "tomorrow",
    "tommorrow": "tomorrow",
}
for _stem, _meaning in {
    "திங்கள்": "monday",
    "செவ்வாய்": "tuesday",
    "புதன்": "wednesday",
    "வியாழன்": "thursday",
    "வெள்ளி": "friday",
    "சனி": "saturday",
    "ஞாயிறு": "sunday",
}.items():
    for _ending in ("", "கிழமை", "க்கிழமை"):
        _NATIVE_TIME.setdefault(_stem + _ending, _meaning)
# "Mangal" and "som" are also names, so the short form needs a time word after it.
_SHORT_DAYS = {
    "som": "monday",
    "mangal": "tuesday",
    "budh": "wednesday",
    "shukra": "friday",
    "shani": "saturday",
    "सोम": "monday",
    "मंगल": "tuesday",
}
_SHORT_DAY = re.compile(
    r"(?<!\S)(" + "|".join(_SHORT_DAYS) + r")"
    r"(?= (?:ko|ke din|को|के दिन|subah|dopahar|shaam|सुबह|दोपहर|शाम)(?!\S))"
)
_SPACED_DAY = re.compile(
    r"(திங்கள்|திங்கட்|செவ்வாய்க்?|புதன்|வியாழ(?:க்|ன்)|வெள்ளிக்?|சனிக்?|ஞாயிற்றுக்) (?=கிழமை)"
)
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


_TIME = r"(?:" + DAY.pattern + "|" + "|".join(SLOTS) + r")"
_TIMES = _TIME + r"(?: (?:ko|को|ka|का|ki|की|the|in|mein|में|" + _TIME + r"))*"
# "Not evening", "friday nahi", "मॉर्निंग की जगह": the customer rules this time out.
_REJECTED_TIME = re.compile(
    r"\b(?:not|instead of|rather than) (?:the |on |in )*(?:"
    + DAY.pattern
    + r"(?: (?:"
    + "|".join(SLOTS)
    + r")\b)?|(?:"
    + "|".join(SLOTS)
    + r")\b)"
    + r"|"
    + _TIMES
    + r" (?:nahi[n]?|नहीं|मत|mat|வேண்டாம்|முடியாது|இல்லை|இல்ல|ki jagah|ke bajay|की जगह|के बजाय)(?!\S)"
)
_TIME_IDIOM = re.compile(r"(?:आज|कल) तक|आजकल|आज कल|\baaj (?:tak|kal)\b|\buntil today\b")
_ORDINAL = re.compile(
    r"(?<!\S)(\d{1,2}) ?(?:st|nd|rd|th|तारीख|tarikh|tareekh|ஆம் தேதி|ம் தேதி|தேதி)(?!\S)"
    r"(?! (?:time|floor|cross|street|main|attempt|call|avenue|class))"
)


def _near_date(day: int, today: date) -> str:
    """Resolve a day of the month to its next occurrence."""
    month = today.replace(day=1)
    for _ in range(3):
        try:
            candidate = month.replace(day=day)
        except ValueError:
            candidate = None
        if candidate and candidate >= today:
            return candidate.isoformat()
        month = (month + timedelta(days=32)).replace(day=1)
    raise ValueError("Unknown date")


# An action the customer explicitly turns down, so any new request can still be read.
_REJECTED_ACTION = re.compile(
    NEGATED_ACTION.pattern
    + rf"|(?:{_PAY_APP}|\bonline)(?: (?:se|का|से))? (?:nahi[n]?|mat|नहीं|मत|இல்ல|வேண்டாம்|முடியாது)"
    + rf"|\b(?:don't|do not|no|not|without)(?: (?:have|use|want|on))?(?: an?| any)? {_PAY_APP}"
    + r"|\breturn nahi[n]?(?: karna| karo)?|\bprepaid (?:nahi[n]?|rehne d\w+)"
    r"|(?:प्रीपेड|ऑनलाइन|वापसी|रिटर्न) (?:रहने द\S+|नहीं(?: कर\S+)?)|(?:वापस|रिटर्न) (?:नहीं|मत) (?:कर|भेज)\S*"
    r"|(?:திருப்பி அனுப்ப|ரிட்டர்ன்|ப்ரீபெய்டு|ஆன்லைன்)(?: பண்ண)? வேண்டாம்"
)
_REJECTED_NATIVE_TIME = re.compile(
    r"(?<!\S)(?:(?:"
    + "|".join(sorted(map(re.escape, _NATIVE_TIME), key=len, reverse=True))
    + r"|இப்போது|இப்போ|இப்ப) )+வேண்டாம்"
)


def drop_rejected(text: str, *, confirming: bool = False) -> str:
    text = _REJECTED_NATIVE_TIME.sub(" ", _REJECTED_ACTION.sub(" ", text))
    if confirming:
        # Alone at the start, "வேண்டாம்" turns down the proposal, not the parcel.
        text = re.sub(r"^\s*(?:இல்லை?[, ]+)*வேண்டாம்(?:ங்க)?(?=[,.! ]|$)", " ", text)
    return text


def _normalize_time(text: str) -> str:
    clean = " ".join(re.sub(r"[,!?.।]", " ", text).split())
    clean = _SPACED_DAY.sub(r"\1", clean)
    clean = _SHORT_DAY.sub(lambda m: _SHORT_DAYS[m[0]], clean)
    return _TIME_PATTERN.sub(lambda m: _NATIVE_TIME[m[0]], clean)


def restates_slot(text: str) -> bool:
    if "?" in text:
        return False
    text = _normalize_time(text)
    if _RESTATED_SLOT.fullmatch(text):
        return True
    rest = " ".join(w for w in words(DAY.sub(" ", text)) if w not in SLOTS)
    return agrees(rest, "reattempt")


def schedule(text: str, today: date) -> tuple[date | None, str | None]:
    try:
        return _schedule(text, today)
    except ValueError:
        # "Morning is busy. Tomorrow afternoon please." The last sentence may
        # stand alone, unless it adds an alternative to the earlier one.
        parts = [p.strip() for p in re.split(r"[.!?।]+(?:\s|$)", text) if p.strip()]
        if len(parts) < 2 or re.match(
            r"(?:or|ya|या|और|and|aur|அல்லது|இல்லனா)\b", parts[-1]
        ):
            raise
        day, slot = _schedule(parts[-1], today)
        if not day or not slot:
            raise
        return day, slot


# "After 5pm", "5 baje ke baad" and "10 மணிக்கு" name a slot without its word.
_CLOCK = re.compile(
    r"(?P<lead>(?<!\S)(?:after|before|by|till|until|upto|within) )?"
    r"(?<![\d:.])(?P<hour>\d{1,2})(?:[:.][0-5]\d)? ?"
    r"(?:(?P<half>[ap])\.? ?m\b\.?|(?:o'?clock|baje|बजे|மணி(?:க்கு|க்குள்|க்கு மேல்|க்கு அப்புறம்)?)(?=$|[\s,.!?।]))"
    r"(?P<tail> (?:ke baad|के बाद|மேல்|மேலே|பிறகு|அப்புறம்|se pehle|से पहले|tak|तक|முன்))?"
)
_NOT_A_REQUEST = re.compile(
    r"\b(?:yesterday|waited|waiting|called|came|rang|was|were|had|didn't|did not|missed|not|can't|cannot"
    r"|busy|nahi|nahin|aaya|aaye|gaya|tha|thi)\b|नहीं|था(?!\S)|थी(?!\S)|थे(?!\S)|आया|गया"
    r"|நேற்று|வந்தா|இருந்த|முடியாது|இல்ல"
)


def _clock_slots(text: str) -> set[str]:
    """The slots named by clock times. Ends match the slot times in app.agent.slots."""
    text = text.translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    slots = set()
    for clause in re.split(r"[!?।,;]|\.(?:\s|$)| but ", text):
        if _NOT_A_REQUEST.search(clause) or OFF_TOPIC.search(clause):
            continue
        for match in _CLOCK.finditer(clause):
            hour = int(match["hour"])
            around = " ".join(filter(None, (match["lead"], match["tail"])))
            if re.search(
                r"before|by|till|until|upto|within|pehle|पहले|tak|तक|முன்", around
            ):
                continue
            if not 1 <= hour <= 12:
                continue
            if match["half"]:
                hour = hour % 12 + (12 if match["half"] == "p" else 0)
            elif hour == 7:
                continue  # Morning or evening. Ask.
            elif hour < 7:
                hour += 12
            hour += bool(around)
            if 6 <= hour < 21:
                slots.add(
                    "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
                )
    return slots


def _schedule(text: str, today: date) -> tuple[date | None, str | None]:
    raw = text
    text = _normalize_time(_ABSENCE_CONTEXT.sub("", _TIME_IDIOM.sub(" ", text)))

    def written_date(match: re.Match[str]) -> str:
        month = _MONTHS[match[2]]
        found = date(int(match[3]) if match[3] else today.year, month, int(match[1]))
        if not match[3] and (today - found).days > 180:
            found = found.replace(year=found.year + 1)
        return found.isoformat()

    # "2nd January" and "டிசம்பர் 29ஆம் தேதி" to "2 january" and "29 டிசம்பர்".
    text = re.sub(
        r"(?<!\S)("
        + "|".join(_MONTHS)
        + r") (\d{1,2})(?:st|nd|rd|th|ஆம்|ம்)?(?: தேதி)?(?!\S)",
        r"\2 \1",
        text,
    )
    text = re.sub(
        r"(?<!\S)(\d{1,2})(?:st|nd|rd|th) (?:of )?(?=" + "|".join(_MONTHS) + ")",
        r"\1 ",
        text,
    )
    text = _WRITTEN_DATE.sub(written_date, text)
    text = _ORDINAL.sub(lambda m: _near_date(int(m[1]), today), text)
    # Discard explicitly rejected alternatives before extracting a replacement.
    text = _REJECTED_TIME.sub(" ", text)
    days = {_resolve(match[0], today) for match in DAY.finditer(text)}
    slots = {SLOTS[w] for w in text.split() if w in SLOTS}
    if not slots and len(clock := _clock_slots(raw)) == 1:
        slots = clock
    if len(days) > 1 or len(slots) > 1:
        raise ValueError("Ambiguous schedule")
    return next(iter(days), None), next(iter(slots), None)


def _resolve(word: str, today: date) -> date:
    if word.startswith(("day after", "parso")):
        offset = 2
    elif word in WEEKDAYS:
        offset = (WEEKDAYS.index(word) - today.weekday()) % 7
    elif word.startswith("in "):
        offset = int(word.split()[1])
    elif word[0].isdigit():
        return date.fromisoformat(word)
    else:
        offset = 0 if word in ("today", "aaj") else 1
    return today + timedelta(days=offset)


_CITY_NAMES = {
    "मुंबई": "Mumbai",
    "पुणे": "Pune",
    "नई दिल्ली": "New Delhi",
    "दिल्ली": "Delhi",
    "बेंगलुरु": "Bengaluru",
    "चेन्नई": "Chennai",
    "हैदराबाद": "Hyderabad",
    "कोलकाता": "Kolkata",
    "जयपुर": "Jaipur",
    "लखनऊ": "Lucknow",
    "पटना": "Patna",
    "कोयंबटूर": "Coimbatore",
    "नोएडा": "Noida",
    "गुरुग्राम": "Gurugram",
    "ठाणे": "Thane",
    "சென்னை": "Chennai",
    "கோயம்புத்தூர்": "Coimbatore",
    "மதுரை": "Madurai",
    "பெங்களூரு": "Bengaluru",
    "மும்பை": "Mumbai",
}
# How PIN codes in each city begin. The PIN check returns no city, and the one on the
# order is wrong once a customer moves. Checked against India Post in December 2026.
# Outer areas are left out where the same first three digits serve another town.
_CITY_PINS = {
    "Mumbai": ("4000", "4001"),
    "Thane": ("4006",),
    "Navi Mumbai": ("4007",),
    "Pune": ("4110",),
    "Nagpur": ("4400",),
    "Nashik": ("4220",),
    "Delhi": ("1100",),
    "New Delhi": ("1100",),
    "Noida": ("2013",),
    "Greater Noida": ("2013",),
    "Ghaziabad": ("2010",),
    "Gurugram": ("1220",),
    "Gurgaon": ("1220",),
    "Faridabad": ("1210",),
    "Bengaluru": ("5600", "5601"),
    "Bangalore": ("5600", "5601"),
    "Mysuru": ("5700",),
    "Mysore": ("5700",),
    "Chennai": ("6000", "6001"),
    "Coimbatore": ("6410",),
    "Madurai": ("6250",),
    "Salem": ("6360",),
    "Tiruchirappalli": ("6200",),
    "Trichy": ("6200",),
    "Hyderabad": ("5000",),
    "Secunderabad": ("5000",),
    "Warangal": ("5060",),
    "Visakhapatnam": ("5300",),
    "Vijayawada": ("5200",),
    "Kolkata": ("7000", "7001"),
    "Howrah": ("7111",),
    "Ahmedabad": ("3800",),
    "Surat": ("3950",),
    "Vadodara": ("3900",),
    "Rajkot": ("3600",),
    "Jaipur": ("3020",),
    "Jodhpur": ("3420",),
    "Udaipur": ("3130",),
    "Lucknow": ("2260",),
    "Kanpur": ("2080",),
    "Agra": ("2820",),
    "Varanasi": ("2210",),
    "Prayagraj": ("2110",),
    "Meerut": ("2500",),
    "Indore": ("4520",),
    "Bhopal": ("4620",),
    "Patna": ("8000",),
    "Ranchi": ("8340",),
    "Bhubaneswar": ("7510",),
    "Guwahati": ("7810",),
    "Chandigarh": ("1600",),
    "Ludhiana": ("1410",),
    "Amritsar": ("1430",),
    "Dehradun": ("2480",),
    "Raipur": ("4920",),
    "Kochi": ("6820",),
    "Thiruvananthapuram": ("6950",),
    "Kozhikode": ("6730",),
}


def city_for(pin: str, *names: str | None) -> str | None:
    """The city for this PIN. `names` are what the customer and the order say, in order.

    Returns None when every name belongs to another part of the country."""
    known = [name for name in names if name]
    pins = {name: _CITY_PINS.get(name.strip().title(), ()) for name in known}
    # "Secunderabad" and "New Delhi" stay as the customer wrote them.
    for name in known:
        if pin.startswith(pins[name] or ("-",)):
            return name
    for name, starts in _CITY_PINS.items():
        if pin.startswith(starts):
            return name
    for name in known:
        if not pins[name] or any(start[:2] == pin[:2] for start in pins[name]):
            return name
    return None


# Only a well-known name at the end counts, so an area is never taken for a city.
_CITY = re.compile(
    r",\s*(mumbai|navi mumbai|thane|pune|nagpur|nashik|new delhi|delhi|noida|greater noida"
    r"|ghaziabad|gurgaon|gurugram|faridabad|bengaluru|bangalore|mysuru|mysore|chennai"
    r"|coimbatore|madurai|salem|tiruchirappalli|trichy|hyderabad|secunderabad|warangal"
    r"|visakhapatnam|vijayawada|kolkata|howrah|ahmedabad|surat|vadodara|rajkot|jaipur"
    r"|jodhpur|udaipur|lucknow|kanpur|agra|varanasi|prayagraj|meerut|indore|bhopal|patna"
    r"|ranchi|bhubaneswar|guwahati|chandigarh|ludhiana|amritsar|dehradun|raipur|kochi"
    r"|thiruvananthapuram|kozhikode"
    r"|" + "|".join(_CITY_NAMES) + r")"
    r"(?:\s*,\s*(?:maharashtra|delhi|uttar pradesh|haryana|karnataka|tamil nadu|telangana"
    r"|andhra pradesh|west bengal|gujarat|rajasthan|madhya pradesh|bihar|jharkhand|odisha"
    r"|assam|punjab|uttarakhand|chhattisgarh|kerala))?(?:\s*,\s*india)?\s*$",
    re.IGNORECASE,
)


def named_city(raw: str) -> str | None:
    """The well-known city that ends the address, before any PIN."""
    raw = re.split(
        r"[\s,\-–]*(?:\bpin(?:\s*code)?\b[\s:\-]*)?\d{5,}",
        _tidy(raw),
        flags=re.IGNORECASE,
    )[0]
    raw = raw.rstrip(" ,.-–")
    found = _CITY.search(raw)
    if not found and "," in raw:
        # "Sector 12, New Delhi, near the metro station": the landmark comes last.
        rest, _, last = raw.rpartition(",")
        if "landmark" in _place("Flat 1," + last):
            found = _CITY.search(rest.rstrip())
    return found and _CITY_NAMES.get(found[1], found[1].title())


_DIGITS = str.maketrans("०१२३४५६७८९௦௧௨௩௪௫௬௭௮௯", "01234567890123456789")
_PIN = r"(?:\bpin(?:\s*code)?|पिन(?:\s*कोड)?|பின்(?:கோடு)?|அஞ்சல் குறியீடு)"
# "560 038" at the end or after its label. Elsewhere it may be a flat and a road number.
_SPLIT_PIN = (
    re.compile(r"(?<!\d)([1-9]\d{2})[ -](\d{3})(?=\s*(?:है|hai)?[\s.।]*$)"),
    re.compile(
        r"(" + _PIN + r"\s*[:\-]?\s*[1-9]\d{2})[ -](\d{3})(?!\d)", re.IGNORECASE
    ),
)
_BUILDING = re.compile(
    r"अपार्टमेंट|सोसा[इय]टी|टावर|टॉवर|भवन|निवास|बिल्डिंग|रेज़?िडेंसी|एन्क्लेव|हाइट्स"
    r"|\b(?:apartments?|apts?|society|towers?|building|bhavan|residency|enclave|heights|complex)\b",
    re.IGNORECASE,
)
_STREET = re.compile(
    r"नगर|रोड|सड़क|सड़क|मार्ग|गली|मोहल्ला|कॉलोनी|सेक्टर|चौक|विहार|बाज़?ार|गाँव|गांव|मकान|फ्लैट|घर"
    r"|நகர்|தெரு|சாலை|வீடு|வீட்டு|பிளாட்"
    r"|\b(?:nagar|road|rd|street|st|marg|gali|colony|sector|chowk|vihar|bazaa?r|layout|cross|main"
    r"|lane|house|flat|plot|door|makaa?n|ghar)\b",
    re.IGNORECASE,
)
# "मकान नंबर पैंतालीस" and "house number forty five".
_SPOKEN_UNIT = re.compile(
    r"(?:\b(?:house|flat|plot|door|makaa?n|ghar)|फ्लैट|मकान|घर|வீட்டு)\s*"
    r"(?:\b(?:number|no)\b|नंबर|नम्बर|எண்)\.?\s+"
    r"(?!(?:is|not|was|wrong|hai|nahi\w*|galat|है|नहीं|नही|गलत|तो|भी|இல்லை|தவறு)(?!\w))[^\W\d]",
    re.IGNORECASE,
)


# An Indian mobile number, or a landline with its area code. A PIN has six digits.
_PHONE = re.compile(
    r"(?<![\d+])(?:(?:\+|00)?91[ -]?|0)?(?:[6-9]\d{4}[ -]?\d{5}|[6-9]\d{2}[ -]\d{3}[ -]\d{4}"
    r"|[6-9]\d{3}[ -]\d{3}[ -]\d{3})(?!\d)"
    r"|(?<!\d)0(?:[1-9]\d[ -]?\d{4}[ -]?\d{4}|[1-9]\d{2}[ -]?\d{3}[ -]?\d{4})(?!\d)"
)
# "phone no. 98765 43210" in an address would otherwise leave "phone no." behind.
_PHONE_LABEL = re.compile(
    r"[\s,;(]*(?:\b(?:my|mera|ph|phone|mob|mobile|contact|call|number|num|no)\b[\s.:#-]*"
    r"|(?:मेरा|फोन|फ़ोन|मोबाइल|नंबर|नम्बर|என்|போன்|மொபைல்|எண்|நம்பர்)[\s.:#-]*)+(?:is|hai|है)?[\s.:#-]*$",
    re.IGNORECASE,
)


def without_phone(raw: str) -> str:
    """The message without phone numbers, so one is never read as a PIN or a date.

    A long number after the word "pincode" is a mistyped PIN and stays."""
    text, out, end = raw.translate(_DIGITS), "", 0
    for match in _PHONE.finditer(text):
        before = text[end : match.start()]
        if re.search(_PIN + r"\s*(?:is|hai|है)?\s*[:\-]?\s*$", before, re.IGNORECASE):
            continue
        out += _PHONE_LABEL.sub("", before) + " "
        end = match.end()
    return (out + text[end:]).strip() if end else raw


def _tidy(raw: str) -> str:
    raw = raw.translate(_DIGITS)
    for split in _SPLIT_PIN:
        raw = split.sub(r"\1\2", raw)
    return raw


def address_parts(raw: str) -> dict[str, str]:
    raw = _tidy(raw)
    match = re.search(
        _PIN + r"\s*(?:है|hai|is)?\s*[:\-]?\s*(\d+)\b|\b(\d{5,})\b",
        raw,
        re.IGNORECASE,
    )
    if not match:
        return _place(raw)
    parts = {"pincode": match[1] or match[2], **_place(raw[: match.start()])}
    if "line1" not in parts:
        # Some people begin with the PIN. A later time or phone number is not a street.
        rest = re.sub(
            r"^[\s,.।:;\-–]*(?:(?:है|hai|and|aur|और|மற்றும்)(?!\w)[\s,]*)*",
            "",
            raw[match.end() :],
            flags=re.IGNORECASE,
        )
        if _STREET.search(rest) and not re.search(r"\d{5,}", rest):
            parts = {**_place(rest), **parts}
    if "line1" not in parts and "landmark" in parts:
        # A named landmark, an area and a PIN are how many Indian addresses are written.
        area = parts.pop("area", "")
        if _STREET.search(area):
            parts["line1"] = area
    parts.pop("area", None)
    return parts


# "SBI ATM ke paas": the place comes before the word for near.
_BEHIND = (
    r"([^,]+?)\s+(?:ke (?:paas|pass|saamne|samne|bagal (?:mein|me)|peeche|piche|upar|neeche)|"
    r"के (?:पास|सामने|बगल में|पीछे|ऊपर|नीचे)|அருகில்|அருகே|எதிரில்|எதிரே|பக்கத்தில்|பக்கத்துல|கிட்ட|பின்புறம்|பின்னால்|மேலே)"
)


def _place(raw: str) -> dict[str, str]:
    """The street and landmark in text without its PIN."""
    parts = {}
    # A pincode label left behind by an unlabelled match is not a place.
    raw = re.sub(
        r"[\s,\-–]*(?:\bpin(?:\s*code)?|पिन(?:\s*कोड)?|பின்(?:கோடு)?)?[\s,:\-–]*$",
        "",
        raw,
        flags=re.IGNORECASE,
    )
    raw = _CITY.sub("", re.sub(r"(?<=[\w\u0900-\u097f]) (?:है|hai)$", "", raw))
    line = re.sub(
        r"^.*(?:(?<!\bno)(?<!नं)(?<!न)[.।]\s+|full address\s*:\s*|address is\s+)",
        "",
        raw,
        flags=re.IGNORECASE,
    )
    line = re.sub(
        r"^(?:(?:wrong|incorrect|galat|गलत)\s*[,:\-]|pata\s*:|पता\s*:|முகவரி\s*:|it is|(?:my )?address\s*:|correct address is)\s*",
        "",
        line,
        flags=re.IGNORECASE,
    ).strip(" ,.")
    line = re.sub(
        r"^(?:(?:actually|sorry|no|it|this|that)[, ]+)*(?:should be|must be|is actually|it's|its)\s+(?=\S*\d|flat|house|plot|door)",
        "",
        line,
        flags=re.IGNORECASE,
    )
    # Drop conversational instructions only before an explicit numbered unit.
    unit = re.search(
        r"(?:^|[ ,])((?:house|flat|plot|unit|door|shop|maka+n|kothi|फ्लैट|प्लॉट|मकान|दुकान|हाउस|வீட்டு எண்|வீடு)"
        r"(?: (?:number|no\.?|नंबर|नम्बर|नं\.?|न\.))?\s*#?\s*\d)",
        line,
        re.IGNORECASE,
    )
    if unit and not re.search(r"\d", line[: unit.start()]):
        # A building or a landmark in front belongs to the address. A greeting does not.
        lead = line[: unit.start()].strip(" ,").rpartition(",")[2].strip()
        behind = re.fullmatch(_BEHIND, lead, re.IGNORECASE)
        if behind:
            parts["landmark"] = behind[1].strip()
        kept = lead + ", " if _BUILDING.search(lead) and not behind else ""
        line = kept + line[unit.start(1) :]
    # "Address change karna hai: Door no 50" and "नया पता लिख लो फ्लैट 202".
    opener = re.match(
        r"(\D*?)((?:(?:door|house|flat|plot|h)\s*)?(?:no\.?|number)?\s*\d"
        r"|(?:flat|plot|house|फ्लैट|प्लॉट|दुकान|हाउस|मकान|घर|பிளாட்|கதவு எண்|வீட்டு எண்|எண்|நம்பர்)\s*(?:no\.?|number|नंबर|नम्बर|नं\.?|न\.|எண்)?\s*\d)",
        line,
        re.IGNORECASE,
    )
    if opener and re.search(
        r"address|\bpata\b|पता|முகவரி|அட்ரஸ்|new one|correct one|சரியானது",
        opener[1],
        re.IGNORECASE,
    ):
        line = line[opener.start(2) :].strip()

    # A separately supplied city after the landmark is not part of the
    # landmark. The serviceability result or shipment supplies the city.
    near = re.fullmatch(
        r"(.*?)(?:\bnear\b|\blandmark\b|\b(?:opposite|opp|beside|behind|above|below|next to|adjacent to)\b\.?(?: to)?|पास में|அடையாளம்)"
        r"\s*[:\-]?\s*(?:the\s+)?([^,]+)(?:,\s*[^,\d]+)?",
        line,
        re.IGNORECASE,
    ) or re.fullmatch(
        r"(.+),\s*" + _BEHIND + r"(?:,?\s*[^,\d]+)?",
        line,
        re.IGNORECASE,
    )
    if near:
        line = _CITY.sub("", near[1].strip(" ,"))
        parts["landmark"] = near[2].strip(" ,.")
    elif first := re.fullmatch(_BEHIND + r"\s*,\s*(\D+)", line, re.IGNORECASE):
        # "Near the Shiva temple, Gandhi Chowk", without a house number.
        parts["landmark"], parts["area"] = first[1].strip(), first[2].strip(" ,.")
    if (
        (re.search(r"\d", line) or ("," in line and _SPOKEN_UNIT.search(line)))
        and any(ch.isalpha() for ch in line)
        and not re.match(r"^pin\b", line, re.IGNORECASE)
    ):
        parts["line1"] = line
    return parts
