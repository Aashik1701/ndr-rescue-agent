import pytest
from pydantic import ValidationError

from app.config.brands import BRANDS, Policy, load
from tests.integration.test_eval import send, start

LIMITED = Policy(tone="friendly", allowed_actions=["rto"], languages=["en"])


def test_config(tmp_path):
    path = tmp_path / "brands.yaml"
    defaults = (
        "defaults: {tone: neutral, languages: [ta], allowed_actions: [address]}\n"
    )
    path.write_text(defaults + "brands: {Example: {tone: friendly}}")
    default, policies = load(path)
    assert policies["Example"].allowed_actions == default.allowed_actions
    assert policies["Example"].language("hi") == "ta"
    assert policies["Example"].tone == "friendly"
    for invalid in ("languages: []", "allowed_actions: [refund]", "actions: []"):
        path.write_text(defaults + "brands: {Example: {" + invalid + "}}")
        with pytest.raises(ValidationError):
            load(path)


async def test_restricted_offers_and_stop(api, monkeypatch):
    web, fake, restart = api
    monkeypatch.setitem(BRANDS, "Example", LIMITED)
    opened = await start(web)
    chat = opened["conversation_id"]
    menu = "Available options: Return the order to the sender"
    assert opened["messages"][0]["text"].endswith("Hello! " + menu)
    restart()
    for text in ("kal shaam", "update address", "pay online", "yes"):
        assert await send(web, chat, text) == [menu]
    assert (await send(web, chat, "refund"))[0].endswith(menu)
    assert not fake.applied
    await send(web, chat, "STOP")
    assert fake.requests[-1].url.path.endswith("/opt-out")


async def test_changed_policy_blocks_confirmation(api, monkeypatch):
    web, fake, restart = api
    chat = (await start(web))["conversation_id"]
    assert "confirm" in (await send(web, chat, "tomorrow evening"))[0]
    monkeypatch.setitem(BRANDS, "Example", LIMITED)
    restart()
    assert "Return" in (await send(web, chat, "yes"))[0]
    assert not fake.applied


async def test_pending_retry_rechecks_policy(api, engine, monkeypatch):
    from sqlalchemy import func, select

    from app.main import app
    from app.services.outbox import table

    web, fake, restart = api
    chat = (await start(web))["conversation_id"]
    await send(web, chat, "tomorrow evening")
    fake.faults.extend([500] * 4)
    await send(web, chat, "yes")
    async with engine.begin() as conn:
        assert await conn.scalar(select(table.c.status)) == "pending"
        await conn.execute(table.update().values(due=func.now()))
    monkeypatch.setitem(BRANDS, "Example", LIMITED)
    restart()
    requests = len(fake.requests)
    await app.state.conversations.outbox.drain()
    assert len(fake.requests) == requests
    async with engine.connect() as conn:
        assert await conn.scalar(select(table.c.error)) == "BRAND_ACTION_DISABLED"
