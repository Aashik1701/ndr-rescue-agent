"""What a customer reads, in every language."""

import re

import pytest

from app.agent.templates import NATIVE, OPENINGS, TAMIL_OPENINGS, TEXT, say

LANGUAGES = ("en", "hinglish", "hi", "ta")


def test_every_message_exists_in_every_language():
    assert NATIVE.keys() == TEXT.keys()
    assert OPENINGS.keys() == TAMIL_OPENINGS.keys()
    for key in TEXT:
        assert all(say(lang, key).strip() for lang in LANGUAGES)


@pytest.mark.parametrize("lang", LANGUAGES)
def test_customers_do_not_read_our_system_names(lang):
    said = [say(lang, key) for key in TEXT]
    assert not [text for text in said if re.search(r"\b(TMS|NDR|RTO|COD|AWB)\b", text)]


def test_each_language_uses_its_own_letters():
    for key in TEXT:
        assert re.search(r"[\u0900-\u097f]", say("hi", key))
        assert re.search(r"[\u0b80-\u0bff]", say("ta", key))
        assert say("en", key).replace("’", "'").isascii()
        assert say("hinglish", key).isascii()
