"""Create the restricted login the app uses after migrations have run."""

import asyncio
import os

from sqlalchemy import text

from app.db.session import create_engine

ROLE = "rescue_app"
# Events cannot be edited and opt-outs cannot be removed with this login.
GRANTS = {
    "conversations": "SELECT, INSERT, UPDATE",
    "conversation_events": "SELECT, INSERT, DELETE",
    "tms_outbox": "SELECT, INSERT, UPDATE",
    "suppressions": "SELECT, INSERT",
    "key_check": "SELECT, INSERT",
}


async def restrict(engine, password: str):
    async with engine.begin() as conn:
        exists = await conn.scalar(
            text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": ROLE}
        )
        login = await conn.scalar(
            text(
                "SELECT format('%I LOGIN PASSWORD %L', cast(:r as text), cast(:p as text))"
            ),
            {"r": ROLE, "p": password},
        )
        verb = "ALTER" if exists else "CREATE"
        await conn.exec_driver_sql(
            f"{verb} ROLE {login} NOSUPERUSER NOCREATEDB NOCREATEROLE"
        )
        await conn.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {ROLE}")
        await conn.exec_driver_sql(
            f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {ROLE}"
        )
        await conn.exec_driver_sql(
            f"GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {ROLE}"
        )
        for table, rights in GRANTS.items():
            await conn.exec_driver_sql(f"GRANT {rights} ON {table} TO {ROLE}")


async def main():
    engine = create_engine()
    try:
        await restrict(engine, os.environ["APP_DB_PASSWORD"])
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
