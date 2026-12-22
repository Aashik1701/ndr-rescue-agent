import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import create_async_engine

from app.db.outbox import OutboxRow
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
            await conn.execute(delete(OutboxRow))
        yield db
    finally:
        await db.dispose()
