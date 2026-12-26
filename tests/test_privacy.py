"""What the desk hides, on every conversation in the test sets."""

import json
import re
from pathlib import Path

import pytest

from app.agent.templates import say
from app.nlu.rules import _tidy
from app.services.privacy import HIDDEN, history, message, reference

HERE = Path(__file__).parent


def texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from texts(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from texts(item)


SETS = [
    text
    for name in ("holdout", "m8_round2", "m8_round3", "blind_cases", "everyday")
    for text in texts(json.loads((HERE / f"{name}.json").read_text()))
]


def test_every_message_with_a_pin_is_hidden():
    pin = re.compile(r"(?<!\d)[1-9]\d{5}(?!\d)")
    found = [t for t in SETS if pin.search(_tidy(t))]
    assert len(found) > 40
    for text in found:
        assert not re.search(r"\d{3}", message("customer", text, ())), text


@pytest.mark.parametrize(
    "text",
    [
        "Flat 302, Shanti Apartments",
        "22 Park Street",
        "45/2, Lake View",
        "मकान 45, गांधी नगर",
        "घर नंबर 12",
        "शिव मंदिर के पास, गांधी चौक",
        "ghar no 12 gandhi nagar",
        "முகவரி: 45, காந்தி நகர்",
        "It is opposite the Hill Museum",
    ],
)
def test_an_address_without_a_pin_is_hidden(text):
    for role in ("customer", "desk", "review"):
        assert message(role, text, ()) == HIDDEN


@pytest.mark.parametrize(
    "text",
    [
        "Monday after 5pm works for me",
        "29 December, evening",
        "main ghar pe nahi tha, kal aana",
        "Yes, that's the correct address.",
        "हाँ, यही सही पता है।",
        "आज शाम चौकीदार को दे देना।",
        "मेरा पता गलत है",
        "STOP",
        "I already paid 1,299 online",
    ],
)
def test_ordinary_messages_stay_readable(text):
    assert message("customer", text, ()) == text


@pytest.mark.parametrize("lang", ["en", "hi", "hinglish", "ta"])
def test_the_proposed_address_is_hidden_in_every_language(lang):
    card = (
        f"{say(lang, 'confirm')} — {say(lang, 'change')} · 9 Hill Road, Agra, 282001?"
    )
    seen = message("agent", card, ())
    assert HIDDEN in seen and "Hill" not in seen and "282001" not in seen


def test_numbers_and_references():
    seen = message("customer", "Call +91 98765 43210 about DLVX101998", ("DLVX101998",))
    assert seen == "Call ••••10 about ••••998"
    assert message("customer", "write to a.b@example.com", ()) == (
        "write to [Email hidden]"
    )
    assert reference("DLVTEST101998") == "••••1998"
    assert reference("A1") == "••••"
    # Our own steps hold no customer words. They must stay exact.
    step = "Simulated inbox · message 1234567"
    assert message("dispatch", step, ()) == step


def test_words_we_could_not_read_are_hidden_while_an_address_is_wanted():
    def seen(text, step, reason="ADDRESS_ISSUE"):
        rows = [{"role": "customer", "text": text}, {"role": "parse", "text": step}]
        return history(rows, (), reason)[0]["text"]

    odd = "third lane behind my uncle"
    assert seen(odd, "No action · en · AWAITING_ADDRESS") == HIDDEN
    assert seen(odd, "address · en · HANDOFF", "COD_NOT_READY") == HIDDEN
    assert seen("ok", "No action · en · AWAITING_ADDRESS") == "ok"
    late = "Please come in the evening"
    assert seen(late, "reattempt · en · AWAITING_DATE_SLOT") == late
