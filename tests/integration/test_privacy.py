"""Personal details stay off the desk until a lead asks, and asking is recorded."""

import json
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.main import app
from app.services.conversations import chats, events
from app.services.privacy import HIDDEN
from tests.fake_tms import event
from tests.integration.test_eval import send, start
from tests.integration.test_operations import (  # noqa: F401
    ROOT,
    act,
    auth,
    ops,
    queue,
)

AWB = "DLVTEST101998"
STREET = "Flat 302, Lake Road, near SBI ATM, 560038"
PHONE = "98765 43210"
SECRETS = ("Lake Road", "SBI ATM", "560038", PHONE, AWB, "NDR" + AWB)
STAFF = ("vik", "asha", "lee")


async def case(web, chat):
    async with app.state.conversations.engine.connect() as conn:
        ref = await conn.scalar(select(chats.c.ref).where(chats.c.id == chat))
    return f"{ROOT}/{ref}"


# A case that is not about the address, where only the details themselves are hidden.
AWAY = {"brand": "Example", "reason_code": "CUSTOMER_NOT_REACHABLE"}


async def told(web, fake):
    fake.ndrs[AWB] = {**event(AWB), **AWAY}
    chat = (await start(web, AWB))["conversation_id"]
    await send(web, chat, "Tomorrow evening please, call " + PHONE)
    (card,) = await send(web, chat, "My address is " + STREET)
    assert "Lake Road" in card
    return chat, await case(web, chat)


async def test_no_desk_response_holds_personal_details(ops):  # noqa: F811
    web, fake, _ = ops
    chat, path = await told(web, fake)
    # A failed write puts the case on the queue as well.
    fake.faults.extend([500] * 20)
    await send(web, chat, "yes")
    for who in STAFF:
        for url in (ROOT, path, "/api/ops/queue", "/api/ops/pilot"):
            page = await web.get(url, headers=auth(who))
            assert page.is_success
            found = [s for s in (*SECRETS, chat) if s in page.text]
            assert not found, (who, url)
    seen = (await web.get(path, headers=auth("asha"))).json()
    assert seen["awb"] == "••••1998"
    texts = [e["text"] for e in seen["events"]]
    assert "Tomorrow evening please, call ••••10" in texts and HIDDEN in texts
    assert "yes" in texts, "what the customer agreed to stays readable"
    assert any(t.endswith(f"Update address · {HIDDEN}?") for t in texts)
    assert (await queue(web))["items"][0]["awb"] == "••••1998"
    # The customer still sees their own words.
    assert STREET in (await web.get("/api/chat/" + chat)).text


async def test_a_lead_can_show_one_case_and_it_is_recorded(ops, engine):  # noqa: F811
    web, fake, _ = ops
    chat, path = await told(web, fake)
    before = (await web.get(path, headers=auth("lee"))).json()
    for header in ({}, auth("vik"), auth("asha")):
        res = await web.post(path + "/reveal", headers=header)
        assert res.status_code == (403 if header else 401)
        assert not [s for s in SECRETS if s in res.text]
    async with engine.connect() as conn:
        tried = select(events.c.id).where(events.c.role == "reveal")
        assert not (await conn.execute(tried)).all()

    calls = len(fake.requests)
    shown = await web.post(path + "/reveal", headers=auth("lee"))
    assert shown.is_success and shown.headers["Cache-Control"] == "no-store"
    full = shown.json()
    assert (full["id"], full["awb"]) == (chat, AWB)
    text = json.dumps(full, ensure_ascii=False)
    assert "My address is " + STREET in text and PHONE in text
    assert "sealed" not in text and len(fake.requests) == calls

    # Everybody can see who looked. The next normal read is hidden again.
    after = (await web.get(path, headers=auth("vik"))).json()
    assert not [s for s in SECRETS if s in json.dumps(after, ensure_ascii=False)]
    (record,) = [e for e in after["events"] if e["role"] == "reveal"]
    assert record["actor"] == "lee"
    # Looking is not work on the case.
    for key in ("updated", "status", "owner"):
        assert after[key] == before[key]
    missing = await web.post(f"{ROOT}/{uuid4()}/reveal", headers=auth("lee"))
    assert missing.status_code == 404


async def test_nothing_is_shown_if_it_cannot_be_recorded(ops, monkeypatch):  # noqa: F811
    web, fake, _ = ops
    _, path = await told(web, fake)

    async def broken(*a, **k):
        raise RuntimeError("no record")

    monkeypatch.setattr(app.state.conversations, "record", broken)
    with pytest.raises(RuntimeError):
        await web.post(path + "/reveal", headers=auth("lee"))


async def test_another_company_cannot_show_a_case(ops):  # noqa: F811
    web, _, _ = ops
    other = (await start(web, key="other"))["conversation_id"]
    res = await web.post(await case(web, other) + "/reveal", headers=auth("lee"))
    assert res.status_code == 404


async def test_search_does_not_help_to_guess_the_number(ops):  # noqa: F811
    web, fake, _ = ops
    await told(web, fake)

    async def count(q):
        page = await web.get(ROOT, params={"q": q}, headers=auth("vik"))
        return page.json()["count"]

    for q in (AWB, AWB.lower(), "1998", "Exam"):
        assert await count(q) == 1, q
    for q in ("01998", "998", "DLVTEST", "101998", "%", "_998"):
        assert await count(q) == 0, q


async def test_a_reply_is_recognised_even_when_it_is_hidden(ops):  # noqa: F811
    web, fake, _ = ops
    chat, path = await told(web, fake)
    await act(web, "asha", chat, "take")
    submission = str(uuid4())
    body = {"action": "reply", "text": "So it is " + STREET, "submission": submission}
    res = await web.post(path, headers=auth("asha"), json=body)
    (mine,) = [e for e in res.json()["events"] if e["role"] == "desk"]
    assert (mine["text"], mine["submission"]) == (HIDDEN, submission)


async def test_a_short_number_does_not_eat_ordinary_words(ops):  # noqa: F811
    web, fake, _ = ops
    fake.ndrs["A"] = {**event("A"), **AWAY}
    chat = (await start(web, "A"))["conversation_id"]
    await send(web, chat, "Can I pay later, or order A?")
    seen = (await web.get(await case(web, chat), headers=auth("vik"))).json()
    assert "Can I pay later, or order ••••?" in [e["text"] for e in seen["events"]]


async def test_unclear_words_are_hidden_while_we_want_an_address(ops):  # noqa: F811
    web, _, _ = ops
    chat = (await start(web, "A"))["conversation_id"]
    await send(web, chat, "Behind the old mill, ask for Raju")
    seen = (await web.get(await case(web, chat), headers=auth("vik"))).json()
    assert "Raju" not in json.dumps(seen)


async def test_the_answer_to_an_action_is_hidden_too(ops):  # noqa: F811
    web, fake, _ = ops
    chat, _ = await told(web, fake)
    for action, text in (("take", None), ("reply", "We will call " + PHONE)):
        done = await act(web, "asha", chat, action, text)
        assert done.is_success, done.text
        assert not [s for s in (*SECRETS, chat) if s in done.text], action
    assert "We will call ••••10" in [e["text"] for e in done.json()["events"]]
