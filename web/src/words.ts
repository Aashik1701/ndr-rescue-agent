// Screen text around the chat. The assistant's own messages come from the server.
// Hindi, Hinglish and Tamil here still need a native speaker's review.
type Words = {
  message: string;
  send: string;
  sending: string;
  language: string;
  stop: string;
  intro: string;
  agree: string;
  time: string;
  day: string;
  slot: string;
  address: string;
  pay: string;
  refuse: string;
  help: string;
  format: string;
  yes: string;
  no: string;
  check: string;
  expired: string;
  change: string;
  noted: string;
  done: string;
  person: string;
  saved: string;
  joined: string;
  resumed: string;
  desk: string;
  closed: string;
  stopped: string;
  failed: string;
  offline: string;
  retry: string;
  replies: string;
  cleared: string;
  broken: string;
};
export const words: Record<string, Words> = {
  en: {
    message: "Message",
    send: "Send",
    sending: "Sending…",
    language: "Language",
    stop: "Send STOP to opt out",
    intro:
      "Tell us what to do with this delivery. Tap an option or write your own message.",
    agree: "Nothing changes until you confirm it.",
    time: "New delivery time",
    day: "Choose a day",
    slot: "Choose a time",
    address: "My address is wrong",
    pay: "I want to pay online",
    refuse: "I don't want this order",
    help: "I want to talk to a person",
    format: "Example: Flat 302, Lake Road, near SBI ATM, 560038",
    yes: "Yes",
    no: "No",
    check: "Please check before you say yes",
    expired: "This time is no longer available. Choose another one.",
    change: "Change day or time",
    noted: "Request noted. The delivery team has not confirmed it yet.",
    done: "The delivery team has accepted your request. If something is wrong, write here.",
    person:
      "You are waiting for a person from our delivery desk. We cannot say when they will reply. You can add details here.",
    saved: "Your message is saved for the desk. Nobody has replied to it yet.",
    joined: "A person from our support team has joined and can read this chat.",
    resumed: "Our support team has left the chat. The assistant answers again.",
    desk: "You are chatting with our support team.",
    closed: "This chat is closed. Write here if you need help.",
    stopped:
      "You have opted out. We will not message this phone number again, about any parcel.",
    failed:
      "We could not check that this was sent. Draft saved. Press Send to try again.",
    offline: "Connection lost. Trying again.",
    retry: "Try now",
    replies: "Suggested replies",
    cleared: "Older messages in this chat have been deleted.",
    broken: "This page stopped working. Reload it to see the latest messages.",
  },
  hinglish: {
    message: "Message",
    send: "Bhejein",
    sending: "Bhej rahe hain…",
    language: "Bhasha",
    stop: "Band karne ke liye STOP bhejein",
    intro:
      "Is delivery ka kya karna hai? Neeche se chunein ya apna message likhein.",
    agree: "Aapke confirm karne tak kuch nahi badlega.",
    time: "Delivery ka naya time",
    day: "Din chunein",
    slot: "Time chunein",
    address: "Mera address galat hai",
    pay: "Online payment karna hai",
    refuse: "Order nahi chahiye",
    help: "Mujhe kisi insaan se baat karni hai",
    format: "Jaise: Flat 302, Lake Road, SBI ATM ke paas, 560038",
    yes: "Haan",
    no: "Nahi",
    check: "Haan bolne se pehle check karein",
    expired: "Yeh time ab available nahi hai. Doosra time chunein.",
    change: "Din ya time badlein",
    noted: "Request note ho gayi. Delivery team ne abhi confirm nahi kiya.",
    done: "Delivery team ne request maan li hai. Kuch galat ho to yahin likhein.",
    person:
      "Aap hamari delivery desk ke jawab ka wait kar rahe hain. Jawab kab aayega, abhi nahi keh sakte. Aap yahan aur jaankari likh sakte hain.",
    saved:
      "Aapka message desk ke liye save hai. Abhi tak kisi ne jawab nahi diya hai.",
    joined:
      "Support team ka ek member chat mein aa gaya hai aur ise padh sakta hai.",
    resumed: "Support team chat se chali gayi hai. Ab assistant jawab dega.",
    desk: "Aap support team se baat kar rahe hain.",
    closed: "Chat band hai. Madad chahiye to yahin likhein.",
    stopped:
      "Messages band hain. Ab is phone number par kisi bhi parcel ka message nahi bhejenge.",
    failed:
      "Pata nahi chala ki message gaya ya nahi. Message yahin hai. Dobara bhejne ke liye button dabayein.",
    offline: "Connection nahi hai. Dobara koshish kar rahe hain.",
    retry: "Abhi try karein",
    replies: "Jawab ke options",
    cleared: "Is chat ke purane messages delete ho chuke hain.",
    broken:
      "Yeh page ruk gaya hai. Naye messages dekhne ke liye page dobara kholein.",
  },
  hi: {
    message: "संदेश",
    send: "भेजें",
    sending: "भेज रहे हैं…",
    language: "भाषा",
    stop: "बंद करने के लिए STOP भेजें",
    intro: "इस डिलीवरी का क्या करना है? नीचे से चुनें या अपना संदेश लिखें।",
    agree: "आपकी पुष्टि के बिना कुछ नहीं बदलेगा।",
    time: "डिलीवरी का नया समय",
    day: "दिन चुनें",
    slot: "समय चुनें",
    address: "मेरा पता गलत है",
    pay: "ऑनलाइन भुगतान करना है",
    refuse: "ऑर्डर नहीं चाहिए",
    help: "मुझे किसी व्यक्ति से बात करनी है",
    format: "जैसे: Flat 302, Lake Road, SBI ATM के पास, 560038",
    yes: "हाँ",
    no: "नहीं",
    check: "हाँ कहने से पहले जांच लें",
    expired: "यह समय अब उपलब्ध नहीं है। दूसरा समय चुनें।",
    change: "दिन या समय बदलें",
    noted: "अनुरोध दर्ज है। डिलीवरी टीम ने अभी पुष्टि नहीं की है।",
    done: "डिलीवरी टीम ने अनुरोध स्वीकार कर लिया है। कुछ गलत हो तो यहीं लिखें।",
    person:
      "आप हमारी डिलीवरी टीम के जवाब का इंतज़ार कर रहे हैं। जवाब कब आएगा, यह अभी नहीं कह सकते। आप यहाँ और जानकारी लिख सकते हैं।",
    saved: "आपका संदेश टीम के लिए सहेज लिया गया है। अभी किसी ने जवाब नहीं दिया है।",
    joined: "हमारी सहायता टीम से एक व्यक्ति जुड़ गए हैं और यह बातचीत पढ़ सकते हैं।",
    resumed: "सहायता टीम बातचीत से चली गई है। अब असिस्टेंट जवाब देगा।",
    desk: "आप हमारी सहायता टीम से बात कर रहे हैं।",
    closed: "यह बातचीत बंद है। मदद चाहिए तो यहीं लिखें।",
    stopped: "संदेश बंद हैं। अब इस फ़ोन नंबर पर किसी भी पार्सल का संदेश नहीं भेजेंगे।",
    failed:
      "पता नहीं चला कि संदेश गया या नहीं। आपका संदेश यहीं है। दोबारा भेजने के लिए बटन दबाएं।",
    offline: "कनेक्शन टूट गया। दोबारा कोशिश कर रहे हैं।",
    retry: "अभी कोशिश करें",
    replies: "सुझाए गए जवाब",
    cleared: "इस चैट के पुराने संदेश हटा दिए गए हैं।",
    broken: "यह पेज रुक गया है। नए संदेश देखने के लिए पेज दोबारा खोलें।",
  },
  ta: {
    message: "செய்தி",
    send: "அனுப்பு",
    sending: "அனுப்புகிறோம்…",
    language: "மொழி",
    stop: "நிறுத்த STOP என அனுப்பவும்",
    intro:
      "இந்த டெலிவரியை என்ன செய்ய வேண்டும்? கீழே தேர்ந்தெடுக்கவும் அல்லது செய்தி எழுதவும்.",
    agree: "நீங்கள் உறுதி செய்யும் வரை எதுவும் மாறாது.",
    time: "புதிய டெலிவரி நேரம்",
    day: "நாளைத் தேர்ந்தெடுக்கவும்",
    slot: "நேரத்தைத் தேர்ந்தெடுக்கவும்",
    address: "என் முகவரி தவறு",
    pay: "ஆன்லைனில் பணம் செலுத்த வேண்டும்",
    refuse: "இந்த ஆர்டர் வேண்டாம்",
    help: "ஒரு நபரிடம் பேச வேண்டும்",
    format: "எ.கா: Flat 302, Lake Road, SBI ATM அருகில், 560038",
    yes: "ஆம்",
    no: "இல்லை",
    check: "ஆம் என்று சொல்வதற்கு முன் சரிபார்க்கவும்",
    expired: "இந்த நேரம் இப்போது கிடைக்காது. வேறு நேரத்தைத் தேர்ந்தெடுக்கவும்.",
    change: "நாள் அல்லது நேரத்தை மாற்றவும்",
    noted: "கோரிக்கை பதிவாகியுள்ளது. டெலிவரி குழு இன்னும் உறுதி செய்யவில்லை.",
    done: "டெலிவரி குழு கோரிக்கையை ஏற்றுக்கொண்டது. ஏதேனும் தவறு இருந்தால் இங்கே எழுதவும்.",
    person:
      "எங்கள் டெலிவரி குழுவின் பதிலுக்காகக் காத்திருக்கிறீர்கள். எப்போது பதில் வரும் என்று சொல்ல முடியாது. மேலும் விவரங்களை இங்கே எழுதலாம்.",
    saved: "உங்கள் செய்தி குழுவுக்காகச் சேமிக்கப்பட்டது. இன்னும் யாரும் பதிலளிக்கவில்லை.",
    joined:
      "எங்கள் உதவிக் குழுவிலிருந்து ஒருவர் இணைந்துள்ளார். அவர் இந்த உரையாடலைப் படிக்கலாம்.",
    resumed: "உதவிக் குழு உரையாடலிலிருந்து வெளியேறியது. இனி உதவியாளர் பதிலளிப்பார்.",
    desk: "எங்கள் உதவிக் குழுவுடன் பேசுகிறீர்கள்.",
    closed: "இந்த உரையாடல் முடிந்தது. உதவி தேவைப்பட்டால் இங்கே எழுதவும்.",
    stopped:
      "செய்திகள் நிறுத்தப்பட்டன. இனி இந்த எண்ணுக்கு எந்தப் பார்சல் பற்றியும் செய்தி அனுப்ப மாட்டோம்.",
    failed:
      "செய்தி சென்றதா எனத் தெரியவில்லை. உங்கள் செய்தி இங்கேயே உள்ளது. மீண்டும் அனுப்ப பொத்தானை அழுத்தவும்.",
    offline: "இணைப்பு துண்டிக்கப்பட்டது. மீண்டும் முயற்சிக்கிறோம்.",
    retry: "இப்போது முயற்சி",
    replies: "பரிந்துரைக்கப்பட்ட பதில்கள்",
    cleared: "இந்த உரையாடலின் பழைய செய்திகள் நீக்கப்பட்டன.",
    broken: "இந்தப் பக்கம் நின்றுவிட்டது. புதிய செய்திகளைப் பார்க்க மீண்டும் திறக்கவும்.",
  },
};
export const names: Record<string, string> = {
  en: "English",
  hinglish: "Hinglish",
  hi: "हिन्दी",
  ta: "தமிழ்",
};
// Language tags for screen readers and date formats.
export const tags: Record<string, string> = {
  en: "en-IN",
  hinglish: "hi-Latn",
  hi: "hi-IN",
  ta: "ta-IN",
};
/** The voice a screen reader needs. Latin letters are English, unless it is Hinglish. */
export function voice(text: string, language?: string) {
  if (/[\u0b80-\u0bff]/.test(text)) return "ta";
  if (/[\u0900-\u097f]/.test(text)) return "hi";
  return language === "hinglish" ? tags.hinglish : tags.en;
}
export function dayName(date: string, language: string, short = false) {
  const locale = language === "hinglish" ? "en-IN" : tags[language];
  return new Date(date + "T12:00:00+05:30").toLocaleDateString(locale, {
    timeZone: "Asia/Kolkata",
    weekday: short ? "short" : "long",
    day: "numeric",
    month: short ? "short" : "long",
  });
}
