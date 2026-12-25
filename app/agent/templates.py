from datetime import date

from app.config.brands import ACTIONS, policy_for

OPENINGS = {
    "CUSTOMER_NOT_REACHABLE": (
        "We couldn't reach you. Which day and slot would suit you for another delivery?",
        "Aapse contact nahi hua. Dobara delivery kis din aur kis slot mein chahiye?",
        "आपसे संपर्क नहीं हुआ। दोबारा डिलीवरी किस दिन और किस समय चाहिए?",
    ),
    "FUTURE_DELIVERY_REQUESTED": (
        "You asked for delivery later. Which day and slot?",
        "Aapne baad mein delivery maangi thi. Kaunsa din aur slot?",
        "आपने बाद में डिलीवरी मांगी थी। कौन सा दिन और समय चाहिए?",
    ),
    "ADDRESS_ISSUE": (
        "Please send your house number, street and six-digit pincode. A nearby landmark helps, if there is one.",
        "Ghar ka number, gali aur 6 digit PIN bhejein. Paas mein koi landmark ho to woh bhi likhein.",
        "मकान नंबर, गली और छह अंकों का पिन भेजें। पास की कोई पहचान हो तो वह भी लिखें।",
    ),
    "COD_NOT_READY": (
        "Would you like to switch to prepaid or choose another delivery day and slot?",
        "Online payment karna hai ya delivery ka naya din aur slot chahiye?",
        "ऑनलाइन भुगतान करना चाहेंगे या डिलीवरी का नया दिन और समय चुनेंगे?",
    ),
    "CUSTOMER_REFUSED": (
        "Delivery was declined. Do you still want this order?",
        "Delivery mana ki thi. Order abhi bhi chahiye?",
        "डिलीवरी मना की गई थी। क्या आपको अभी भी ऑर्डर चाहिए?",
    ),
}
TEXT = {
    "ask": ("Choose a delivery date and slot.", "Delivery ka din aur slot batayein."),
    "day": ("Which delivery date?", "Kis din delivery chahiye?"),
    "slot": ("Which slot?", "Kaunsa slot chahiye?"),
    "invalid": (
        "Choose one date and slot from today through the next 3 days. Sundays and past slots are unavailable. Options:",
        "Aaj se agle 3 din tak ek din aur slot chuniye. Sunday aur beete hue slot nahi milenge. Options:",
    ),
    "pin": (
        "Please provide a serviceable six-digit pincode.",
        "Service area ka 6 digit PIN bhejein.",
    ),
    "redirect": (
        "I can help with delivery time, address, payment or return. What would you like to change?",
        "Delivery ka time, pata, payment ya return mein kya madad chahiye?",
    ),
    "finance": (
        "I can't offer refunds, discounts or free delivery. Would you like another delivery attempt or a return?",
        "Refund, discount ya free delivery nahi de sakte. Dobara delivery chahiye ya return?",
    ),
    "stop": (
        "You’ve opted out. We won’t message you again.",
        "Messages band kar diye hain. Ab hum message nahi bhejenge.",
    ),
    "close": (
        "Sorry for the trouble. I'll close this chat. For help, reply here to reach our delivery desk.",
        "Maaf kijiye. Chat band kar rahe hain. Madad ke liye yahin reply karke delivery desk se baat karein.",
    ),
    "handoff": (
        "Our delivery desk will review this. No new booking is confirmed.",
        "Delivery desk isko check karegi. Nayi booking confirm nahi hui hai.",
    ),
    "pending": (
        "Your request is noted. It has not yet been confirmed by the delivery team.",
        "Request note kar li hai. Delivery team ne abhi confirm nahi kiya hai.",
    ),
    "confirm": ("Please confirm", "Confirm karein"),
    "done": ("Confirmed. Thank you!", "Confirm ho gaya. Shukriya!"),
    "reattempt": ("Redelivery", "Dobara delivery"),
    "address": OPENINGS["ADDRESS_ISSUE"][:2],
    "change": ("Update address", "Pata badlein"),
    "rto": ("Return the order to the sender", "Order wapas bhejein"),
    "payment-mode": (
        "Switch to prepaid with a payment link",
        "Payment link se online payment",
    ),
    "morning": ("morning", "subah"),
    "afternoon": ("afternoon", "dopahar"),
    "evening": ("evening", "shaam"),
}


TAMIL_OPENINGS = {
    "CUSTOMER_NOT_REACHABLE": "உங்களைத் தொடர்பு கொள்ள முடியவில்லை. மறுபடியும் எந்த நாள், எந்த நேரத்தில் வரலாம்?",
    "FUTURE_DELIVERY_REQUESTED": "பிறகு டெலிவரி செய்யக் கேட்டிருந்தீர்கள். எந்த நாள், எந்த நேரம் வசதியாக இருக்கும்?",
    "ADDRESS_ISSUE": "வீட்டு எண், தெரு மற்றும் ஆறு இலக்க அஞ்சல் குறியீட்டை அனுப்பவும். அருகில் அடையாளம் இருந்தால் அதையும் சேர்க்கவும்.",
    "COD_NOT_READY": "ஆன்லைனில் பணம் செலுத்த விரும்புகிறீர்களா அல்லது வேறு நாள் மற்றும் நேரத்தைத் தேர்ந்தெடுக்க விரும்புகிறீர்களா?",
    "CUSTOMER_REFUSED": "டெலிவரி மறுக்கப்பட்டது. இந்த ஆர்டர் இன்னும் வேண்டுமா?",
}

NATIVE = {
    "ask": ("डिलीवरी की तारीख और समय बताएं।", "டெலிவரி தேதியும் நேரமும் கூறவும்."),
    "day": ("किस तारीख को डिलीवरी चाहिए?", "எந்த தேதியில் டெலிவரி வேண்டும்?"),
    "slot": ("कौन सा समय चाहिए?", "எந்த நேரம் வசதியாக இருக்கும்?"),
    "invalid": (
        "आज से अगले 3 दिनों तक की एक तारीख और समय चुनें। रविवार और बीते हुए समय उपलब्ध नहीं हैं। विकल्प:",
        "இன்று முதல் அடுத்த 3 நாட்களுக்குள் ஒரு தேதியையும் நேரத்தையும் தேர்வு செய்யவும். ஞாயிறு மற்றும் கடந்த நேரங்களைத் தேர்வு செய்ய முடியாது. விருப்பங்கள்:",
    ),
    "pin": (
        "हमारे सेवा क्षेत्र का छह अंकों का पिनकोड भेजें।",
        "சேவை கிடைக்கும் ஆறு இலக்க அஞ்சல் குறியீட்டை அனுப்பவும்.",
    ),
    "redirect": (
        "मैं डिलीवरी का समय, पता, भुगतान या वापसी में मदद कर सकता हूँ। क्या बदलना है?",
        "டெலிவரி நேரம், முகவரி, கட்டணம் அல்லது பொருளைத் திருப்பி அனுப்புவது குறித்து உதவ முடியும். என்ன மாற்ற வேண்டும்?",
    ),
    "finance": (
        "मैं रिफंड, छूट या मुफ्त डिलीवरी नहीं दे सकता। दोबारा डिलीवरी चाहिए या वापसी?",
        "பணத்தைத் திருப்பித் தரவோ, தள்ளுபடி அல்லது இலவச டெலிவரி வழங்கவோ முடியாது. மீண்டும் டெலிவரி வேண்டுமா அல்லது திருப்பி அனுப்பவா?",
    ),
    "stop": (
        "संदेश बंद कर दिए गए हैं। अब हम आपको संदेश नहीं भेजेंगे।",
        "செய்திகள் நிறுத்தப்பட்டன. இனி உங்களுக்குச் செய்தி அனுப்ப மாட்டோம்.",
    ),
    "close": (
        "असुविधा के लिए क्षमा करें। बातचीत समाप्त कर रहे हैं। डिलीवरी टीम की मदद के लिए यहीं जवाब दें।",
        "சிரமத்திற்கு மன்னிக்கவும். உரையாடலை முடிக்கிறோம். டெலிவரி குழுவின் உதவிக்கு இங்கே பதிலளிக்கவும்.",
    ),
    "handoff": (
        "हमारी डिलीवरी टीम आपका अनुरोध देखेगी। नई बुकिंग की पुष्टि नहीं हुई है।",
        "டெலிவரி குழு உங்கள் கோரிக்கையைப் பரிசீலிக்கும். புதிய முன்பதிவு உறுதி செய்யப்படவில்லை.",
    ),
    "pending": (
        "आपका अनुरोध दर्ज है। डिलीवरी टीम की पुष्टि बाकी है।",
        "உங்கள் கோரிக்கை பதிவாகியுள்ளது. டெலிவரி குழு இன்னும் உறுதி செய்யவில்லை.",
    ),
    "confirm": ("कृपया पुष्टि करें", "தயவுசெய்து உறுதி செய்யவும்"),
    "done": ("पुष्टि हो गई। धन्यवाद!", "உறுதி செய்யப்பட்டது. நன்றி!"),
    "reattempt": ("दोबारा डिलीवरी", "மீண்டும் டெலிவரி"),
    "address": (OPENINGS["ADDRESS_ISSUE"][2], TAMIL_OPENINGS["ADDRESS_ISSUE"]),
    "change": ("पता बदलें", "முகவரியை மாற்றவும்"),
    "rto": ("ऑर्डर भेजने वाले को वापस भेजें", "ஆர்டரை அனுப்பியவருக்குத் திருப்பி அனுப்பவும்"),
    "payment-mode": (
        "भुगतान लिंक से ऑनलाइन भुगतान चुनें",
        "கட்டண இணைப்பு மூலம் ஆன்லைனில் முன்பணம் செலுத்தவும்",
    ),
    "morning": ("सुबह", "காலை"),
    "afternoon": ("दोपहर", "மதியம்"),
    "evening": ("शाम", "மாலை"),
    "reminder": ("क्या अभी भी डिलीवरी चाहिए?", "இன்னும் டெலிவரி வேண்டுமா?"),
}
TEXT["reminder"] = ("Do you still need this delivery?", "Delivery abhi bhi chahiye?")


# Every name here is also understood in a reply, so a customer can copy the date back.
_ENGLISH = (
    ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ],
)
_DATES = {
    "en": _ENGLISH,
    "hinglish": _ENGLISH,
    "hi": (
        ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
        [
            "जनवरी",
            "फरवरी",
            "मार्च",
            "अप्रैल",
            "मई",
            "जून",
            "जुलाई",
            "अगस्त",
            "सितंबर",
            "अक्टूबर",
            "नवंबर",
            "दिसंबर",
        ],
    ),
    "ta": (
        [
            "திங்கட்கிழமை",
            "செவ்வாய்க்கிழமை",
            "புதன்கிழமை",
            "வியாழக்கிழமை",
            "வெள்ளிக்கிழமை",
            "சனிக்கிழமை",
            "ஞாயிற்றுக்கிழமை",
        ],
        [
            "ஜனவரி",
            "பிப்ரவரி",
            "மார்ச்",
            "ஏப்ரல்",
            "மே",
            "ஜூன்",
            "ஜூலை",
            "ஆகஸ்ட்",
            "செப்டம்பர்",
            "அக்டோபர்",
            "நவம்பர்",
            "டிசம்பர்",
        ],
    ),
}


def day_name(lang: str, day: str) -> str:
    """ "2026-12-26" as "Saturday 26 December"."""
    found = date.fromisoformat(day)
    weekdays, months = _DATES[lang]
    return f"{weekdays[found.weekday()]} {found.day} {months[found.month - 1]}"


def say(lang: str, key: str) -> str:
    if lang in ("hi", "ta"):
        return NATIVE[key][int(lang == "ta")]
    return TEXT[key][int(lang == "hinglish")]


def opening(reason: str, brand: str, preferred: str | None) -> str:
    policy = policy_for(brand)
    langs = [policy.language(preferred)]
    if preferred is None and langs[0] == "en" and "hi" in policy.languages:
        langs.append("hi")
    greeting = {"en": "Hello!", "hi": "नमस्ते!", "ta": "வணக்கம்!", "hinglish": "Namaste!"}
    en, roman, hi = OPENINGS[reason]
    messages = {"en": en, "hinglish": roman, "hi": hi, "ta": TAMIL_OPENINGS[reason]}

    def render(lang: str) -> str:
        prefix = greeting[lang] + " " if policy.tone == "friendly" else ""
        return prefix + (
            messages[lang]
            if policy.unrestricted
            else menu(lang, policy.allowed_actions)
        )

    message = "\n".join(map(render, langs))
    return f"Dellivery · {brand}\n{message}"


def menu(lang: str, actions: frozenset[str], *, finance: bool = False) -> str:
    heading = {
        "en": "Available options",
        "hi": "उपलब्ध विकल्प",
        "ta": "கிடைக்கும் விருப்பங்கள்",
        "hinglish": "Available options",
    }[lang]
    if finance:
        heading = (
            {
                "en": "I can't offer refunds, discounts or free delivery.",
                "hi": "रिफंड, छूट या मुफ्त डिलीवरी नहीं दे सकते।",
                "ta": "பணம் திரும்ப, தள்ளுபடி அல்லது இலவச டெலிவரி வழங்க முடியாது.",
                "hinglish": "Refund, discount ya free delivery nahi de sakte.",
            }[lang]
            + " "
            + heading
        )
    if not actions:
        return say(lang, "handoff")
    return (
        heading
        + ": "
        + " · ".join(
            say(lang, "change" if action == "address" else action)
            for action in ACTIONS
            if action in actions
        )
    )
