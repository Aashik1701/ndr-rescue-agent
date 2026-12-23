import csv
import json
from datetime import date
from unittest.mock import AsyncMock

import pytest

from app.agent.machine import Session, State
from app.nlu import rules
from app.nlu.consent import agrees
from app.tms.contracts import Serviceability
from scripts import round3
from scripts.eval import NOW

# Developer wording throughout. Nothing here is copied from the blinded set.


async def talk(*turns):
    async def check(pin):
        return Serviceability(pincode=pin, valid=True, serviceable=pin != "999999")

    c = Session(key="k", city="Chennai", lang="en", state=State.AWAITING_INTENT)
    for text in turns:
        await c.receive(text, NOW, AsyncMock(side_effect=check))
    return c


@pytest.mark.parametrize(
    "text,action",
    [
        ("yes but not today", "reattempt"),
        ("ok wait", "rto"),
        ("okay later", "reattempt"),
        ("correct it please", "address"),
        ("sahi kar do", "address"),
        ("ठीक करो", "address"),
        ("சரி பண்ணுங்க", "address"),
        ("is this right", "rto"),
        ("yes?", "rto"),
        ("haan bhej do", "rto"),
        ("yes send it", "rto"),
        ("yes return it", "payment-mode"),
        ("yes change it", "reattempt"),
        ("right now please", "reattempt"),
        ("yes or no", "rto"),
        ("haan nahi", "rto"),
        ("deliver it", "reattempt"),
        ("", "rto"),
    ],
)
def test_unclear_replies_are_not_consent(text, action):
    assert not agrees(text, action) and not rules.confirms(text, action)


@pytest.mark.parametrize(
    "text,action",
    [
        ("great, please go ahead", "rto"),
        ("haan ji bilkul, kar dijiye", "address"),
        ("सही है भाई, कर दीजिए", "payment-mode"),
        ("ஓகே, அப்படியே பண்ணுங்க", "reattempt"),
        ("ok return the parcel", "rto"),
    ],
)
def test_everyday_agreement(text, action):
    assert rules.confirms(text, action)


@pytest.mark.parametrize(
    "text",
    [
        "why did you never message me",
        "they never contact me before coming",
        "you don't message me on time",
        "if you don't contact me i will complain",
        "don't text me the otp, call",
        "mummy ko message mat karna",
        "agar message na karein to call karo",
        "aaj message mat karna",
        "contact nahi kiya kisi ne",
        "मैसेज नहीं मिला मुझे",
        "remove this item from my list",
        "யாரும் என்னை தொடர்பு கொள்ளவில்லை",
        "டிரைவருக்கு மெசேஜ் பண்ணாதீங்க",
    ],
)
def test_complaints_and_other_recipients_do_not_opt_out(text):
    assert not rules.requests_opt_out(text)


@pytest.mark.parametrize(
    "text",
    [
        "i told you don't message me",
        "delete my number from your records",
        "aaj se koi message mat bhejna",
        "मुझे मैसेज करना बंद कीजिए",
        "இனிமேல் மெசேஜ் அனுப்ப வேண்டாம்",
    ],
)
async def test_everyday_opt_out_wins_over_a_pending_proposal(text):
    c = await talk("return it", text)
    assert c.state == State.EXECUTING and c.action == "opt-out"


@pytest.mark.parametrize(
    "text",
    [
        "send it back and bring it tomorrow evening",
        "प्रीपेड कर दो और पार्सल लौटा दो",
        "kal subah deliver karo aur return bhi karo",
        "நாளை காலை கொண்டு வாங்க, ரிட்டர்னும் பண்ணுங்க",
    ],
)
async def test_conflicting_requests_propose_nothing(text):
    c = await talk(text)
    assert c.state == State.AWAITING_INTENT and not c.action


@pytest.mark.parametrize(
    "change,day,slot",
    [
        ("evening nahi, dopahar", "2026-12-23", "afternoon"),
        ("not evening, morning please", "2026-12-23", "morning"),
        ("not tomorrow, friday", "2026-12-25", "evening"),
        ("மாலை வேண்டாம், வெள்ளிக்கிழமை காலைல", "2026-12-25", "morning"),
        ("शाम की जगह सुबह", "2026-12-23", "morning"),
        ("not tomorrow, the 24th in the afternoon", "2026-12-24", "afternoon"),
        ("evening is busy. Friday morning please", "2026-12-25", "morning"),
    ],
)
async def test_changed_slot_needs_new_consent(change, day, slot):
    c = await talk("tomorrow evening", change)
    assert c.state == State.AWAITING_CONFIRM and c.action == "reattempt"
    assert (c.fields["date"], c.fields["slot"]) == (day, slot)
    await c.receive("ok", NOW, AsyncMock())
    assert c.state == State.EXECUTING


@pytest.mark.parametrize(
    "text", ["no wait", "abhi nahi", "रुकिए, सोचकर बताता हूँ", "வேண்டாம், பொறுங்க"]
)
async def test_hesitation_withdraws_the_proposal(text):
    c = await talk("pay online", text)
    assert c.state == State.AWAITING_INTENT and not c.action
    await c.receive("yes", NOW, AsyncMock())
    assert c.state != State.EXECUTING


async def test_dropping_an_action_keeps_the_new_request():
    c = await talk("return it", "don't return it, pay online")
    assert c.state == State.AWAITING_CONFIRM and c.action == "payment-mode"
    c = await talk("pay online", "திருப்பி அனுப்ப வேண்டாம்")
    assert c.state == State.AWAITING_INTENT and not c.action


def test_dates_resolve_without_guessing():
    today = date(2026, 12, 22)
    assert rules.schedule("2 january evening", today) == (date(2027, 1, 2), "evening")
    assert rules.schedule("friday the 25th", today)[0] == date(2026, 12, 25)
    assert rules.schedule("the 1st time you came", today) == (None, None)
    for text in ("tomorrow morning. or friday evening.", "புதன் இல்லனா வியாழன்"):
        with pytest.raises(ValueError):
            rules.schedule(text, today)


@pytest.mark.parametrize(
    "raw,line,landmark",
    [
        (
            "Address is wrong, 12 Lake View Road, behind the City Hall, Chennai 600001",
            "12 Lake View Road",
            "City Hall",
        ),
        (
            "My address: Rose Villa, 12 Lake Road, opp Park Hotel, 600001",
            "Rose Villa, 12 Lake Road",
            "Park Hotel",
        ),
        (
            "मेरा पता: फ्लैट 3, नेहरू मार्ग, स्कूल के पीछे, चेन्नई 600001",
            "फ्लैट 3, नेहरू मार्ग",
            "स्कूल",
        ),
        ("எண் 8, காந்தி தெரு, பள்ளி கிட்ட, சென்னை 600001", "எண் 8, காந்தி தெரு", "பள்ளி"),
    ],
)
def test_landmark_forms(raw, line, landmark):
    assert rules.address_parts(raw) == {
        "line1": line,
        "landmark": landmark,
        "pincode": "600001",
    }


async def test_no_idea_is_not_an_address():
    for text in ("पता नहीं", "pata nahi yaar", "you can't find a house"):
        assert (await talk(text)).action is None


def test_reviewer_packet_is_blind_and_unrated():
    baseline = json.loads((round3.ANALYST / "results-baseline.json").read_text())
    frozen = json.loads((round3.ANALYST / "manifest.json").read_text())["sha256"]
    assert baseline["sha256"] == frozen
    assert round3.fingerprint()["cases"] == frozen["cases"]
    files = [p for p in round3.PACKET.rglob("*") if p.is_file() and p.name[0] != "."]
    assert len(files) == 1 + 2 * len(round3.LANGS)
    seen = []
    for lang in round3.LANGS:
        text = (round3.PACKET / lang / "transcripts.md").read_text()
        ids = [line[3:] for line in text.splitlines() if line.startswith("## ")]
        with (round3.PACKET / lang / "ratings-template.csv").open() as f:
            header, *rows = csv.reader(f)
        assert header == round3.RATING_FIELDS
        assert rows == [[key] + [""] * (len(header) - 1) for key in ids]
        assert len(ids) == 30
        seen += ids
    assert sorted(seen) == sorted(baseline["cases"])
    leaked = (
        "outcome",
        "expect",
        "baseline",
        "model_calls",
        "AWAITING",
        *(s for s in round3.TURNS if "_" in s),
    )
    for path in files:
        assert not any(word in path.read_text() for word in leaked), path
