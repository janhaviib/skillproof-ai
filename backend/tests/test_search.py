"""Embedding pipeline and hybrid search, on a real Postgres + pgvector.

Uses HashingEmbedder (shared words -> similar vectors) so tests are fast and need no model.
These tests check the plumbing; search *quality* is measured by the evals (Day 6).
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import HashingEmbedder, get_embedder
from app.ai.retrieval.hybrid import reciprocal_rank_fusion, search_jobs
from app.main import app
from app.models.job import Job, JobEmbedding
from app.modules.job_intelligence.embed import embed_pending, job_to_text, mark_for_reembedding
from app.modules.job_intelligence.ingest import BoardConfig, refresh_board
from app.schemas.job import JobFilters
from tests.test_ingest import FakeSource, make_job

BOARD = BoardConfig(source="lever", slug="acme", name="Acme")

JOBS = [
    make_job("py", "Python Backend Engineer", "Build REST APIs with Python, FastAPI and Postgres."),
    make_job("fe", "Frontend Engineer", "React and TypeScript user interfaces."),
    make_job("ml", "Machine Learning Intern", "Train models in Python. 0-1 years of experience."),
    make_job("sales", "Account Executive", "Enterprise sales, quotas, CRM."),
]


def seed(db: Session, embedder: HashingEmbedder) -> dict[str, uuid.UUID]:
    refresh_board(db, FakeSource(JOBS), BOARD)
    embed_pending(db, embedder)
    return {j.external_id: j.id for j in db.scalars(select(Job))}


# --- embedding pipeline ---------------------------------------------------------------


def test_embed_pending_embeds_every_active_job_once(db: Session, embedder: HashingEmbedder) -> None:
    refresh_board(db, FakeSource(JOBS), BOARD)
    assert embed_pending(db, embedder, batch_size=3).embedded == 4  # spans two batches
    assert db.scalar(select(func.count()).select_from(JobEmbedding)) == 4
    assert embed_pending(db, embedder).embedded == 0  # nothing left: idempotent


def test_only_changed_jobs_are_reembedded(db: Session, embedder: HashingEmbedder) -> None:
    seed(db, embedder)
    changed = [*JOBS[:3], make_job("sales", "Account Executive", "Now selling to startups.")]
    refresh_board(db, FakeSource(changed), BOARD)
    assert embed_pending(db, embedder).embedded == 1


def test_expired_jobs_are_not_embedded(db: Session, embedder: HashingEmbedder) -> None:
    refresh_board(db, FakeSource(JOBS), BOARD)
    refresh_board(db, FakeSource(JOBS[:1]), BOARD)  # three jobs disappear from the board
    assert embed_pending(db, embedder).embedded == 1


def test_model_switch_flags_stale_vectors(db: Session, embedder: HashingEmbedder) -> None:
    seed(db, embedder)
    other = HashingEmbedder(model_name="test/other-model")
    assert mark_for_reembedding(db, other.model_name) == 4
    embed_pending(db, other)
    models = set(db.scalars(select(JobEmbedding.model_name)))
    assert models == {"test/other-model"}


def test_job_text_puts_title_first_and_skips_unknowns(db: Session) -> None:
    refresh_board(db, FakeSource([make_job("1", "Data Engineer", "Spark")]), BOARD)
    job = db.scalars(select(Job)).one()
    text = job_to_text(job)
    assert text.startswith("Data Engineer\nAcme · Bengaluru")
    assert "unknown" not in text


# --- retrieval --------------------------------------------------------------------------


def test_rrf_rewards_jobs_found_by_both_retrievers() -> None:
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    # a: 2nd in both lists; b: 1st in keyword only; c: 1st in semantic only
    fused = reciprocal_rank_fusion([(b, 0.9), (a, 0.5)], [(c, 0.9), (a, 0.8)], k=60)
    assert fused[0].job_id == a
    assert fused[0].sources == ["keyword", "semantic"]
    assert fused[0].rrf_score == pytest.approx(2 / 62)


def test_keyword_mode_matches_exact_terms(db: Session, embedder: HashingEmbedder) -> None:
    ids = seed(db, embedder)
    hits = search_jobs(db, embedder, "FastAPI", JobFilters(), limit=5, mode="keyword")
    assert [h.job_id for h in hits] == [ids["py"]]
    assert hits[0].semantic_rank is None


def test_keyword_stemming(db: Session, embedder: HashingEmbedder) -> None:
    ids = seed(db, embedder)
    hits = search_jobs(db, embedder, "interns", JobFilters(), limit=5, mode="keyword")
    assert hits[0].job_id == ids["ml"]  # "interns" matches "Intern" via English stemming


def test_semantic_mode_ranks_by_similarity(db: Session, embedder: HashingEmbedder) -> None:
    ids = seed(db, embedder)
    hits = search_jobs(db, embedder, "react typescript", JobFilters(), limit=4, mode="semantic")
    assert hits[0].job_id == ids["fe"]
    sims = [h.semantic_similarity for h in hits]
    assert sims == sorted(sims, reverse=True)  # type: ignore[type-var]


def test_hybrid_combines_both(db: Session, embedder: HashingEmbedder) -> None:
    ids = seed(db, embedder)
    hits = search_jobs(db, embedder, "python apis", JobFilters(), limit=4, mode="hybrid")
    assert hits[0].job_id == ids["py"]
    assert set(hits[0].sources) == {"keyword", "semantic"}


def test_filters_apply_inside_both_retrievers(db: Session, embedder: HashingEmbedder) -> None:
    ids = seed(db, embedder)
    filters = JobFilters(employment_type=["internship"])
    for mode in ("keyword", "semantic", "hybrid"):
        hits = search_jobs(db, embedder, "python", filters, limit=10, mode=mode)  # type: ignore[arg-type]
        assert [h.job_id for h in hits] == [ids["ml"]], mode


def test_expired_jobs_never_returned(db: Session, embedder: HashingEmbedder) -> None:
    seed(db, embedder)
    refresh_board(db, FakeSource(JOBS[1:]), BOARD)  # the Python job closes
    hits = search_jobs(db, embedder, "python fastapi", JobFilters(), limit=10)
    assert "Python Backend Engineer" not in {db.get(Job, h.job_id).title for h in hits}  # type: ignore[union-attr]


def test_vectors_from_another_model_are_ignored(db: Session, embedder: HashingEmbedder) -> None:
    seed(db, embedder)
    other = HashingEmbedder(model_name="test/other-model")
    assert search_jobs(db, other, "python", JobFilters(), limit=5, mode="semantic") == []


# --- API --------------------------------------------------------------------------------


@pytest.fixture
def client(embedder: HashingEmbedder) -> TestClient:
    app.dependency_overrides[get_embedder] = lambda: embedder
    yield TestClient(app)  # type: ignore[misc]
    app.dependency_overrides.clear()


def test_search_endpoint_returns_scores(
    db: Session, embedder: HashingEmbedder, client: TestClient
) -> None:
    seed(db, embedder)
    resp = client.post("/api/v1/jobs/search", json={"query": "python backend", "limit": 2})
    assert resp.status_code == 200
    body = resp.json()
    assert body["mode"] == "hybrid" and body["embedding_model"] == "test/hashing"
    top = body["items"][0]
    assert top["job"]["title"] == "Python Backend Engineer"
    assert top["scores"]["matched_by"] == ["keyword", "semantic"]
    assert top["scores"]["keyword_rank"] == 1 and top["scores"]["semantic_rank"] == 1
    assert len(body["items"]) == 2


def test_search_endpoint_with_filters(
    db: Session, embedder: HashingEmbedder, client: TestClient
) -> None:
    seed(db, embedder)
    resp = client.post(
        "/api/v1/jobs/search",
        json={"query": "python", "filters": {"employment_type": ["internship"]}},
    )
    assert [h["job"]["title"] for h in resp.json()["items"]] == ["Machine Learning Intern"]


@pytest.mark.parametrize(
    "body",
    [
        {"query": ""},
        {"query": "x" * 501},
        {"query": "ok", "mode": "magic"},
        {"query": "ok", "limit": 0},
    ],
)
def test_search_validation(client: TestClient, body: dict[str, object]) -> None:
    assert client.post("/api/v1/jobs/search", json=body).status_code == 422


def test_search_query_with_only_stopwords_does_not_crash(
    db: Session, embedder: HashingEmbedder, client: TestClient
) -> None:
    seed(db, embedder)
    resp = client.post("/api/v1/jobs/search", json={"query": "the and of", "mode": "keyword"})
    assert resp.status_code == 200 and resp.json()["items"] == []


def test_search_query_with_special_characters(
    db: Session, embedder: HashingEmbedder, client: TestClient
) -> None:
    seed(db, embedder)
    for query in ['"python', "c++ OR -java", "a:b & | !", "'; DROP TABLE jobs; --"]:
        assert client.post("/api/v1/jobs/search", json={"query": query}).status_code == 200


def test_keyword_matches_any_word_and_ranks_more_matches_higher(
    db: Session, embedder: HashingEmbedder
) -> None:
    ids = seed(db, embedder)
    # No job contains all three words; AND semantics would return nothing.
    hits = search_jobs(db, embedder, "python postgres internship", JobFilters(), 5, "keyword")
    assert {h.job_id for h in hits} == {ids["py"], ids["ml"]}
