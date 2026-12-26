"""Every figure must trace back to stored events, and say so when it cannot."""

import json
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select, update

from app.agent.machine import IST
from app.main import app
from app.services.conversations import chats, events
from tests.fake_tms import event
from tests.integration.test_eval import send, start
from tests.integration.test_operations import (  # noqa: F401
    act,
    auth,
    named,
    ops,
    queue,
)


async def report(web, **params):
    res = await web.get("/api/ops/pilot", params=params, headers=auth("vik"))
    assert res.is_success
    return res.json()


async def summary(web, **params):
    return (await report(web, **params))["summary"]


async def arrive(web, fake, awb, *, at=None):
    """One failed delivery from its own customer, received at a chosen time."""
    row = event(awb)
    row["customer"]["phone"] = f"90000{len(fake.ndrs):05d}"
    fake.ndrs[awb] = row
    # The request limit is tested elsewhere. Here it would only add waiting.
    app.state.conversations.tms.buckets.clear()
    chat = (await start(web, awb))["conversation_id"]
    if at:
        async with app.state.conversations.engine.begin() as conn:
            await conn.execute(
                update(chats).where(chats.c.id == chat).values(received=at)
            )
    return chat


async def set_case(chat, **values):
    async with app.state.conversations.engine.begin() as conn:
        await conn.execute(update(chats).where(chats.c.id == chat).values(**values))


async def book(web, chat):
    await send(web, chat, "tomorrow evening")
    assert await send(web, chat, "yes")


async def test_an_empty_desk_claims_nothing(ops):  # noqa: F811
    web, _, _ = ops
    found = await report(web)
    assert found["shipments"] == 0 and found["first"] is None
    assert found["summary"]["median_seconds"] is None
    counts = {k: v for k, v in found["summary"].items() if type(v) is int}
    assert not any(counts.values())
    assert all(m["value"] is None for m in found["measures"])
    assert found["cost"]["model_inr_per_delivered"] is None


async def test_silence_is_not_a_handoff(ops):  # noqa: F811
    web, fake, _ = ops
    quiet = await arrive(web, fake, "QUIET")
    helped = await arrive(web, fake, "HELPED")
    await send(web, helped, "I want to talk to a person")
    svc = app.state.conversations
    for _ in range(2):
        later = svc.clock() + svc.interval
        svc.clock = lambda later=later: later
        await app.state.intake.tick()
    # Nobody opened the greeting, so this customer has not ignored it.
    s = await summary(web)
    assert (s["uncontacted"], s["silent"], s["person"]) == (1, 0, 1)
    await set_case(quiet, chat_delivered_at=svc.clock())
    s = await summary(web)
    assert (s["uncontacted"], s["silent"], s["person"]) == (0, 1, 1)
    waiting = (await queue(web))["handoffs"]
    assert waiting["waiting"] == 1
    listing = (await web.get("/api/ops/conversations", headers=auth("vik"))).json()
    assert listing["metrics"]["handoffs"] == 1

    # An older case still holds the time it went quiet. It must not count either.
    await set_case(quiet, handoff=svc.clock() - timedelta(days=1))
    assert (await summary(web))["person"] == 1
    assert (await queue(web))["handoffs"]["waiting"] == 1
    # Coming back is not a handoff. Asking for a person is, from that moment.
    await send(web, quiet, "hello")
    s = await summary(web)
    assert (s["silent"], s["person"]) == (0, 1)
    await send(web, quiet, "I want to talk to a person")
    s = await summary(web)
    assert (s["silent"], s["person"]) == (0, 2)
    async with svc.engine.connect() as conn:
        since = await conn.scalar(select(chats.c.handoff).where(chats.c.id == quiet))
    assert since == svc.clock()


async def test_silence_and_contact_never_contradict(ops):  # noqa: F811
    """No customer can ignore a greeting that never reached them, on any screen."""
    web, fake, _ = ops
    svc = app.state.conversations
    ids = {
        awb: await arrive(web, fake, awb)
        for awb in ("UNSEEN", "OPENED", "WROTE", "TAKEN", "LEFT")
    }
    for _ in range(2):
        later = svc.clock() + svc.interval
        svc.clock = lambda later=later: later
        await app.state.intake.tick()
    await arrive(web, fake, "FRESH")
    await set_case(ids["OPENED"], chat_delivered_at=svc.clock())
    # A message proves contact even where no browser receipt exists.
    await send(web, ids["WROTE"], "hello")
    assert (await act(web, "asha", ids["TAKEN"], "take")).is_success
    await send(web, ids["LEFT"], "STOP")

    async def listing(**params):
        res = await web.get(
            "/api/ops/conversations", params=params, headers=auth("vik")
        )
        return res.json()

    s = await summary(web)
    assert (s["reached"], s["uncontacted"], s["silent"]) == (3, 2, 1)
    assert s["silent"] <= s["reached"]
    assert s["reached"] + s["uncontacted"] <= (await report(web))["shipments"]
    everything = await listing()
    assert everything["views"]["uncontacted"] == s["uncontacted"]
    assert everything["views"]["silent"] == s["silent"]
    stages = {i["awb"]: i["stage"] for i in await named(everything["items"])}
    assert stages == {
        "UNSEEN": "NOT_CONTACTED",
        "FRESH": "NOT_CONTACTED",
        "OPENED": "NO_REPLY",
        "WROTE": "AWAITING_INTENT",
        "TAKEN": "HUMAN",
        "LEFT": "OPTED_OUT",
    }
    # Each filter holds exactly the cases with that badge.
    for stage in {*stages.values(), "HANDOFF"}:
        found = await listing(status=stage)
        assert {i["awb"] for i in await named(found["items"])} == {
            awb for awb, shown in stages.items() if shown == stage
        }
    # "Needs help" is only for customers who are waiting for a person.
    await send(web, ids["OPENED"], "I want to talk to a person")
    helped = await listing(status="HANDOFF")
    urgent = await listing(view="attention")
    assert [i["awb"] for i in await named(helped["items"])] == ["OPENED"]
    assert [i["awb"] for i in await named(urgent["items"])] == ["OPENED"]
    for item in await named(everything["items"]):
        path = "/api/ops/conversations/" + item["ref"]
        detail = (await web.get(path, headers=auth("vik"))).json()
        if item["awb"] != "OPENED":
            assert detail["stage"] == item["stage"]
    # The customer's own screen never learns any of this.
    assert "stage" not in (await web.get("/api/chat/" + ids["UNSEEN"])).json()


async def test_a_repeat_failure_counts_contact_once(ops):  # noqa: F811
    web, fake, _ = ops
    first = await arrive(web, fake, "AGAIN")
    async with app.state.conversations.engine.begin() as conn:
        row = dict(
            (await conn.execute(select(chats).where(chats.c.id == first)))
            .mappings()
            .one()
        )
        for key in ("id", "ref", "opening_id", "ndr"):
            row.pop(key)
        await conn.execute(chats.insert().values(**row, id=uuid4(), ndr="SECOND"))
    s = await summary(web)
    assert (s["reached"], s["uncontacted"]) == (0, 1)
    await set_case(first, chat_delivered_at=app.state.conversations.clock())
    s = await summary(web)
    assert (s["reached"], s["uncontacted"]) == (1, 0)


async def test_a_silent_case_that_a_person_took_counts_as_one(ops):  # noqa: F811
    web, fake, _ = ops
    chat = await arrive(web, fake, "TAKEN")
    svc = app.state.conversations
    for _ in range(2):
        later = svc.clock() + svc.interval
        svc.clock = lambda later=later: later
        await app.state.intake.tick()
    assert (await act(web, "asha", chat, "take")).is_success
    s = await summary(web)
    assert (s["silent"], s["person"]) == (0, 1)


async def test_figures_match_the_events(ops):  # noqa: F811
    web, fake, _ = ops
    for awb, words in (
        ("SLOT", "tomorrow evening"),
        ("HOME", "Flat 4B, Hill Road, Mumbai 600001"),
        ("BACK", "return it"),
        ("PAID", "pay online"),
    ):
        chat = await arrive(web, fake, awb)
        await send(web, chat, words)
        await send(web, chat, "yes")
    await send(web, await arrive(web, fake, "ASKED"), "tomorrow evening")
    await send(web, await arrive(web, fake, "STOP"), "STOP")
    s = await summary(web)
    kinds = [s[k] for k in ("booked", "address", "sent_back", "prepaid")]
    assert kinds == [1, 1, 1, 1] and s["resolved"] == sum(kinds)
    assert s["stopped"] == 1 and s["delivered"] == 0
    async with app.state.conversations.engine.connect() as conn:
        agreed = await conn.scalar(
            select(func.count()).where(events.c.role == "confirmation")
        )
    # An offer nobody agreed to is in no figure.
    assert agreed == s["resolved"] == 4


async def test_a_repeat_failure_is_the_same_parcel(ops):  # noqa: F811
    web, fake, _ = ops
    first = await arrive(web, fake, "TWICE")
    await book(web, first)
    async with app.state.conversations.engine.begin() as conn:
        row = dict(
            (await conn.execute(select(chats).where(chats.c.id == first)))
            .mappings()
            .one()
        )
        for key in ("id", "ref", "opening_id", "ndr"):
            row.pop(key)
        await conn.execute(chats.insert().values(**row, id=uuid4(), ndr="SECOND"))
    found = await report(web)
    assert found["shipments"] == 1
    assert found["summary"]["booked"] == found["summary"]["resolved"] == 1


async def test_a_delivery_counts_only_once_it_is_due(ops):  # noqa: F811
    web, fake, _ = ops
    svc = app.state.conversations
    now = svc.clock()
    svc.clock = lambda: now
    for awb in ("EARLY", "LATE"):
        await book(web, await arrive(web, fake, awb))
    async with svc.engine.begin() as conn:
        await conn.execute(
            update(chats).where(chats.c.awb == "EARLY").values(delivered=now)
        )
    s = await summary(web)
    assert (s["delivered"], s["mature"], s["mature_delivered"]) == (1, 0, 0)
    now += timedelta(days=7)
    s = await summary(web)
    assert (s["delivered"], s["mature"], s["mature_delivered"]) == (1, 2, 1)


async def test_missing_times_are_unknown_not_zero(ops):  # noqa: F811
    web, fake, _ = ops
    chat = await arrive(web, fake, "UNDATED")
    await book(web, chat)
    await set_case(chat, attempted_at=None)
    found = await report(web)
    assert found["summary"]["resolved"] == 1 and found["summary"]["timed"] == 0
    assert found["summary"]["median_seconds"] is None
    timing = next(m for m in found["measures"] if m["name"].startswith("Median"))
    assert timing["value"] is None and timing["unknown"] == 1


async def test_a_day_ends_at_midnight_in_india(ops):  # noqa: F811
    web, fake, _ = ops
    midnight = datetime(2026, 12, 22, tzinfo=IST)
    for awb, moment in (
        ("BEFORE", midnight - timedelta(seconds=1)),
        ("AT", midnight),
        # Still 22 December in India, and already past midnight in UTC.
        ("EVENING", midnight + timedelta(hours=23)),
        ("AFTER", midnight + timedelta(days=1)),
    ):
        await arrive(web, fake, awb, at=moment)
    day = {
        "start": midnight.isoformat(),
        "end": (midnight + timedelta(days=1)).isoformat(),
    }
    found = await report(web, **day)
    assert found["shipments"] == 2
    assert datetime.fromisoformat(found["first"]) == midnight
    assert (await report(web, start=day["end"]))["shipments"] == 1
    assert (await report(web, end=day["start"]))["shipments"] == 1
    assert (await report(web))["shipments"] == 4
    # A time without a zone is refused rather than guessed.
    res = await web.get(
        "/api/ops/pilot", params={"start": "2026-12-22T00:00:00"}, headers=auth("vik")
    )
    assert res.status_code == 422


async def test_totals_hold_nothing_personal_or_foreign(ops):  # noqa: F811
    web, fake, _ = ops
    chat = await arrive(web, fake, "PRIVATE")
    await send(web, chat, "Flat 4B, Hidden Street, Mumbai 600001")
    other = (await start(web, "THEIRS", key="other"))["conversation_id"]
    found = await report(web)
    text = json.dumps(found)
    assert found["shipments"] == 1
    for private in ("PRIVATE", "Hidden", "600001", "90000", chat, other):
        assert private not in text


@pytest.mark.parametrize("model", [None, object()])
async def test_no_model_is_said_plainly(ops, model):  # noqa: F811
    web, fake, _ = ops
    await arrive(web, fake, "COST")
    app.state.conversations.model = model
    assert (await summary(web))["model"] is (model is not None)
