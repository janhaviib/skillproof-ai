"""Things that must hold with more than one API instance: shared rate limits, cached lookups."""

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.rate_limit import PostgresRateLimiter
from app.integrations.github.client import GitHubClient
from app.modules.outreach import contacts


def test_postgres_limiter_is_shared_and_windows_reset(db: Session) -> None:
    now = [7200.0]  # start of an hour window
    a = PostgresRateLimiter(clock=lambda: now[0])
    b = PostgresRateLimiter(clock=lambda: now[0])  # a second instance, same database
    a.check("agent", "1.2.3.4", 3)
    b.check("agent", "1.2.3.4", 3)
    a.check("agent", "1.2.3.4", 3)
    with pytest.raises(HTTPException) as e:
        b.check("agent", "1.2.3.4", 3)  # the other instance sees the same count
    assert e.value.status_code == 429
    assert e.value.headers and 0 < int(e.value.headers["Retry-After"]) <= 3600
    a.check("agent", "5.6.7.8", 3)  # other clients are unaffected
    a.check("resume", "1.2.3.4", 3)  # and so are other buckets
    now[0] += 3600  # next window
    a.check("agent", "1.2.3.4", 3)
    # Old windows are pruned so the table stays small.
    a.prune(keep_windows=1)
    with db.get_bind().connect() as conn:
        windows = conn.execute(text("select distinct window_start from rate_limit_hits")).all()
    assert len(windows) == 1


def test_github_people_are_cached_per_org() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path.endswith("/public_members"):
            return httpx.Response(200, json=[{"login": "a"}])
        return httpx.Response(
            200, json={"login": "a", "name": "A", "email": "a@x.com", "bio": "CTO"}
        )

    contacts.clear_cache()
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        gh = GitHubClient(http)
        first = contacts.cached_github_people(gh, "acme")
        second = contacts.cached_github_people(gh, "acme")
    assert first == second and len(calls) == 2  # members + one profile, fetched once
