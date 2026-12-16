"""Resume upload and matching: parse the file, find skills with the line that shows them,
rank jobs, and explain the fit for one job. Nothing about the resume is stored."""

import io
import zipfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import HashingEmbedder, get_embedder
from app.core.rate_limit import limiter
from app.main import app
from app.models.job import Job
from app.modules.matching.ranker import CREDIT, HeldSkill, load_candidate, rank_jobs, skill_score
from app.modules.resume.fit import job_fit
from app.modules.resume.parse import MAX_BYTES, ResumeError, extract_text
from app.modules.resume.profile import (
    candidate_from_resume,
    merge_candidates,
    resume_profile,
)
from app.schemas.job import JobFilters
from tests.test_matching import world  # noqa: F401  (fixture)

RESUME = """Asha Rao
asha@example.com | github.com/asha-codes | linkedin.com/in/asha

SKILLS
Python, FastAPI, Docker, Kubernetes, React

EXPERIENCE
Backend Intern, Acme (2025)
- Built REST endpoints in FastAPI serving 2,000 requests a day
- Cut test time by 40% with pytest fixtures

PROJECTS
- Todo API: Python service with PostgreSQL and Docker, deployed on Render

EDUCATION
B.Tech Computer Engineering, VIT Pune
"""


# ---------- building test files ----------


def make_pdf(lines: list[str]) -> bytes:
    """A minimal, valid one-page PDF that draws each line as text."""
    ops = ["BT", "/F1 11 Tf", "14 TL", "50 780 Td"]
    for line in lines:
        safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        ops.append(f"({safe}) Tj T*")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % i + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, xref))  # fmt: skip
    return out.getvalue()


def make_docx(lines: list[str]) -> bytes:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    paras = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in lines)
    xml = f'<?xml version="1.0"?><w:document xmlns:w="{ns}"><w:body>{paras}</w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


# ---------- reading files ----------


def test_text_from_pdf_docx_and_plain_text() -> None:
    lines = RESUME.splitlines()
    for name, data in [
        ("cv.pdf", make_pdf(lines)),
        ("cv.docx", make_docx(lines)),
        ("cv.txt", RESUME.encode()),
        ("cv.md", RESUME.encode()),
    ]:
        text = extract_text(name, data)
        assert "Built REST endpoints in FastAPI" in text, name
        assert "EXPERIENCE" in text, name


@pytest.mark.parametrize(
    ("name", "data", "message"),
    [
        ("cv.exe", b"MZ...", "PDF, DOCX or plain text"),
        ("cv.pdf", b"not a pdf", "could not read"),
        ("cv.docx", b"not a zip", "could not read"),
        ("cv.pdf", b"%PDF" + b"0" * MAX_BYTES, "larger than"),
        ("cv.txt", b"   \n  ", "no text"),
    ],
)
def test_bad_files_are_refused_with_a_reason(name: str, data: bytes, message: str) -> None:
    with pytest.raises(ResumeError, match=message):
        extract_text(name, data)


def test_scanned_pdf_without_text_explains_itself() -> None:
    with pytest.raises(ResumeError, match="scanned"):
        extract_text("scan.pdf", make_pdf([]))


# ---------- what the resume shows ----------


def test_skills_carry_the_line_that_shows_them() -> None:
    profile = resume_profile(RESUME)
    skills = {s.name: s for s in profile.skills}
    # Used in an experience or project bullet: described. Only in the skills list: listed.
    assert skills["FastAPI"].status == "described"
    assert "FastAPI serving 2,000 requests" in skills["FastAPI"].quote
    assert skills["FastAPI"].quote[0].isalnum()  # the bullet marker is not part of the quote
    assert skills["Docker"].status == "described"  # the project line uses it
    assert skills["Kubernetes"].status == "listed"
    assert skills["Kubernetes"].section == "skills"
    assert skills["PostgreSQL"].status == "described"  # never listed, but used in a project
    assert profile.github_login == "asha-codes"
    assert {"skills", "experience", "projects", "education"} <= set(profile.sections)


def test_resume_checks_are_specific() -> None:
    checks = {c.id: c for c in resume_profile(RESUME).checks}
    assert checks["contact"].ok
    assert checks["links"].ok
    assert checks["numbers"].ok  # "2,000 requests", "40%"
    thin = {c.id: c for c in resume_profile("SKILLS\nPython\n").checks}
    assert not thin["contact"].ok and not thin["numbers"].ok and not thin["length"].ok
    assert "experience" in thin["sections"].detail.lower()


def test_resume_credit_is_below_code_evidence() -> None:
    assert CREDIT["demonstrated"] > CREDIT["detected"] > CREDIT["described"] > CREDIT["listed"]
    assert CREDIT["implied"] < CREDIT["detected"]


def test_candidate_from_resume_and_merge_keep_the_strongest_claim() -> None:
    resume = candidate_from_resume(resume_profile(RESUME))
    assert resume.held["FastAPI"].status == "described"
    assert resume.held["FastAPI"].quote and "FastAPI" in resume.held["FastAPI"].quote
    assert resume.held["REST APIs"].status in {"described", "implied"}
    assert "Projects" in resume.profile_text or "Skills" in resume.profile_text

    github = resume.__class__(
        "asha-codes", {"FastAPI": HeldSkill("demonstrated", "https://x/y#L1")}, "Skills: FastAPI"
    )
    merged = merge_candidates(github, resume)
    assert merged.held["FastAPI"].status == "demonstrated"  # code beats a resume line
    assert merged.held["Kubernetes"].status == "listed"  # resume-only skills are kept
    assert merged.login == "asha-codes"


# ---------- ranking and one-job fit ----------


def test_resume_ranks_jobs_and_shows_quotes(db: Session, world: HashingEmbedder) -> None:  # noqa: F811
    candidate = candidate_from_resume(resume_profile(RESUME))
    ranked, _ = rank_jobs(db, candidate, world, JobFilters(), "intern")
    assert ranked, "a resume with Python and FastAPI should match the backend intern role"
    top = ranked[0]
    assert top.job.title == "Backend Engineer Intern"
    fastapi = next(m for m in top.matched if m.skill == "FastAPI")
    assert fastapi.your_status == "described" and fastapi.your_quote

    # The same skills proven in code score higher than on a resume.
    github = load_candidate(db, "octo")
    assert github is not None
    js = top.job_skills
    proven = {k: HeldSkill("demonstrated", None) for k in candidate.held}
    assert skill_score(js, proven) > skill_score(js, candidate.held)


def test_job_fit_gives_concrete_fixes(db: Session, world: HashingEmbedder) -> None:  # noqa: F811
    job = db.scalars(select(Job).where(Job.external_id == "1")).one()
    fit = job_fit(db, resume_profile(RESUME), job.id)
    assert fit is not None
    assert 0 < fit.coverage <= 100
    kinds = {(s.kind, s.skill) for s in fit.suggestions}
    assert ("show", "Kubernetes") in kinds  # listed, wanted by the job: prove it in a bullet
    missing = {s.skill for s in fit.suggestions if s.kind == "missing"}
    assert "PostgreSQL" not in missing  # it is in the projects section
    assert all(s.job_says for s in fit.suggestions)
    assert job_fit(db, resume_profile(RESUME), job.id.__class__(int=0)) is None


# ---------- API ----------


@pytest.fixture
def client(world: HashingEmbedder) -> TestClient:  # noqa: F811
    app.dependency_overrides[get_embedder] = lambda: world
    limiter.reset()
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_analyze_endpoint(client: TestClient) -> None:
    files = {"file": ("cv.pdf", make_pdf(RESUME.splitlines()), "application/pdf")}
    resp = client.post("/api/v1/resume/analyze", files=files)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    names = {s["name"]: s for s in body["skills"]}
    assert names["FastAPI"]["status"] == "described"
    assert body["github_login"] == "asha-codes"
    assert "asha@example.com" not in resp.text  # contact details are checked, never echoed
    assert {c["id"] for c in body["checks"]} >= {"contact", "numbers", "length"}

    bad = client.post("/api/v1/resume/analyze", files={"file": ("a.exe", b"MZ", "x/y")})
    assert bad.status_code == 415
    assert "PDF" in bad.json()["detail"]


def test_matches_and_fit_endpoints(client: TestClient, db: Session) -> None:
    skills = client.post(
        "/api/v1/resume/analyze", files={"file": ("cv.txt", RESUME.encode(), "text/plain")}
    ).json()
    payload = {"resume": skills, "level": "intern", "limit": 5}
    resp = client.post("/api/v1/resume/matches", json=payload)
    assert resp.status_code == 200, resp.text
    top = resp.json()["items"][0]
    assert top["job"]["title"] == "Backend Engineer Intern"
    assert any(m["your_quote"] for m in top["matched"])

    job_id = top["job"]["id"]
    fit = client.post("/api/v1/resume/fit", json={"resume": skills, "job_id": job_id})
    assert fit.status_code == 200, fit.text
    assert any(s["kind"] == "show" for s in fit.json()["suggestions"])

    # Merging with an analysed GitHub profile: code evidence wins where both exist.
    merged = client.post("/api/v1/resume/matches", json={**payload, "github_login": "octo"}).json()
    statuses = {m["skill"]: m["your_status"] for m in merged["items"][0]["matched"]}
    assert statuses["FastAPI"] == "demonstrated"

    # Skills not in the catalogue are dropped, and the list is bounded.
    forged = {**skills, "skills": [
        {"name": f"skill{i}", "status": "described", "quote": "x", "section": "experience"}
        for i in range(500)
    ]}  # fmt: skip
    assert (
        client.post("/api/v1/resume/matches", json={**payload, "resume": forged}).status_code == 422
    )
