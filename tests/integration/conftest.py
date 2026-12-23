from datetime import datetime

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import create_async_engine

from app.agent.machine import IST
from app.db.conversations import KeyCheck
from app.db.outbox import OutboxRow
from app.main import app
from app.services.conversations import Conversations, chats, events, stops
from app.services.outbox import Outbox
from app.tms.client import TmsClient
from tests.fake_tms import FakeTms
from tests.postgres import temporary_postgres


@pytest.fixture(scope="session")
def postgres():
    with temporary_postgres() as url:
        yield url


@pytest.fixture
async def engine(postgres):
    db = create_async_engine(postgres, hide_parameters=True)
    try:
        async with db.begin() as conn:
            # Each test brings its own key, so start without data from another one.
            for table in (OutboxRow, events, chats, stops, KeyCheck):
                await conn.execute(delete(table))
        yield db
    finally:
        await db.dispose()


@pytest.fixture
async def api(monkeypatch, engine):
    monkeypatch.setenv("EVAL_HOOKS", "true")
    async with engine.begin() as conn:
        for table in (events, chats, stops):
            await conn.execute(delete(table))
    fake = FakeTms()
    secret = Fernet.generate_key().decode()
    fixed = datetime(2026, 12, 22, 10, tzinfo=IST)
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http:

        def restart():
            client = TmsClient(http)
            app.state.conversations = Conversations(
                Outbox(engine, client, secret), secret, lambda: fixed
            )

        restart()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as web:
            yield web, fake, restart
