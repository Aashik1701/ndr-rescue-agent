import asyncio
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.eval import router
from app.db.session import create_engine
from app.nlu.model import Model
from app.nlu.privacy import private_logs
from app.services.conversations import Conversations
from app.services.outbox import Outbox
from app.tms.client import TmsClient


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = create_engine()
    app.state.engine = engine
    try:
        with private_logs():
            async with httpx.AsyncClient() as http:
                app.state.tms = TmsClient(http)
                app.state.outbox = Outbox(
                    engine, app.state.tms, os.environ["OUTBOX_KEY"]
                )
                app.state.conversations = Conversations(
                    app.state.outbox,
                    os.environ["OUTBOX_KEY"],
                    model=Model.configured(http),
                )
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


app.include_router(router)


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": "Invalid request"})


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
