"""Deployment pieces: serving the web app, rate limits, hosted database URLs."""

from pathlib import Path

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.rate_limit import RateLimiter, limiter, rate_limit
from app.web import mount_frontend


def test_hosted_database_urls_use_psycopg() -> None:
    for given in ("postgres://u:p@h/db?sslmode=require", "postgresql://u:p@h/db?sslmode=require"):
        assert Settings(database_url=given).database_url == (
            "postgresql+psycopg://u:p@h/db?sslmode=require"
        )
    kept = "postgresql+psycopg://u:p@h/db"
    assert Settings(database_url=kept).database_url == kept


def test_rate_limiter_uses_a_sliding_hour() -> None:
    now = [0.0]
    limiter = RateLimiter(clock=lambda: now[0])
    for _ in range(3):
        limiter.check("agent", "1.2.3.4", 3)
    with pytest.raises(HTTPException) as refused:
        limiter.check("agent", "1.2.3.4", 3)
    assert refused.value.status_code == 429
    assert refused.value.headers == {"Retry-After": "3601"}
    limiter.check("agent", "5.6.7.8", 3)  # other clients are unaffected
    limiter.check("analysis", "1.2.3.4", 3)  # and so are other buckets
    now[0] = 3600.0
    limiter.check("agent", "1.2.3.4", 3)  # the oldest hit has left the window


def _limited_app() -> TestClient:
    app = FastAPI()

    @app.post("/ask", dependencies=[Depends(rate_limit("agent", "agent_messages_per_hour"))])
    def ask() -> dict[str, bool]:
        return {"ok": True}

    return TestClient(app)


def test_rate_limits_apply_only_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    limiter.reset()
    client = _limited_app()
    monkeypatch.setattr(settings, "agent_messages_per_hour", 2)
    assert all(client.post("/ask").status_code == 200 for _ in range(5))  # off by default

    monkeypatch.setattr(settings, "rate_limits", True)
    monkeypatch.setattr(settings, "trust_proxy_headers", True)
    first = {"x-forwarded-for": "9.9.9.9, 10.0.0.1"}
    assert [client.post("/ask", headers=first).status_code for _ in range(3)] == [200, 200, 429]
    refused = client.post("/ask", headers=first)
    assert "per hour" in refused.json()["detail"] and "retry-after" in refused.headers
    assert client.post("/ask", headers={"x-forwarded-for": "8.8.8.8"}).status_code == 200
    limiter.reset()


def test_web_app_is_served_with_client_side_routes(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<div id=root></div>")
    (dist / "favicon.svg").write_text("<svg/>")
    (dist / "assets" / "index-abc.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("no")

    app = FastAPI()

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    mount_frontend(app, dist)
    client = TestClient(app)

    assert client.get("/api/v1/health").json() == {"status": "ok"}  # API routes still win
    for path in ("/", "/app/matches", "/analyze/123"):
        resp = client.get(path)
        assert resp.text == "<div id=root></div>" and resp.headers["cache-control"] == "no-cache"
    asset = client.get("/assets/index-abc.js")
    assert asset.status_code == 200 and "immutable" in asset.headers["cache-control"]
    assert client.get("/favicon.svg").text == "<svg/>"
    assert client.get("/api/v1/unknown").status_code == 404  # a JSON 404, not the app
    assert "no" not in client.get("/..%2Fsecret.txt").text  # never outside dist


def test_missing_build_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="npm run build"):
        mount_frontend(FastAPI(), tmp_path)
