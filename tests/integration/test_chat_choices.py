"""What the customer's screen may offer, and choosing a language."""

import json
from uuid import uuid4

import pytest

from app.config import brands
from tests.integration.test_desk import AUTH, ROOT, desk  # noqa: F401
from tests.integration.test_eval import start


async def say(web, chat, text):
    body = {"text": text, "submission": str(uuid4())}
    return (await web.post(f"/api/chat/{chat}", json=body)).json()


async def choose(web, chat, lang):
    return await web.post(f"/api/chat/{chat}/language", json={"language": lang})


def roles(case, role):
    return [e["text"] for e in case["events"] if e["role"] == role]


async def test_language_is_not_a_reply_and_changes_nothing(desk):  # noqa: F811
    web, fake, _ = desk
    chat = (await start(web))["conversation_id"]
    before = (await web.get(f"/api/chat/{chat}")).json()
    assert before["languages"] == ["en", "hi", "hinglish", "ta"]
    case = (await choose(web, chat, "ta")).json()
    assert case["language"] == "ta"
    assert case["status"] == before["status"]
    assert len(roles(case, "agent")) == len(roles(before, "agent")) + 1
    assert not roles(case, "customer")
    assert (await web.get(f"{ROOT}/{chat}", headers=AUTH)).json()["replied_at"] is None
    again = (await choose(web, chat, "ta")).json()
    assert len(again["events"]) == len(case["events"])
    assert not fake.applied


async def test_language_repeats_the_open_proposal(desk):  # noqa: F811
    web, fake, _ = desk
    chat = (await start(web))["conversation_id"]
    option = (await say(web, chat, "another day"))["options"][-1]
    case = await say(web, chat, f"{option['date']} evening")
    assert case["proposal"] == {
        "action": "reattempt",
        "date": option["date"],
        "slot": "evening",
    }
    case = (await choose(web, chat, "hi")).json()
    assert case["status"] == "AWAITING_CONFIRM"
    assert option["text"] not in roles(case, "agent")[-1]
    assert case["options"][-1]["text"] in roles(case, "agent")[-1]
    assert case["options"][-1]["slots"][-1] == {"id": "evening", "text": "शाम"}
    assert not fake.applied
    await say(web, chat, "हाँ")
    ops = (await web.get(f"{ROOT}/{chat}", headers=AUTH)).json()
    assert roles(ops, "confirmation") == [
        f"Customer confirmed reattempt · {option['date']} · evening"
    ]


async def test_language_after_stop_or_takeover_sends_nothing(desk):  # noqa: F811
    web, _, _ = desk
    chat = (await start(web))["conversation_id"]
    await web.post(f"{ROOT}/{chat}", headers=AUTH, json={"action": "take"})
    before = (await web.get(f"/api/chat/{chat}")).json()
    case = (await choose(web, chat, "ta")).json()
    assert roles(case, "agent") == roles(before, "agent")
    stopped = await say(web, chat, "STOP")
    case = (await choose(web, chat, "hi")).json()
    assert case["status"] == "OPTED_OUT"
    assert len(case["events"]) == len(stopped["events"])


async def test_language_limits(desk, monkeypatch):  # noqa: F811
    web, _, _ = desk
    chat = (await start(web))["conversation_id"]
    assert (await choose(web, chat, "fr")).status_code == 422
    assert (await choose(web, uuid4(), "hi")).status_code == 404
    only = brands.DEFAULT.model_copy(update={"languages": ("en", "hi")})
    monkeypatch.setitem(brands.BRANDS, "Example", only)
    case = (await choose(web, chat, "ta")).json()
    assert case["languages"] == ["en", "hi"]
    assert case["language"] != "ta"


async def test_the_screen_gets_no_address_and_the_desk_gets_no_choices(desk):  # noqa: F811
    web, _, _ = desk
    chat = (await start(web))["conversation_id"]
    text = "Flat 302, Lake Road, near SBI ATM, 560038"
    case = await say(web, chat, text)
    assert case["proposal"] == {"action": "address", "date": None, "slot": None}
    assert "Lake Road" not in json.dumps(
        {k: v for k, v in case.items() if k != "events"}
    )
    ops = (await web.get(f"{ROOT}/{chat}", headers=AUTH)).json()
    assert not {"sealed", "proposal", "options", "languages", "can"} & set(ops)
    assert not {"sealed"} & set(case)


@pytest.mark.parametrize("lang", ["en", "hi", "hinglish", "ta"])
async def test_every_offered_slot_is_understood(desk, lang):  # noqa: F811
    web, fake, _ = desk
    chat = (await start(web))["conversation_id"]
    await say(web, chat, "another day")
    case = (await choose(web, chat, lang)).json()
    day = case["options"][-1]
    for slot in day["slots"]:
        case = await say(web, chat, f"{day['text']} {slot['text']}")
        assert case["proposal"]["date"] == day["date"]
        assert case["proposal"]["slot"] == slot["id"]
        assert case["language"] == lang
    assert not fake.applied
