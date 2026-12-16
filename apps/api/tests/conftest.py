"""Test setup: a separate database that is rebuilt from migrations, never the dev database."""

import os

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://skillproof:skillproof@localhost:5432/skillproof_test",
)
if not TEST_DATABASE_URL.rsplit("/", 1)[-1].endswith("_test"):
    # The fixture below DROPS the whole schema. Never let it point at a real database.
    raise RuntimeError(f"TEST_DATABASE_URL must name a *_test database, got {TEST_DATABASE_URL}")
os.environ["DATABASE_URL"] = TEST_DATABASE_URL  # must be set before the app is imported

from collections.abc import Iterator  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.ai.embeddings.embedder import HashingEmbedder  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    """Drop everything and run all migrations: also proves the migrations work from scratch."""
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["database_url"] = TEST_DATABASE_URL
    command.upgrade(cfg, "head")


@pytest.fixture
def db() -> Iterator[Session]:
    session = SessionLocal()
    yield session
    session.close()
    with engine.begin() as conn:
        conn.execute(
            text("TRUNCATE jobs, job_embeddings, ingestion_runs, candidates, skills CASCADE")
        )


@pytest.fixture
def embedder() -> HashingEmbedder:
    return HashingEmbedder()


@pytest.fixture(autouse=True)
def _clean_rate_limits() -> Iterator[None]:
    yield
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE rate_limit_hits"))
