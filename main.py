"""The ReqTrack app: startup, health probes, JSON API routers and HTML pages.

Run locally: uvicorn main:app --port 8080
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import sessionmaker

from app.config import load_settings
from app.db import check_db, init_db, make_engine
from app.routers import board as board_router
from app.routers import epics as epics_router
from app.routers import projects as projects_router
from app.routers import requirements as requirements_router
from app.routers import runs as runs_router
from app.routers import sprints as sprints_router
from app.routers import test_cases as test_cases_router
from app.security import add_security_headers
from app.ui import board as board_ui
from app.ui import dashboard as dashboard_ui
from app.ui import language as language_ui
from app.ui import projects as projects_ui
from app.ui import requirements as requirements_ui
from app.ui import runs as runs_ui
from app.ui import sprints as sprints_ui
from app.ui import test_cases as test_cases_ui
from app.ui import theme as theme_ui
from app.ui import traceability as traceability_ui
from app.ui.common import STATIC_DIR

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("reqtrack")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: connect to the database and create missing tables. Shutdown: close it.

    On VibeHub, DATABASE_URL comes from the linked Postgres component. Without it
    (local development) a temporary SQLite file is used; that data is NOT durable.
    """
    settings = load_settings()
    if settings.using_local_db:
        log.warning(
            "Using SQLite, not Postgres: data is not durable (link Postgres on VibeHub)"
        )
    engine = make_engine(settings.database_url)
    init_db(engine)
    app.state.engine = engine
    app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    yield
    engine.dispose()


app = FastAPI(title="ReqTrack", lifespan=lifespan)
app.middleware("http")(add_security_headers)


# Health probes: VibeHub calls them to see whether the app is up and ready.
@app.get("/healthz")
async def healthz() -> PlainTextResponse:
    # Liveness: the process is running.
    return PlainTextResponse("ok")


@app.get("/readyz")
def readyz(request: Request) -> PlainTextResponse:
    # Readiness: take traffic only while the database answers.
    if check_db(request.app.state.engine):
        return PlainTextResponse("ok")
    return PlainTextResponse("database unavailable", status_code=503)


app.include_router(requirements_router.router)
app.include_router(board_router.router)
app.include_router(runs_router.router)
app.include_router(sprints_router.router)
app.include_router(projects_router.router)
app.include_router(epics_router.router)
app.include_router(test_cases_router.router)

# HTML pages (app/ui) and their CSS and JavaScript (app/static).
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(projects_ui.router)
app.include_router(board_ui.router)
app.include_router(dashboard_ui.router)
app.include_router(language_ui.router)
app.include_router(requirements_ui.router)
app.include_router(runs_ui.router)
app.include_router(sprints_ui.router)
app.include_router(test_cases_ui.router)
app.include_router(theme_ui.router)
app.include_router(traceability_ui.router)


@app.get("/", include_in_schema=False)
async def home() -> RedirectResponse:
    return RedirectResponse("/ui", status_code=302)


@app.get("/ui", include_in_schema=False)
async def ui_start() -> RedirectResponse:
    return RedirectResponse("/ui/dashboard")
