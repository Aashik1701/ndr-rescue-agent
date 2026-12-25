"""Changing an address: checked, shown in full, agreed to, then sent once."""

import json
from uuid import uuid4

import pytest

from tests.integration.test_chat_choices import choose, roles, say
from tests.integration.test_desk import AUTH, ROOT, desk  # noqa: F401
from tests.integration.test_eval import start

FIRST = "Flat 302, Lake Road, near SBI ATM, 560038"
SECOND = "House 9, Park Street, near Old Temple, 560001"
WRONG = {
    "en": "My address is wrong",
    "hinglish": "Mera address galat hai",
    "hi": "मेरा पता गलत है",
    "ta": "என் முகவரி தவறு",
}
CONFIRMED = "Confirmed. Thank you!"


def sent(fake):
    return [json.loads(r.content) for r in fake.requests if r.method == "POST"]


async def post(web, chat, text, case=None, submission=None):
    body = {"text": text, "submission": submission or str(uuid4())}
    if case:
        body["seen"] = case["events"][-1]["id"]
    return (await web.post(f"/api/chat/{chat}", json=body)).json()


async def test_a_yes_from_an_older_screen_confirms_nothing(desk):  # noqa: F811
    web, fake, _ = desk
    chat = (await start(web))["conversation_id"]
    old = await post(web, chat, FIRST)
    new = await post(web, chat, SECOND, old)
    assert "Park Street" in roles(new, "agent")[-1]
    # The first tab still shows Lake Road.
    case = await post(web, chat, "Yes", old)
    assert case["status"] == "AWAITING_CONFIRM" and not sent(fake)
    assert roles(case, "agent")[-1] == roles(new, "agent")[-1]
    ops = (await web.get(f"{ROOT}/{chat}", headers=AUTH)).json()
    assert not roles(ops, "confirmation") and not roles(ops, "operation")
    case = await post(web, chat, "Yes", case)
    assert case["status"] == "RESOLVED"
    assert [(b["line1"], b["pincode"]) for b in sent(fake)] == [
        ("House 9, Park Street", "560001")
    ]


async def test_an_older_screen_can_still_stop_or_say_no(desk):  # noqa: F811
    web, fake, _ = desk
    for awb, text, status in (("N", "No", "AWAITING_INTENT"), ("S", "STOP", None)):
        chat = (await start(web, awb))["conversation_id"]
        old = await post(web, chat, FIRST)
        await post(web, chat, SECOND, old)
        case = await post(web, chat, text, old)
        assert case["status"] == (status or "OPTED_OUT")
    assert sent(fake) == [{}], "only the opt-out was sent"


async def test_the_old_yes_rule_covers_every_action(desk):  # noqa: F811
    web, fake, _ = desk
    chat = (await start(web))["conversation_id"]
    address = await post(web, chat, FIRST)
    refusal = await post(web, chat, "I don't want this order", address)
    assert refusal["proposal"]["action"] == "rto"
    case = await post(web, chat, "Yes", address)
    assert case["status"] == "AWAITING_CONFIRM" and not sent(fake)
    # A page opened before this check existed sends no position. It still works.
    assert (await post(web, chat, "Yes"))["status"] == "RESOLVED"
    assert len(sent(fake)) == 1


@pytest.mark.parametrize("lang", WRONG)
async def test_correcting_the_address_on_the_card(desk, lang):  # noqa: F811
    web, fake, _ = desk
    chat = (await start(web))["conversation_id"]
    await choose(web, chat, lang)
    case = await post(web, chat, FIRST)
    case = await post(web, chat, WRONG[lang], case)
    assert (case["status"], case["language"]) == ("AWAITING_ADDRESS", lang)
    case = await post(web, chat, SECOND, case)
    assert "Park Street" in roles(case, "agent")[-1]
    assert "Lake Road" not in roles(case, "agent")[-1]
    # Only the PIN: the rest of the address stays, and it is asked again.
    case = await post(web, chat, "560002", case)
    assert case["status"] == "AWAITING_CONFIRM" and not sent(fake)
    asked = roles(case, "agent")[-1]
    assert "Park Street" in asked and asked.endswith(", 560002?")


async def test_a_bad_pin_never_reaches_a_yes(desk):  # noqa: F811
    web, fake, _ = desk
    chat = (await start(web))["conversation_id"]
    case = await post(web, chat, FIRST.replace("560038", "56003"))
    assert case["status"] == "AWAITING_PINCODE"
    case = await post(web, chat, "Yes", case)
    assert case["status"] != "AWAITING_CONFIRM" and not sent(fake)
    for pin in ("999999", "999999"):
        case = await post(web, chat, pin, case)
    assert case["status"] == "HANDOFF" and not sent(fake)


async def test_the_tms_can_refuse_an_agreed_address(desk):  # noqa: F811
    web, fake, _ = desk
    chat = (await start(web))["conversation_id"]
    case = await post(web, chat, FIRST)
    fake.faults.append(422)
    case = await post(web, chat, "Yes", case)
    assert case["status"] == "AWAITING_PINCODE" and not fake.applied
    assert CONFIRMED not in roles(case, "agent")
    case = await post(web, chat, "560001", case)
    assert "Lake Road" in roles(case, "agent")[-1]
    assert (await post(web, chat, "Yes", case))["status"] == "RESOLVED"
    assert len(fake.applied) == 1


@pytest.mark.parametrize("fault", ["lost", "malformed", "wrong", "timeout"])
async def test_success_needs_the_new_address_back(desk, fault):  # noqa: F811
    web, fake, _ = desk
    chat = (await start(web))["conversation_id"]
    case = await post(web, chat, FIRST)
    fake.faults.extend([fault] * 20)
    submission = str(uuid4())
    case = await post(web, chat, "Yes", case, submission)
    assert CONFIRMED not in roles(case, "agent"), "nothing proves it yet"
    assert case["status"] in ("EXECUTING", "HANDOFF")
    fake.faults.clear()
    # The same tap again adds no message and no second change.
    again = await post(web, chat, "Yes", case, submission)
    assert roles(again, "customer") == roles(case, "customer")
    assert len(fake.applied) <= 1


async def test_position_limits(desk):  # noqa: F811
    web, _, _ = desk
    chat = (await start(web))["conversation_id"]
    for seen in (-1, 2**63, "x"):
        res = await web.post(f"/api/chat/{chat}", json={"text": "hi", "seen": seen})
        assert res.status_code == 422
    assert not roles((await web.get(f"/api/chat/{chat}")).json(), "customer")
    await say(web, chat, "hi")
