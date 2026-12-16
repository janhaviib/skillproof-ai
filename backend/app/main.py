"""FastAPI entry point. Run locally with: uv run uvicorn app.main:app --reload"""

import logging
import threading
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import anyio.to_thread
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.embeddings.embedder import warm_up
from app.api.v1 import agent, health, jobs, matching, outreach, profiles, resume
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.web import mount_frontend

configure_logging()
logger = logging.getLogger("app")
settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if settings.max_threads:
        anyio.to_thread.current_default_thread_limiter().total_tokens = settings.max_threads
    if settings.warm_embedding_model:
        # In a thread: the API starts answering at once; the first run downloads ~67 MB.
        threading.Thread(target=warm_up, name="embedding-warm-up", daemon=True).start()
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", docs_url="/docs", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_id_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Tag every request with an ID that appears in logs and in the response headers."""
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["x-request-id"] = request_id
    return response


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    """Never leak stack traces or DB errors to clients; log them with the request ID instead."""
    request_id = getattr(request.state, "request_id", None)
    logger.exception("unhandled error", extra={"request_id": request_id, "path": request.url.path})
    body: dict[str, object] = {"error": "internal_error", "request_id": request_id}
    if settings.app_env == "development":
        # Locally, say what broke. In production this stays hidden (it can leak internals).
        body["detail"] = f"{type(exc).__name__}: {exc}"[:500]
        body["hint"] = "Open /api/v1/health/ready: it checks the database, migrations and model."
    return JSONResponse(body, status_code=500)


@app.get("/api/v1", include_in_schema=False)
def index() -> dict[str, str]:
    """Landing page, so opening the base URL in a browser doesn't look broken."""
    return {
        "name": settings.app_name,
        "docs": "/docs",
        "health": "/api/v1/health/ready",
        "search": "POST /api/v1/jobs/search",
        "profiles": "POST /api/v1/profiles/github",
        "matches": "GET /api/v1/profiles/{login}/matches?level=intern&country=India",
        "skill_gaps": "GET /api/v1/profiles/{login}/skill-gaps?level=intern",
        "agent": "POST /api/v1/agent/conversations, then POST .../conversations/{id}/messages",
    }


app.include_router(health.router, prefix="/api/v1")
app.include_router(jobs.router, prefix="/api/v1")
app.include_router(profiles.router, prefix="/api/v1")
app.include_router(matching.router, prefix="/api/v1")
app.include_router(agent.router, prefix="/api/v1")
app.include_router(resume.router, prefix="/api/v1")
app.include_router(outreach.router, prefix="/api/v1")

if settings.static_dir:
    # Last, so API routes win: every other path gets the web app.
    mount_frontend(app, settings.static_dir)
else:
    app.get("/", include_in_schema=False)(index)
