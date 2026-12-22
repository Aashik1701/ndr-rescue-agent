"""Only allow fixed delivery vocabulary to cross the inference boundary."""

import logging
import re
import unicodedata
from contextlib import contextmanager

from app.nlu.rules import ADDRESS

_LOCATION = re.compile(
    r"\d|@|://|[,/#]|\b(?:road|rd|lane|street|sector|block|floor|apt|apartment\w*|building|colony|nagar|gali|marg|opposite|behind|beside|residency|tower|park|society|mandir|temple|school|hospital|pin|village|locality)\b"
    r"|गली|सड़क|नगर|मंजिल|पिन|வீடு|நகர்|சாலை|தெரு|கோவில்|அஞ்சல்|மாடி"
)
# Unknown words (including arbitrary names) never go to the provider.
_VOCABULARY = """
i my me we they can could please not no want would like rather need instead this it
parcel item package order shipment courier delivery driver bring come back later next
day after tomorrow today early late breakfast lunch dinner noon sunset sunrise before
work night available unavailable away missed home leave another time postpone move delay
visit again retry collect receive accept keep decline refuse reject send sender unwanted
mine mistake cash change coins card pay digitally digital link bank money wallet
transfer electronic use help support human person speak call mera meri mujhe nahi mat
chahiye ghar baad pehle paisa paise hai abhi lena bhejo lo dena laana phir din raat
khana waqt nashta मुझे मेरा पार्सल फिर दोबारा भेजें लेना नकद पैसे भुगतान बाद पहले अगली
बार समय नहीं अभी घर पर हूं हूँ लाना चाहिए भोजन रात दिन पैसा मदद என் எனக்கு பார்சல்
வேண்டும் பணம் காசு இல்லை பிறகு முன் உணவு இரவு நேரம் வாங்க முடியாது வேறு கொண்டு வரவும்
வாருங்கள் அனுப்பவும் உதவி
"""
_WORDS = frozenset(_VOCABULARY.split())


def safe_features(raw: str) -> str | None:
    text = unicodedata.normalize("NFKC", raw).casefold()
    if ADDRESS.search(text) or _LOCATION.search(text):
        return None
    tokens = [word.strip(".!?।:;") for word in text.split()]
    words = [word for word in tokens if word in _WORDS]
    return " ".join(words[:64]) if words else None


@contextmanager
def private_logs():
    """Drop request content before handlers can format arguments or tracebacks."""
    previous = logging.getLogRecordFactory()

    def factory(*args, **kwargs):
        record = previous(*args, **kwargs)
        if (
            record.name.startswith(
                (
                    "httpx",
                    "httpcore",
                    "sqlalchemy",
                    "asyncpg",
                    "app.",
                    "uvicorn.access",
                    "uvicorn.error",
                    "fastapi",
                    "starlette",
                    "asyncio",
                )
            )
            or record.exc_info
            or record.stack_info
        ):
            if record.name != "app.services.outbox" or record.msg not in (
                "Outbox encryption key mismatch",
                "Outbox recovery interrupted. Retrying shortly.",
            ):
                record.msg = f"Redacted {record.levelname.lower()} event ({record.module}:{record.lineno})"
            record.args = ()
            record.exc_info = record.exc_text = record.stack_info = None
        return record

    logging.setLogRecordFactory(factory)
    try:
        yield
    finally:
        logging.setLogRecordFactory(previous)
