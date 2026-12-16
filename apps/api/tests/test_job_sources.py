"""Source parsers, tested against real API responses saved in tests/fixtures (no network)."""

import httpx
import pytest

from app.integrations.job_sources.base import SourceError, get_json
from app.integrations.job_sources.greenhouse import GreenhouseSource, parse_greenhouse
from app.integrations.job_sources.lever import parse_lever
from app.modules.job_intelligence.normalize import normalize
from tests.helpers import load_fixture


def test_parse_greenhouse_real_payload() -> None:
    jobs = parse_greenhouse(load_fixture("greenhouse_hackerrank.json"), "hackerrank", "HackerRank")
    assert len(jobs) == 3
    job = jobs[0]
    assert job.source == "greenhouse"
    assert job.external_id == "8393739"
    assert job.title == "Account Executive - Enterprise - West"
    assert job.source_url.startswith("https://")
    assert "content" not in job.raw  # the large HTML body is not duplicated into raw

    n = normalize(job)
    assert "<" not in n.description and "&lt;" not in n.description
    assert n.work_mode == "hybrid"  # location is "Hybrid in Santa Clara or Mountain View, CA"


def test_parse_lever_real_payload() -> None:
    jobs = parse_lever(load_fixture("lever_mindtickle.json"), "mindtickle", "Mindtickle")
    assert len(jobs) == 3
    n = normalize(jobs[0])
    assert n.title == "AI Product Engineer"
    assert n.location == "Pune, Maharashtra"
    assert n.country == "India"
    assert n.work_mode == "hybrid"
    assert n.employment_type == "full_time"
    assert n.posted_at is not None
    assert len(n.description) > 100


def test_parsers_reject_unexpected_shapes() -> None:
    with pytest.raises(SourceError):
        parse_greenhouse({"error": "nope"}, "x", "X")
    with pytest.raises(SourceError):
        parse_lever({"ok": False}, "x", "X")


def _client(handler: httpx.MockTransport) -> httpx.Client:
    return httpx.Client(transport=handler)


def test_get_json_does_not_retry_404(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(404)

    with pytest.raises(SourceError, match="404"):
        get_json(_client(httpx.MockTransport(handler)), "https://example.test/x")
    assert len(calls) == 1


def test_get_json_retries_transient_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.integrations.job_sources.base.time.sleep", lambda _: None)
    responses = [httpx.Response(503), httpx.Response(429), httpx.Response(200, json={"jobs": []})]

    def handler(request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    source = GreenhouseSource(_client(httpx.MockTransport(handler)), max_retries=3)
    assert source.fetch_jobs("acme", "Acme") == []


def test_get_json_gives_up_after_max_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.integrations.job_sources.base.time.sleep", lambda _: None)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    with pytest.raises(SourceError, match="after retries"):
        get_json(_client(httpx.MockTransport(handler)), "https://example.test/x", max_retries=2)


def test_get_json_non_json_body_is_a_source_error() -> None:
    # Some boards answer 200 with an HTML error page; that must not crash the whole run.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>maintenance</html>")

    with pytest.raises(SourceError, match="not valid JSON"):
        get_json(_client(httpx.MockTransport(handler)), "https://example.test/x")
