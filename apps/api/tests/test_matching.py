"""Day 4: job skills, ranking with a score breakdown, skill gaps."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import HashingEmbedder, get_embedder
from app.integrations.github.client import GitHubClient
from app.main import app
from app.models.job import Job, JobSkill
from app.models.profile import AnalysisRun
from app.modules.developer_intelligence.analyze import get_or_create_candidate, run_analysis
from app.modules.job_intelligence.embed import embed_pending
from app.modules.job_intelligence.ingest import BoardConfig, refresh_board
from app.modules.job_intelligence.normalize import detect_experience
from app.modules.job_intelligence.skills import (
    extract_job_skills,
    extract_pending,
    extract_sample_with_llm,
)
from app.modules.matching.gaps import skill_gaps
from app.modules.matching.ranker import (
    WEIGHTS,
    HeldSkill,
    job_function,
    load_candidate,
    rank_jobs,
    skill_score,
)
from app.modules.skill_evidence.catalogue import implied_skills
from app.modules.skill_evidence.text_matching import skills_in
from app.schemas.job import JobFilters
from tests.fake_github import FakeGitHub, FakeLLM, scripted_answer
from tests.test_ingest import FakeSource, make_job

# ---------- finding skills in text ----------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Strong in Python, Go, and Java", {"Python", "Go", "Java"}),
        ("We work in Java, Ruby, Scala, and Go.", {"Java", "Ruby", "Scala", "Go"}),
        ("Please go to the office", set()),
        ("Go to market strategy", set()),
        ("golang microservices", {"Go", "Microservices"}),
        ("Experience with C/C++", {"C", "C++"}),
        ("You will react quickly to incidents", set()),
        ("React.js and TypeScript", {"React", "TypeScript"}),
        ("Node.js, Express, MongoDB", {"Node.js", "Express", "MongoDB"}),
        ("express interest in the role", set()),
        ("Build REST APIs", {"REST APIs"}),
        ("work with the rest of the team", set()),
        ("You excel at communication", set()),
        ("Excel at working with customers", set()),
        ("Excel and Power BI dashboards", {"Excel", "Power BI"}),
        ("customers can be more agile", set()),
        ("agile environments", {"Agile"}),
        ("CI/CD pipelines and Docker", {"CI/CD", "Docker"}),
        ("C# and .NET", {"C#"}),
        ("Postgres or MySQL", {"PostgreSQL", "MySQL"}),
    ],
)
def test_skills_in_text(text: str, expected: set[str]) -> None:
    assert set(skills_in(text)) == expected


JOB_TEXT = """Acme is the world's leading platform for widgets, built on Kubernetes.

About the role
You will build backend services in Python and FastAPI.

Requirements:
- Experience with PostgreSQL
- Familiarity with Docker is a plus

Nice to have:
- Redis
- PostgreSQL tuning

Benefits
- Free Kubernetes training (yes, really)
"""


def test_job_skills_by_section() -> None:
    found = {f.skill: f for f in extract_job_skills("Backend Engineer (Go)", JOB_TEXT, "Acme")}
    importance = {k: v.importance for k, v in found.items()}
    assert importance == {
        "Go": "required",  # in the title
        "Python": "required",
        "FastAPI": "required",
        "PostgreSQL": "required",  # required wins over its later "nice to have" mention
        "Docker": "preferred",  # inline "is a plus"
        "Redis": "preferred",  # "Nice to have" section
    }  # Kubernetes: only in the company blurb and in Benefits, so ignored
    assert found["Python"].snippet == "You will build backend services in Python and FastAPI."


def test_company_product_is_not_a_requirement() -> None:
    text = "MongoDB is the database for modern apps.\n\nRequirements:\n- MongoDB Atlas sales"
    assert extract_job_skills("Account Executive", text, "MongoDB") == []
    elastic = extract_job_skills("Engineer", "Requirements:\n- Elasticsearch internals", "Elastic")
    assert elastic == []


@pytest.mark.parametrize(
    ("title", "level"),
    [
        ("SDE-III", "senior"),
        ("Software Engineer I", "entry"),
        ("SDE 1", "entry"),
        ("Software Engineer II", "mid"),
        ("Intermediate Backend Engineer", "mid"),
        ("Engineer, Infrastructure", "unknown"),
    ],
)
def test_numbered_levels(title: str, level: str) -> None:
    assert detect_experience(title, "")[0] == level


def test_implications_are_transitive() -> None:
    assert implied_skills("pgvector") == {"PostgreSQL", "SQL"}
    assert implied_skills("Next.js") == {"React", "JavaScript"}
    assert implied_skills("Python") == set()


@pytest.mark.parametrize(
    ("title", "function"),
    [
        ("Backend Engineer Intern", "engineering"),
        ("Data Analytics Engineer", "data"),
        ("Sales Engineer", "business"),
        ("Strategic Account Executive", "business"),
        ("Product Designer", "design"),
        ("Product Manager, New Grad", "product"),
    ],
)
def test_job_function(title: str, function: str) -> None:
    assert job_function(title) == function


def test_skill_score_weights_and_smoothing() -> None:
    def js(name: str, importance: str) -> JobSkill:
        return JobSkill(skill_name=name, importance=importance, snippet="")

    held = {"Python": HeldSkill("demonstrated", None), "SQL": HeldSkill("implied", None)}
    skills = [js("Python", "required"), js("SQL", "required"), js("Docker", "preferred")]
    # (1*1.0 + 1*0.4) / (1 + 1 + 0.5 + 1 smoothing)
    assert skill_score(skills, held) == pytest.approx(1.4 / 3.5)
    assert skill_score([], held) == 0.0
    assert skill_score([js("Python", "required")], held) == 0.5  # one skill can't give 100%


# ---------- extraction pipeline ----------


def _seed_jobs(db: Session) -> None:
    now = datetime.now(UTC)
    backend = (
        "About the role\nPython, FastAPI and PostgreSQL.\nNice to have:\n- Docker\n- Kubernetes"
    )
    jobs = [
        make_job("1", "Backend Engineer Intern", backend),
        make_job("2", "Backend Engineer Intern - Payments", backend),  # same role, older post
        make_job("3", "Senior Backend Engineer", "Requirements:\nPython, FastAPI, PostgreSQL."),
        make_job("4", "Account Executive Intern", "Requirements:\nSQL and Python reporting."),
        make_job("5", "Machine Learning Intern", "Requirements:\nPython, PyTorch and Kubernetes."),
        make_job("6", "Frontend Intern", "Requirements:\nReact and TypeScript."),
        make_job("7", "Backend Intern, 3+ years", "Requirements:\n3+ years of experience, Python."),
    ]  # fmt: skip
    for i, j in enumerate(jobs):
        j.posted_at = now - timedelta(days=10 * i)
    refresh_board(db, FakeSource(jobs), BoardConfig(source="lever", slug="acme", name="Acme"))


def test_extract_pending_is_incremental(db: Session) -> None:
    _seed_jobs(db)
    first = extract_pending(db)
    assert first.jobs == 7 and first.skills > 0
    assert extract_pending(db).jobs == 0  # nothing changed, nothing to do
    job = db.scalars(select(Job).where(Job.external_id == "6")).one()
    job.content_hash = "changed"
    db.commit()
    assert extract_pending(db).jobs == 1


def test_llm_job_skills_need_a_verbatim_quote(db: Session) -> None:
    _seed_jobs(db)
    extract_pending(db)
    job = db.scalars(select(Job).where(Job.external_id == "5")).one()

    def answer(_: str) -> dict[str, Any]:
        return {
            "skills": [
                {"name": "Kubernetes", "importance": "required", "quote": "PyTorch and Kubernetes"},
                {"name": "MLOps", "importance": "required", "quote": "PyTorch and  kubernetes"},
                {"name": "CUDA", "importance": "required", "quote": "deep CUDA expertise"},
            ]
        }

    totals = extract_sample_with_llm(db, FakeLLM(answer), [job.id])
    assert totals == {"jobs": 1, "added": 1, "dropped": 1, "failed": 0}
    rows = {
        r.skill_name: r.extractor
        for r in db.scalars(select(JobSkill).where(JobSkill.job_id == job.id))
    }
    assert rows["MLOps"] == "llm"  # quote matched after normalising spaces and case
    assert rows["Kubernetes"] == "rules"  # the rules row is kept
    assert "CUDA" not in rows  # quote not in the posting


# ---------- ranking against a real profile ----------


def _profile(db: Session) -> None:
    candidate = get_or_create_candidate(db, "octo")
    run = AnalysisRun(candidate_id=candidate.id, stats={})
    db.add(run)
    db.commit()
    with FakeGitHub().client() as http:
        run_analysis(db, run.id, GitHubClient(http), FakeLLM(scripted_answer), ["octo/todo-api"])


@pytest.fixture
def world(db: Session, embedder: HashingEmbedder) -> HashingEmbedder:
    _seed_jobs(db)
    extract_pending(db)
    embed_pending(db, embedder)
    _profile(db)
    return embedder


def test_ranking_for_an_intern(db: Session, world: HashingEmbedder) -> None:
    candidate = load_candidate(db, "octo")
    assert candidate is not None
    assert candidate.held["FastAPI"].status == "demonstrated"
    assert (candidate.held["REST APIs"].status, candidate.held["REST APIs"].via) == (
        "implied",
        "FastAPI",
    )
    assert candidate.held["Git"].status == "detected"  # has public repositories

    ranked, scored = rank_jobs(db, candidate, world, JobFilters(), "intern")
    titles = [s.job.title for s in ranked]
    assert titles[0] == "Backend Engineer Intern"
    assert "Senior Backend Engineer" not in titles  # level filter
    assert "Account Executive Intern" not in titles  # function filter
    assert "Frontend Intern" not in titles  # no shared skill: can't explain a match
    assert "Backend Intern, 3+ years" not in titles  # years contradict the level
    assert "Backend Engineer Intern - Payments" not in titles  # folded as a near-duplicate
    assert len(ranked[0].similar_postings) == 1 and scored == len(ranked) + 1

    top = ranked[0]
    expected = 100 * sum(WEIGHTS[k] * v for k, v in top.components.items())
    assert top.score == pytest.approx(expected, abs=0.1)  # the breakdown adds up
    fastapi = next(m for m in top.matched if m.skill == "FastAPI")
    assert fastapi.your_status == "demonstrated" and fastapi.your_evidence.endswith("#L11-L17")
    assert {m.skill for m in top.missing} == {"Kubernetes", "PostgreSQL"}  # repo uses neither


def test_skill_gaps(db: Session, world: HashingEmbedder) -> None:
    candidate = load_candidate(db, "octo")
    assert candidate is not None
    ranked, _ = rank_jobs(db, candidate, world, JobFilters(), "intern")
    gaps = {g.skill: g for g in skill_gaps(ranked, candidate.held)}
    assert gaps["Kubernetes"].kind == "learn" and gaps["Kubernetes"].avg_score_gain > 0
    assert gaps["Kubernetes"].required_in == 1 and gaps["Kubernetes"].preferred_in == 1
    assert "FastAPI" not in gaps  # already demonstrated
    assert gaps["PostgreSQL"].kind == "learn"
    assert gaps["Docker"].kind == "strengthen"  # detected from a Dockerfile, not shown in code


# ---------- API ----------


def test_matches_and_gaps_api(db: Session, world: HashingEmbedder) -> None:
    app.dependency_overrides[get_embedder] = lambda: world
    try:
        client = TestClient(app)
        resp = client.get("/api/v1/profiles/octo/matches", params={"level": "intern", "limit": 5})
        assert resp.status_code == 200
        body = resp.json()
        top = body["items"][0]
        assert top["job"]["title"] == "Backend Engineer Intern"
        assert set(top["breakdown"]["weights"]) == {"skills", "semantic", "level", "freshness"}
        assert top["missing_preferred"][0]["skill"] == "Kubernetes"
        assert any(r.startswith("You have") for r in top["reasons"])

        gaps = client.get("/api/v1/profiles/octo/skill-gaps", params={"level": "intern"}).json()
        assert gaps["gaps"][0]["avg_score_gain"] >= gaps["gaps"][-1]["avg_score_gain"]

        assert client.get("/api/v1/profiles/nobody/matches").status_code == 404
        assert (
            client.get("/api/v1/profiles/octo/matches", params={"level": "ceo"}).status_code == 422
        )
    finally:
        app.dependency_overrides.clear()


def test_substring_prefilter_never_hides_a_skill_name() -> None:
    """Every catalogue skill written plainly is still found after the fast substring check."""
    from app.modules.skill_evidence.catalogue import CATALOGUE
    from app.modules.skill_evidence.text_matching import _OVERRIDES, skills_in

    missed = [
        name
        for name in CATALOGUE
        if name not in _OVERRIDES and name not in skills_in(f"Experience with {name}, please.")
    ]
    assert missed == []
