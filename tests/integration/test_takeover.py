"""An old screen must never move, end or repeat somebody's takeover."""

import asyncio

import pytest

from app.main import app
from tests.integration.test_eval import send, start
from tests.integration.test_operations import ROOT, auth, ops  # noqa: F401


async def press(web, who, chat, action, holder, **extra):
    """One click, with the holder that person had on screen."""
    return await web.post(
        f"{ROOT}/{chat}",
        headers=auth(who),
        json={"action": action, "holder": holder, **extra},
    )


async def case(web, chat):
    return (await web.get(f"{ROOT}/{chat}", headers=auth("lee"))).json()


def trail(found):
    return [
        (e["role"], e["actor"])
        for e in found["events"]
        if e["role"] in ("takeover", "release", "desk")
    ]


async def test_a_lead_only_moves_the_case_they_saw(ops):  # noqa: F811
    web, fake, _ = ops
    chat = (await start(web))["conversation_id"]
    assert (await press(web, "asha", chat, "take", None)).is_success
    # The lead's screen still says that nobody has it, or that ben has it.
    for seen in (None, "ben"):
        res = await press(web, "lee", chat, "take", seen)
        assert res.status_code == 409 and "asha has it now" in res.json()["detail"]
    assert (await case(web, chat))["owner"] == "asha"
    assert (await press(web, "lee", chat, "take", "asha")).json()["owner"] == "lee"
    # The first owner's screen is old now. Nothing they press may land.
    for action, extra in (("reply", {"text": "Hi"}), ("release", {}), ("take", {})):
        res = await press(web, "asha", chat, action, "asha", **extra)
        assert res.status_code == 409 and "lee" in res.json()["detail"]
    assert trail(await case(web, chat)) == [("takeover", "asha"), ("takeover", "lee")]
    assert not fake.applied


async def test_a_lead_with_an_old_screen_cannot_end_a_takeover(ops):  # noqa: F811
    web, _, _ = ops
    chat = (await start(web))["conversation_id"]
    await press(web, "lee", chat, "take", None)
    await press(web, "lee", chat, "release", "lee")
    await press(web, "asha", chat, "take", None)
    # Lee's other tab still says that lee has it.
    res = await press(web, "lee", chat, "release", "lee")
    assert res.status_code == 409 and "asha has it now" in res.json()["detail"]
    assert (await case(web, chat))["status"] == "HUMAN"


async def test_a_lead_pressing_three_times_moves_it_once(ops):  # noqa: F811
    web, _, _ = ops
    chat = (await start(web))["conversation_id"]
    await press(web, "asha", chat, "take", None)
    results = await asyncio.gather(
        *(press(web, "lee", chat, "take", "asha") for _ in range(3))
    )
    assert sorted(r.status_code for r in results) == [200, 409, 409]
    lost = next(r for r in results if not r.is_success)
    assert lost.json()["detail"] == "You already have this conversation."
    assert trail(await case(web, chat)) == [("takeover", "asha"), ("takeover", "lee")]


async def test_pressing_again_after_a_lost_answer_changes_nothing(ops):  # noqa: F811
    web, _, _ = ops
    chat = (await start(web))["conversation_id"]
    await press(web, "asha", chat, "take", None)
    assert (await press(web, "asha", chat, "take", None)).status_code == 409
    reply = {
        "text": "Which gate?",
        "submission": "11111111-1111-4111-8111-111111111111",
    }
    for _ in range(2):
        assert (await press(web, "asha", chat, "reply", "asha", **reply)).is_success
    await press(web, "asha", chat, "release", "asha")
    res = await press(web, "asha", chat, "release", "asha")
    assert res.status_code == 409 and "Nobody" in res.json()["detail"]
    found = await case(web, chat)
    assert [role for role, _ in trail(found)] == ["takeover", "desk", "release"]
    assert found["status"] == "AWAITING_INTENT" and found["owner"] is None


@pytest.mark.parametrize("holder", [None, "asha", "vik"])
async def test_a_viewer_is_refused_whatever_the_screen_said(ops, holder):  # noqa: F811
    web, _, _ = ops
    chat = (await start(web))["conversation_id"]
    for action in ("take", "release", "reply"):
        res = await press(web, "vik", chat, action, holder, text="Hi")
        assert res.status_code == 403
    assert trail(await case(web, chat)) == []


async def test_taking_over_drops_an_unconfirmed_change(ops):  # noqa: F811
    web, fake, _ = ops
    chat = (await start(web))["conversation_id"]
    await send(web, chat, "tomorrow evening")
    await press(web, "asha", chat, "take", None)
    await web.post("/api/chat/" + chat, json={"text": "yes"})
    await press(web, "asha", chat, "release", "asha")
    await web.post("/api/chat/" + chat, json={"text": "yes"})
    assert not fake.applied, "the desk said that this change is dropped"


async def test_stop_beats_a_takeover(ops):  # noqa: F811
    web, _, _ = ops
    chat = (await start(web))["conversation_id"]
    await press(web, "asha", chat, "take", None)
    await web.post("/api/chat/" + chat, json={"text": "STOP"})
    for who, action in (("asha", "reply"), ("asha", "release"), ("lee", "take")):
        res = await press(web, who, chat, action, "asha", text="Hi")
        assert res.status_code == 409
    svc = app.state.conversations
    assert svc and (await case(web, chat))["status"] == "OPTED_OUT"
