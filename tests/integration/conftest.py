"""Disposable PostgreSQL on a random loopback port. Never reuse the app database."""

import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import create_async_engine

from app.db.outbox import OutboxRow


def docker(*args: str) -> str:
    return subprocess.check_output(["docker", *args], text=True).strip()


@pytest.fixture(scope="session")
def postgres():
    password = secrets.token_hex(20)
    container = docker(
        "run",
        "--pull=never",
        "--rm",
        "-d",
        "-p",
        "127.0.0.1::5432",
        "-e",
        "POSTGRES_PASSWORD=" + password,
        "postgres:16-alpine",
    )
    try:
        for _ in range(100):
            if (
                subprocess.run(
                    [
                        "docker",
                        "exec",
                        container,
                        "pg_isready",
                        "-q",
                        "-h",
                        "127.0.0.1",
                        "-U",
                        "postgres",
                    ],
                    check=False,
                ).returncode
                == 0
            ):
                break
            time.sleep(0.2)
        else:
            pytest.fail("PostgreSQL did not start")
        addr = docker("port", container, "5432/tcp")
        url = f"postgresql+asyncpg://postgres:{password}@{addr}/postgres"

        def migrate(*args):
            subprocess.run(
                [sys.executable, "-m", "alembic", *args],
                env={**os.environ, "DATABASE_URL": url},
                cwd=Path(__file__).resolve().parents[2],
                check=True,
            )

        migrate("upgrade", "head")
        migrate("check")
        migrate("downgrade", "base")
        migrate("upgrade", "head")
        yield url
    finally:
        docker("stop", "-t", "1", container)


@pytest.fixture
async def engine(postgres):
    db = create_async_engine(postgres, hide_parameters=True)
    try:
        async with db.begin() as conn:
            await conn.execute(delete(OutboxRow))
        yield db
    finally:
        await db.dispose()
