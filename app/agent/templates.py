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
        "Please send your house number, street, landmark and six-digit pincode.",
        "Ghar ka number, gali, landmark aur 6 digit PIN bhejein.",
        "मकान नंबर, गली, पास की पहचान और छह अंकों का पिन भेजें।",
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
        "That date or slot is unavailable. No Sundays or past slots.",
        "Yeh din ya slot available nahi hai. Sunday aur beete hue slot nahi milenge.",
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
        "Switch to prepaid via a TMS payment link",
        "TMS link se online payment",
    ),
    "morning": ("morning", "subah"),
    "afternoon": ("afternoon", "dopahar"),
    "evening": ("evening", "shaam"),
}


def say(lang: str, key: str) -> str:
    return TEXT[key][int(lang == "hinglish")]


def opening(reason: str, brand: str, preferred: str | None) -> str:
    en, roman, hi = OPENINGS[reason]
    message = {"en": en, "hinglish": roman, "hi": hi}.get(preferred, en + "\n" + hi)
    return f"Dellivery · {brand}\n{message}"
