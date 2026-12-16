import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.modules.job_intelligence.ingest import BoardConfig, refresh_board
from tests.test_ingest import FakeSource, make_job

client = TestClient(app)


def seed(db: Session) -> None:
    jobs = [
        make_job("1", title="Software Engineering Intern"),
        make_job("2", title="Senior Backend Engineer", body="6+ years of experience"),
        make_job("3", title="Backend Engineer"),
    ]
    refresh_board(db, FakeSource(jobs), BoardConfig(source="lever", slug="acme", name="Acme"))


def test_health() -> None:
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    assert resp.headers["x-request-id"]


def test_ready_checks_database() -> None:
    resp = client.get("/api/v1/health/ready")
    assert resp.status_code == 200
    assert resp.json()["database"] == "up"


def test_browse_jobs_with_filters_and_pagination(db: Session) -> None:
    seed(db)
    resp = client.get("/api/v1/jobs", params={"limit": 2})
    body = resp.json()
    assert resp.status_code == 200
    assert body["total"] == 3 and len(body["items"]) == 2

    resp = client.get("/api/v1/jobs", params={"employment_type": "internship"})
    assert [j["title"] for j in resp.json()["items"]] == ["Software Engineering Intern"]

    resp = client.get("/api/v1/jobs", params=[("experience_level", "senior"), ("country", "india")])
    assert [j["title"] for j in resp.json()["items"]] == ["Senior Backend Engineer"]


def test_invalid_filter_value_is_rejected() -> None:
    resp = client.get("/api/v1/jobs", params={"work_mode": "moon"})
    assert resp.status_code == 422


def test_job_detail_and_404(db: Session) -> None:
    seed(db)
    job_id = client.get("/api/v1/jobs").json()["items"][0]["id"]
    resp = client.get(f"/api/v1/jobs/{job_id}")
    assert resp.status_code == 200
    assert resp.json()["description"]

    assert client.get(f"/api/v1/jobs/{uuid.uuid4()}").status_code == 404


def test_company_filter_treats_wildcards_literally(db: Session) -> None:
    seed(db)
    assert client.get("/api/v1/jobs", params={"company": "%"}).json()["total"] == 0
    assert client.get("/api/v1/jobs", params={"company": "acm"}).json()["total"] == 3


def test_index_points_to_docs() -> None:
    for path in ("/", "/api/v1"):
        resp = client.get(path)
        assert resp.status_code == 200 and resp.json()["docs"] == "/docs"


def test_ready_reports_migrations_data_and_fixes(db: Session) -> None:
    body = client.get("/api/v1/health/ready").json()
    assert body["migration"]["current"] == body["migration"]["expected"] is not None
    assert body["active_jobs"] == 0
    assert any("ingest_cli" in fix for fix in body["fix"])  # tells you how to load jobs


def test_unhandled_error_explains_itself_in_development(db: Session) -> None:
    from app.ai.embeddings.embedder import get_embedder

    class Broken:
        model_name = "broken"

        def embed_query(self, text: str) -> list[float]:
            raise RuntimeError("model file missing")

    app.dependency_overrides[get_embedder] = lambda: Broken()
    try:
        resp = TestClient(app, raise_server_exceptions=False).post(
            "/api/v1/jobs/search", json={"query": "python"}
        )
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 500
    assert resp.json()["detail"] == "RuntimeError: model file missing"
