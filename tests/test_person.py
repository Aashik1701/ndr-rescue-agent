"""Asking for a person, in every language, without false alarms."""

from datetime import datetime
from unittest.mock import AsyncMock

import pytest

from app.agent.machine import IST, Session, State
from app.nlu.rules import requests_person

NOW = datetime(2026, 12, 22, 10, tzinfo=IST)
ASKS = [
    "can i speak to a human?",
    "i want to talk to a person",
    "connect me to an agent",
    "please connect me with customer care",
    "i need a human",
    "why can't i talk to an agent",
    "agent please",
    "customer care",
    "mujhe kisi insaan se baat karni hai",
    "kisi se baat karni hai",
    "customer care se baat karao",
    "agent se baat karwa do",
    "mujhe agent chahiye",
    "मुझे किसी व्यक्ति से बात करनी है",
    "किसी इंसान से बात करनी है",
    "कस्टमर केयर से बात कराइए",
    "ஒரு நபரிடம் பேச வேண்டும்",
    "யாரிடமாவது பேசணும்",
    "வாடிக்கையாளர் சேவையிடம் பேச வேண்டும்",
    "மனிதரிடம் பேச முடியுமா",
]
OTHER = [
    "i don't want to talk to an agent",
    "the agent was rude",
    "delivery person did not call me",
    "ask the delivery agent to call me first",
    "i need an agent to deliver it tomorrow",
    "give it to the person at the gate",
    "someone else will collect it",
    "i spoke to the delivery person yesterday",
    "deliver tomorrow evening",
    "kisi se baat nahi karni hai",
    "mujhe agent se baat nahi karni",
    "agent ne call nahi kiya",
    "delivery boy ko bolo call kare",
    "किसी से बात नहीं करनी",
    "मुझे एजेंट से बात नहीं करनी है",
    "एजेंट ने फोन नहीं किया",
    "யாரிடமும் பேச வேண்டாம்",
    "நாளை மாலை வாருங்கள்",
    "நபர் வரவில்லை",
    "i will talk to my manager and tell you",
    "i need to talk to someone at home first",
    "please do not make me talk to support",
]


@pytest.mark.parametrize("text", ASKS)
def test_recognised(text):
    assert requests_person(text)


@pytest.mark.parametrize("text", OTHER)
def test_not_a_request(text):
    assert not requests_person(text)


@pytest.mark.parametrize(
    "state",
    [
        State.AWAITING_INTENT,
        State.AWAITING_DATE_SLOT,
        State.AWAITING_ADDRESS,
        State.AWAITING_CONFIRM,
        State.RESOLVED,
    ],
)
async def test_reaches_the_desk_without_a_write(state):
    c = Session(
        key="k",
        lang="en",
        city="Chennai",
        state=state,
        action="reattempt",
        fields={"date": "2026-12-23", "slot": "evening"},
    )
    await c.receive("I want to talk to a person", NOW, AsyncMock())
    assert c.state == State.HANDOFF and c.asked_person
    assert "asked_person" not in c.model_dump_json()
    assert await c.receive("yes", NOW, AsyncMock()) is None
    assert c.state == State.HANDOFF


async def test_stop_wins_over_a_request_for_a_person():
    c = Session(key="k", lang="en", city="Chennai", state=State.AWAITING_INTENT)
    await c.receive("Stop messaging me. I want to talk to a person", NOW, AsyncMock())
    assert c.action == "opt-out"
