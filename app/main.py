import asyncio
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db.session import create_engine
from app.services.outbox import Outbox
from app.tms.client import TmsClient


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = create_engine()
    app.state.engine = engine
    try:
        async with httpx.AsyncClient() as http:
            app.state.tms = TmsClient(http)
            app.state.outbox = Outbox(engine, app.state.tms, os.environ["OUTBOX_KEY"])
            worker = asyncio.create_task(app.state.outbox.run())
            try:
                yield
            finally:
                worker.cancel()
                with suppress(asyncio.CancelledError):
                    await worker
    finally:
        await engine.dispose()


app = FastAPI(title="Dellivery NDR Rescue", lifespan=lifespan)


@app.get("/api/health")
async def health(request: Request) -> dict[str, str]:
    try:
        async with request.app.state.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError, TimeoutError):
        raise HTTPException(503, "Database unavailable") from None
    return {"status": "ready"}


dist = Path(__file__).resolve().parents[1] / "web" / "dist"
if (dist / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(dist / "index.html")
