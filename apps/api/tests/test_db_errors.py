"""Connection failures produce a readable explanation that never leaks the password."""

import pytest
from sqlalchemy import create_engine

from app.db.errors import explain_connection_error, friendly_db_errors

URL = "postgresql+psycopg://skillproof:s3cret@localhost:5432/skillproof"


def test_password_failure_points_at_other_postgres_and_hides_password() -> None:
    error = Exception('FATAL:  password authentication failed for user "skillproof"')
    message = explain_connection_error(error, URL)
    assert "localhost:5432" in message
    assert "POSTGRES_PORT=5433" in message
    assert "docker compose down -v" in message
    assert "s3cret" not in message


def test_refused_connection_says_start_docker() -> None:
    message = explain_connection_error(Exception("Connection refused"), URL)
    assert "docker compose up -d" in message
    assert "s3cret" not in message


def test_friendly_db_errors_exits_with_message(capsys: pytest.CaptureFixture[str]) -> None:
    url = "postgresql+psycopg://skillproof:s3cret@127.0.0.1:1/skillproof"
    engine = create_engine(url, connect_args={"connect_timeout": 2})
    with pytest.raises(SystemExit) as exit_info, friendly_db_errors(url):
        engine.connect()
    assert exit_info.value.code == 1
    err = capsys.readouterr().err
    assert "Database connection failed" in err
    assert "s3cret" not in err
