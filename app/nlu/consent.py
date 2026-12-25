"""Accept agreement only when every word is known. Anything else is not consent."""

import re

# At least one of these must be present.
_CORE = frozenset(
    [
        "yes",
        "yeah",
        "yep",
        "yup",
        "ya",
        "yea",
        "ok",
        "okay",
        "okey",
        "sure",
        "fine",
        "correct",
        "right",
        "perfect",
        "great",
        "good",
        "confirm",
        "confirmed",
        "done",
        "haan",
        "haa",
        "han",
        "ha",
        "ji",
        "theek",
        "thik",
        "sahi",
        "pakka",
        "bilkul",
        "हाँ",
        "हां",
        "जी",
        "ठीक",
        "सही",
        "पक्का",
        "बिल्कुल",
        "बिलकुल",
        "ओके",
        "ஆம்",
        "ஆமாம்",
        "ஆமா",
        "ஆமாங்க",
        "சரி",
        "சரிங்க",
        "சரியாக",
        "சரிதான்",
        "சரிதாங்க",
        "ஓகே",
        "கரெக்ட்",
        "உறுதி",
    ]
)
_FILLER = frozenset(
    [
        "please",
        "pls",
        "plz",
        "go",
        "ahead",
        "do",
        "it",
        "that's",
        "thats",
        "that",
        "is",
        "this",
        "the",
        "all",
        "now",
        "and",
        "so",
        "i",
        "we",
        "said",
        "what",
        "works",
        "for",
        "me",
        "us",
        "looks",
        "thanks",
        "thank",
        "you",
        "sir",
        "madam",
        "bro",
        "exactly",
        "absolutely",
        "definitely",
        "of",
        "course",
        "then",
        "confirming",
        "sounds",
        "hai",
        "h",
        "hain",
        "kar",
        "do",
        "dijiye",
        "dijiyega",
        "dena",
        "karo",
        "kijiye",
        "karein",
        "yahi",
        "yehi",
        "wahi",
        "ye",
        "yeh",
        "rakhiye",
        "rakho",
        "rakh",
        "ab",
        "sab",
        "bhai",
        "bhaiya",
        "yaar",
        "shukriya",
        "dhanyavaad",
        "main",
        "raha",
        "rahi",
        "hoon",
        "hun",
        "karta",
        "karti",
        "है",
        "हैं",
        "कर",
        "दो",
        "दीजिए",
        "दीजिएगा",
        "दें",
        "देना",
        "करो",
        "करें",
        "कीजिए",
        "यही",
        "वही",
        "यह",
        "ये",
        "सब",
        "अब",
        "रहेगा",
        "रखिए",
        "रखो",
        "रख",
        "भाई",
        "धन्यवाद",
        "शुक्रिया",
        "चाहिए",
        "बोला",
        "कहा",
        "था",
        "मैं",
        "करता",
        "करती",
        "रहा",
        "रही",
        "हूँ",
        "हूं",
        "पुष्टि",
        "அப்படியே",
        "பண்ணுங்க",
        "பண்ணிடுங்க",
        "செய்யுங்க",
        "செய்யுங்கள்",
        "செய்யவும்",
        "செய்கிறேன்",
        "பண்றேன்",
        "வச்சுக்கோங்க",
        "வைங்க",
        "இதுதான்",
        "இது",
        "இதே",
        "இப்போ",
        "இப்ப",
        "எல்லாம்",
        "நன்றி",
        "உள்ளது",
        "இருக்கு",
        "கண்டிப்பா",
        "கண்டிப்பாக",
        "இருப்பேன்",
        "அதான்",
        "அதுதான்",
        "தான்",
        "சொன்னேனே",
        "சொன்னேன்",
        "ஆங்",
        "ம்ம்",
        "விடுங்கள்",
        "விடுங்க",
    ]
)
# Words that name an action count only for the matching proposal.
_SUBJECT = {
    "address": """
address update updated save change changed new my pata pate badal naya isi pe par bhejna bhejo bhej send there
पता पते बदल बदलो अपडेट नया मेरा इसी पर भेज भेजना भेजिए सेव
முகவரி அட்ரஸ் மாற்றி மாத்தி மாத்துங்க மாத்திடுங்க மாற்றுங்கள் சரியான இங்கேயே அனுப்புங்க அனுப்புங்கள்
""",
    "reattempt": """
deliver delivery redelivery bring come send slot time date book booking same delivered
bhej bhejo bhejna le aao aana aa jao lao leke slot delivery samay
भेज भेजो भेजिए भेजना ले आओ आना लाओ डिलीवरी समय स्लॉट
கொண்டு வாங்க வாருங்கள் அனுப்புங்க டெலிவரி நேரம் ஸ்லாட் பதிவு
""",
    "payment-mode": """
prepaid online payment pay upi link switch change convert make to
प्रीपेड ऑनलाइन भुगतान पेमेंट बदल
ப்ரீபெய்டு ப்ரீபெய்டுக்கு ஆன்லைன் ஆன்லைன்ல மாத்துங்க மாத்திடுங்க மாற்றுங்கள் மாற்றவும் மாற்றி
send bhej bhejo bhejiye gpay phonepe paytm लिंक भेज भेजो भेजिए லிங்க் அனுப்புங்க அனுப்புங்கள்
""",
    "rto": """
return returned send back parcel order item seller sender wapas vapas bhej bhejo lauta
वापस लौटा भेज भेजो भेजिए भेजना पार्सल सामान ऑर्डर वापसी रिटर्न
ரிட்டர்ன் திருப்பி அனுப்பிடுங்க அனுப்புங்க அனுப்புங்கள் பார்சலை பொருளை
take away wapis vapis le lo jao jaiye jaao ले लो जाओ जाइए जाएं
எடுத்துட்டு எடுத்துக்கோங்க எடுத்துக்கொள்ளுங்கள் எடுத்துக்குங்க போங்க
""",
}
_SUBJECT = {action: frozenset(words.split()) for action, words in _SUBJECT.items()}
_RETURN = frozenset(
    [
        "return",
        "returned",
        "back",
        "wapas",
        "vapas",
        "wapis",
        "vapis",
        "lauta",
        "वापस",
        "लौटा",
        "वापसी",
        "रिटर्न",
        "ரிட்டர்ன்",
        "திருப்பி",
    ]
)
_SENDS = frozenset(
    [
        "send",
        "bhej",
        "bhejo",
        "भेज",
        "भेजो",
        "भेजिए",
        "भेजना",
        "அனுப்பிடுங்க",
        "அனுப்புங்க",
        "அனுப்புங்கள்",
    ]
)
# "Correct it", "theek karo" and "சரி பண்ணுங்க" ask for a fix. "Is this right" asks a question.
_NOT_CONSENT = re.compile(
    r"\?|^(?:is|are|can|could|will|would|does|did|should|kya|क्या|what)\b"
    r"|\b(?:correct|right|fix) (?:it|this|the|my)\b|\bright now\b"
    r"|\b(?:theek|thik|sahi) (?:kar|ki)|(?:ठीक|सही) (?:कर|की)|சரி (?:பண்ண|செய்)"
)


def words(text: str) -> list[str]:
    return re.sub(r"[.,!।;:\-–—]+", " ", text).split()


def agrees(text: str, action: str | None) -> bool:
    if _NOT_CONSENT.search(text):
        return False
    tokens = words(text)
    seen = set(tokens)
    if not tokens or len(tokens) > 14 or not (seen & _CORE):
        return False
    if action == "rto" and seen & _SENDS and not seen & _RETURN:
        return False  # "Yes, send it" does not say in which direction.
    return seen <= _CORE | _FILLER | _SUBJECT.get(action or "", frozenset())
