import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as RouteError

from app.api.channels import router as channels
from app.api.demo import router as demo
from app.api.eval import router
from app.config.operators import parse
from app.db.session import create_engine
from app.nlu.model import Model
from app.nlu.privacy import private_logs
from app.services.conversations import Conversations
from app.services.desk import Desk
from app.services.intake import Intake
from app.services.outbox import Outbox
from app.services.recovery import Recovery
from app.services.startup import SingleWorker, verify_key
from app.tms.client import TmsClient

log = logging.getLogger(__name__)
# Longer than any normal pass. A worker silent for this long is stuck.
STUCK = 180


async def supervise(app: FastAPI, work):
    while True:
        try:
            await work()
        except Exception:  # noqa: BLE001 - keep serving STOP and replies
            app.state.restarts += 1
            log.error("Background worker failed. Restarting it.")
        await asyncio.sleep(5)


def retention() -> timedelta | None:
    days = int(os.getenv("RETENTION_DAYS") or 90)
    if days < 0:
        raise ValueError("RETENTION_DAYS must be 0 or more")
    return timedelta(days=days) if days else None


@asynccontextmanager
async def lifespan(app: FastAPI):
    parse(os.getenv("OPS_OPERATORS", ""))
    keep = retention()
    engine = create_engine()
    app.state.engine = engine
    app.state.restarts = 0
    guard = SingleWorker(engine)
    try:
        with private_logs():
            await guard.acquire()
            app.state.guard = guard
            await verify_key(engine, os.environ["OUTBOX_KEY"])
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
                intake.retention = keep
                app.state.intake = intake
                app.state.recovery = Recovery(app.state.conversations, intake.tenant)
                app.state.desk = Desk(app.state.conversations, intake.tenant)
                await intake.hydrate()
                workers = [
                    asyncio.create_task(supervise(app, app.state.outbox.run)),
                    asyncio.create_task(supervise(app, intake.run)),
                    asyncio.create_task(guard.watch()),
                ]
                try:
                    yield
                finally:
                    for worker in workers:
                        worker.cancel()
                    await asyncio.gather(*workers, return_exceptions=True)
    finally:
        app.state.guard = None
        await guard.release()
        await engine.dispose()


# The generated API pages load scripts from a CDN and list the desk routes.
app = FastAPI(
    title="Dellivery NDR Rescue",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


app.include_router(router)
app.include_router(channels)
app.include_router(demo)


@app.middleware("http")
async def private_response(request: Request, call_next):
    response = await call_next(request)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    # The desk keeps its token in this tab, so no foreign script may run here.
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; object-src 'none'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )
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
    state = request.app.state
    if (guard := getattr(state, "guard", None)) is not None:
        if not guard.held:
            raise HTTPException(503, "Another worker is active")
        now = time.monotonic()
        if any(now - w.beat > STUCK for w in (state.outbox, state.intake)):
            raise HTTPException(503, "Background worker stopped")
    return {"status": "ready"}


dist = Path(__file__).resolve().parents[1] / "web" / "dist"
if (dist / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    page = dist / "index.html"

    @app.get("/inbox/{token}", include_in_schema=False)
    @app.get("/chat/{token}", include_in_schema=False)
    async def chat(token: str) -> FileResponse:
        try:
            UUID(token)
        except ValueError:
            return FileResponse(page, status_code=404)
        return FileResponse(page)

    @app.exception_handler(RouteError)
    async def missing(request: Request, exc: RouteError):
        """A person who opens a wrong address gets a page. Programs still get JSON."""
        if (
            exc.status_code == 404
            and request.method == "GET"
            and not request.url.path.startswith(("/api/", "/assets/"))
            and "text/html" in request.headers.get("Accept", "")
        ):
            return FileResponse(page, status_code=404)
        return await http_exception_handler(request, exc)

    @app.get("/ops", include_in_schema=False)
    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(page)
