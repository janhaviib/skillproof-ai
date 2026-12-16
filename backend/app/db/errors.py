"""Turn database connection failures into one readable message instead of a long traceback."""

import sys
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError

from app.core.config import get_settings


def explain_connection_error(error: BaseException, url: str) -> str:
    """Say what went wrong connecting to `url` and how to fix it. The password is never shown."""
    parsed = make_url(url)
    where = f"{parsed.host or 'localhost'}:{parsed.port or 5432}"
    text = str(error)
    shown = parsed.render_as_string(hide_password=True)

    if "password authentication failed" in text:
        return (
            f"Postgres at {where} rejected the password for user '{parsed.username}'.\n"
            "The project's Docker database uses user/password skillproof/skillproof, so the "
            "server answering is probably a different one:\n"
            f"  1. Another Postgres (for example one installed on Windows) owns port "
            f"{parsed.port or 5432}. Either stop it (Windows: Services -> postgresql-x64-*), "
            "or move the project to port 5433: in the repo-root .env set POSTGRES_PORT=5433 "
            "and change DATABASE_URL and TEST_DATABASE_URL to localhost:5433, then run "
            "`docker compose up -d` from the repo root.\n"
            "  2. The Docker volume was created earlier with another password. Reset it "
            "(deletes local data): `docker compose down -v` then `docker compose up -d`.\n"
            "  3. DATABASE_URL in .env has a different password. It should match "
            "docker-compose.yml.\n"
            f"Connecting to: {shown}"
        )
    if "Connection refused" in text or "could not connect" in text or "timeout" in text:
        return (
            f"Nothing is accepting connections at {where}.\n"
            "Start the database from the repo root: `docker compose up -d` "
            "(is Docker Desktop running?).\n"
            f"Connecting to: {shown}"
        )
    if "does not exist" in text and "database" in text:
        return (
            f"The database in {shown} does not exist on {where}.\n"
            "If this is the test database, the Docker volume predates the init script: "
            "`docker compose down -v` then `docker compose up -d` (deletes local data)."
        )
    return f"Could not connect to the database at {where} ({shown}):\n{text.strip()}"


@contextmanager
def friendly_db_errors(url: str | None = None) -> Iterator[None]:
    """Wrap a command-line entry point: on a connection failure print the explanation and exit 1."""
    try:
        yield
    except OperationalError as error:
        message = explain_connection_error(error.orig or error, url or get_settings().database_url)
        print(f"\nDatabase connection failed.\n{message}", file=sys.stderr)
        raise SystemExit(1) from None
