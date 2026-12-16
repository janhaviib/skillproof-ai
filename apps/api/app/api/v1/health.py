"""Liveness and readiness. /health/ready is also the first thing to open when something is
broken locally: it checks every dependency and says how to fix what's missing."""

from pathlib import Path
from typing import Annotated, Any

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.ai.embeddings import embedder as embedder_module
from app.core.config import get_settings
from app.db.session import get_db

router = APIRouter(tags=["health"])
ALEMBIC_INI = Path(__file__).resolve().parents[3] / "alembic.ini"


def expected_migration() -> str | None:
    try:
        return ScriptDirectory.from_config(Config(str(ALEMBIC_INI))).get_current_head()
    except Exception:  # noqa: BLE001 - e.g. alembic.ini not shipped; then we can't compare
        return None


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness: the process is up."""
    return {"status": "ok"}


@router.get("/health/ready")
def ready(db: Annotated[Session, Depends(get_db)]) -> JSONResponse:
    """Readiness: database reachable and migrated. Also reports data and model state."""
    checks: dict[str, Any] = {}
    fixes: list[str] = []
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = "up"
    except SQLAlchemyError:
        db.rollback()
        checks["database"] = "down"
        fixes.append("Start Postgres: `docker compose up -d` (Docker Desktop must be running)")
        return JSONResponse({"status": "unavailable", **checks, "fix": fixes}, status_code=503)

    head = expected_migration()
    try:
        current = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except SQLAlchemyError:
        db.rollback()
        current = None
    checks["migration"] = {"current": current, "expected": head}
    migrated = head is None or current == head
    if not migrated:
        fixes.append("Apply database migrations: `cd backend` then `uv run alembic upgrade head`")
    else:
        jobs = db.execute(text("SELECT count(*) FROM jobs WHERE status = 'active'")).scalar() or 0
        vectors = db.execute(text("SELECT count(*) FROM job_embeddings")).scalar() or 0
        checks["active_jobs"] = jobs
        checks["job_embeddings"] = vectors
        if jobs == 0:
            fixes.append("Load jobs: `uv run python -m app.ingest_cli --embed`")
        elif vectors < jobs * 0.9:
            fixes.append("Embed jobs for semantic search: `uv run python -m app.embed_cli`")

    checks["embedding_model"] = {
        "name": get_settings().embedding_model,
        "state": embedder_module.model_state,
    }
    if embedder_module.model_state.startswith("failed"):
        fixes.append(
            "The embedding model could not load; usually the first download was blocked or "
            "interrupted. Check your internet connection, then restart the API."
        )

    status = "ready" if migrated else "unavailable"
    return JSONResponse(
        {"status": status, **checks, "fix": fixes}, status_code=200 if migrated else 503
    )
