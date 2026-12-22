import asyncio
import os
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.channels import router as channels
from app.api.eval import router
from app.db.session import create_engine
from app.nlu.model import Model
from app.nlu.privacy import private_logs
from app.services.conversations import Conversations
from app.services.desk import Desk
from app.services.intake import Intake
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
                    interval=timedelta(
                        minutes=max(
                            0.01, float(os.getenv("REMINDER_AFTER_MINUTES", "30"))
                        )
                    ),
                )
                intake = Intake(app.state.conversations, os.getenv("TMS_API_KEY", ""))
                app.state.intake = intake
                app.state.desk = Desk(app.state.conversations, intake.tenant)
                await intake.hydrate()
                workers = [
                    asyncio.create_task(app.state.outbox.run()),
                    asyncio.create_task(intake.run()),
                ]
                try:
                    yield
                finally:
                    for worker in workers:
                        worker.cancel()
                    await asyncio.gather(*workers, return_exceptions=True)
    finally:
        await engine.dispose()


app = FastAPI(title="Dellivery NDR Rescue", lifespan=lifespan)


app.include_router(router)
app.include_router(channels)


@app.middleware("http")
async def private_response(request: Request, call_next):
    response = await call_next(request)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    return response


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

    @app.get("/inbox/{token}", include_in_schema=False)
    @app.get("/chat/{token}", include_in_schema=False)
    async def chat(token: UUID) -> FileResponse:
        return FileResponse(dist / "index.html")

    @app.get("/ops", include_in_schema=False)
    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(dist / "index.html")
