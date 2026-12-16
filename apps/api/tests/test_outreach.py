"""Supervised outreach: free, public contact sources; drafts grounded in the candidate's proof;
a decision layer that returns probabilities over fixed choices, with code making the call.
Nothing is sent from the server: the user reviews and sends from their own mail client."""

from dataclasses import replace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import HashingEmbedder, get_embedder
from app.api.v1.outreach import github_dependency, judge_dependency, llm_for_drafts
from app.core.rate_limit import limiter
from app.integrations.github.client import GitHubClient
from app.main import app
from app.models.job import Job
from app.modules.outreach.contacts import (
    Contact,
    company_domains,
    email_patterns,
    emails_in_posting,
    github_people,
    work_contacts,
)
from app.modules.outreach.decide import LLMJudge, RuleJudge, decide
from app.modules.outreach.draft import (
    DraftContext,
    Proof,
    draft_email,
    lint_draft,
    template_draft,
    unbacked_claims,
)
from tests.fake_github import FakeLLM
from tests.test_matching import world  # noqa: F401  (fixture)

# ---------- decisions: probabilities from a judge, the call made by code ----------


def test_llm_judge_normalises_and_ignores_unknown_choices() -> None:
    llm = FakeLLM(
        lambda _: {
            "probabilities": [
                {"choice": "send", "p": 6},
                {"choice": "revise", "p": 2},
                {"choice": "launch_rockets", "p": 50},
            ]
        }
    )
    probs = LLMJudge(llm).judge("Send?", {"send": "", "revise": "", "dont_send": ""}, "ctx")
    assert probs == pytest.approx({"send": 0.75, "revise": 0.25, "dont_send": 0.0})


def test_decide_uses_a_threshold_and_falls_back_to_rules() -> None:
    choices = {"send": "ready", "revise": "needs work", "dont_send": "harmful"}
    confident = RuleJudge(lambda q, c, ctx: {"send": 0.9, "revise": 0.1})
    d = decide(confident, "Send?", choices, "ctx", threshold=0.6, fallback="revise")
    assert (d.choice, d.source) == ("send", "rules")

    unsure = RuleJudge(lambda q, c, ctx: {"send": 0.5, "revise": 0.5})
    assert decide(unsure, "Send?", choices, "ctx", threshold=0.6, fallback="revise").choice == (
        "revise"
    )

    broken = LLMJudge(FakeLLM(fail=True))
    d = decide(broken, "Send?", choices, "ctx", threshold=0.6, fallback="revise", backup=confident)
    assert (d.choice, d.source) == ("send", "rules")  # outage: the rules judge answers
    assert sum(d.probabilities.values()) == pytest.approx(1.0)


# ---------- contacts: only public, published sources ----------


def test_emails_published_in_the_posting() -> None:
    text = "Questions? Write to careers@acme.com or Priya (priya.s@acme.com). Not jobs@@bad"
    found = {c.email: c for c in emails_in_posting(text, "Acme")}
    assert set(found) == {"careers@acme.com", "priya.s@acme.com"}
    assert found["careers@acme.com"].role == "recruiting"
    assert found["careers@acme.com"].source == "posting"


def test_company_domains_skip_job_boards_and_social_sites() -> None:
    job = Job(
        description="Apply at https://boards.greenhouse.io/acme. See https://acme.dev/blog "
        "and https://www.linkedin.com/company/acme and https://acme.dev/about",
        company_name="Acme",
        company_slug="acme",
    )
    assert company_domains(job, configured=None) == ["acme.dev"]
    assert company_domains(job, configured="acme.com")[0] == "acme.com"


def test_email_patterns_are_marked_unverified() -> None:
    guesses = email_patterns("Priya", "Sharma", "acme.com")
    emails = [g.email for g in guesses]
    assert emails[:3] == ["priya@acme.com", "priya.sharma@acme.com", "psharma@acme.com"]
    assert all(g.source == "pattern" and not g.verified for g in guesses)
    assert email_patterns("Priya", "Sharma", "gmail.com") == []  # never guess personal inboxes


def _fake_github(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/orgs/acme-hq/public_members":
        return httpx.Response(200, json=[{"login": "founder"}, {"login": "dev"}, {"login": "q"}])
    users: dict[str, dict[str, Any]] = {
        "founder": {"name": "Ada F", "email": "ada@acme.com", "bio": "Co-founder & CEO at Acme"},
        "dev": {"name": "Dev K", "email": None, "bio": "Backend engineer"},
        "q": {"name": "Q", "email": "q@users.noreply.github.com", "bio": "Talent partner"},
    }
    login = path.rsplit("/", 1)[-1]
    if path.startswith("/users/") and login in users:
        return httpx.Response(
            200, json={"login": login, "html_url": f"https://github.com/{login}", **users[login]}
        )
    return httpx.Response(404, json={})


def test_github_people_with_published_emails_only() -> None:
    with httpx.Client(transport=httpx.MockTransport(_fake_github)) as http:
        people = github_people(GitHubClient(http), "acme-hq", limit=10)
    assert [p.email for p in people] == ["ada@acme.com"]  # no email or noreply: left out
    assert people[0].role == "leadership" and people[0].source == "github"
    assert people[0].source_url == "https://github.com/founder"


def test_work_contacts_keep_company_addresses_and_never_personal_ones() -> None:
    people = [
        Contact("Ada F", "ada@acme.com", "leadership", "github", None, True, ""),
        Contact("Lin Ma", "lin@eng.acme.com", "engineering", "github", None, True, ""),
        Contact("Phil Hughes", "me@iamphill.com", "unknown", "github",
                "https://github.com/iamphill", True, ""),
        Contact("Mayra Cabrera", "mayra1087@gmail.com", "engineering", "github", None, True, ""),
        Contact("Q", "q@q.dev", "unknown", "github", None, True, ""),  # no last name: no guess
    ]  # fmt: skip
    out = work_contacts(people, ["acme.com"], max_guesses=1)
    emails = [c.email for c in out]
    assert emails[:2] == ["ada@acme.com", "lin@eng.acme.com"]
    assert all(c.verified for c in out[:2])
    # A personal address is never shown; at most one guess at the work address, unverified,
    # pointing back to the public profile it came from.
    assert "me@iamphill.com" not in emails and "mayra1087@gmail.com" not in emails
    guess = out[2]
    assert len(out) == 3 and guess.email == "phil.hughes@acme.com"
    assert not guess.verified and guess.source == "github"
    assert guess.source_url == "https://github.com/iamphill" and "guess" in guess.note.lower()
    assert work_contacts(people, [], max_guesses=3) == []  # no company domain, nothing to trust


# ---------- drafts ----------

CTX = DraftContext(
    sender_name="Asha",
    job_title="Backend Engineer Intern",
    company="Acme",
    contact_name="Ada",
    contact_role="leadership",
    proofs=[
        Proof("FastAPI", "https://github.com/asha/todo/blob/abc/app/main.py#L1-L9", None),
        Proof("PostgreSQL", None, "Todo API: Python service with PostgreSQL and Docker"),
    ],
    job_says=["Python, FastAPI and PostgreSQL."],
)


def test_template_draft_is_short_specific_and_passes_lint() -> None:
    d = template_draft(CTX)
    assert "Backend Engineer Intern" in d.subject or "Backend Engineer Intern" in d.body
    assert "https://github.com/asha/todo" in d.body
    checks = {c.id: c for c in lint_draft(d.subject, d.body, CTX)}
    assert all(c.ok for c in checks.values()), [c for c in checks.values() if not c.ok]


def test_lint_catches_spam_and_placeholders() -> None:
    body = "URGENT!!! Click here [Your Name] for a guaranteed 100% hire. " + "word " * 200
    checks = {c.id: c for c in lint_draft("", body, CTX)}
    for failing in ("subject", "length", "placeholders", "spam", "proof", "ask"):
        assert not checks[failing].ok, failing


def test_llm_draft_with_invented_links_falls_back_to_the_template() -> None:
    def answer(_: str) -> dict[str, Any]:
        return {
            "subject": "Backend intern: FastAPI work",
            "body": "Hi Ada, see https://made-up.example/proof. Could we talk?",
        }

    d = draft_email(FakeLLM(answer), CTX)
    assert d.source == "template"  # the link wasn't one of the candidate's proofs
    assert "made-up" not in d.body

    good = FakeLLM(
        lambda _: {
            "subject": "Backend intern: FastAPI proof",
            "body": "Hi Ada,\n\nI built a FastAPI service: "
            "https://github.com/asha/todo/blob/abc/app/main.py#L1-L9\n\n"
            "Would you be open to a 10-minute chat about the Backend Engineer Intern role?\n\nAsha",
        }
    )
    assert draft_email(good, CTX).source == "llm"
    assert draft_email(FakeLLM(fail=True), CTX).source == "template"
    assert draft_email(None, CTX).source == "template"


# ---------- API ----------


@pytest.fixture
def client(world: HashingEmbedder) -> Any:  # noqa: F811
    app.dependency_overrides[get_embedder] = lambda: world
    app.dependency_overrides[llm_for_drafts] = lambda: None
    app.dependency_overrides[judge_dependency] = lambda: None
    http = httpx.Client(transport=httpx.MockTransport(_fake_github))
    app.dependency_overrides[github_dependency] = lambda: GitHubClient(http)
    limiter.reset()
    yield TestClient(app)
    app.dependency_overrides.clear()
    http.close()


def test_contacts_endpoint(client: TestClient, db: Session) -> None:
    job = db.scalars(select(Job).where(Job.external_id == "1")).one()
    job.description += "\nQuestions: careers@acme.com"
    db.commit()
    resp = client.post(
        "/api/v1/outreach/contacts",
        json={"job_id": str(job.id), "person": {"first_name": "Ada", "last_name": "Lovelace"},
              "domain": "acme.com"},
    )  # fmt: skip
    assert resp.status_code == 200, resp.text
    body = resp.json()
    sources = [c["source"] for c in body["contacts"]]
    assert sources[0] == "posting"  # published by the company for applicants: first
    assert "pattern" in sources
    assert body["domains"][0] == "acme.com"
    assert body["notice"]  # reminds the user these are public, unverified, and to be sparing


def test_draft_and_review_endpoints(client: TestClient, db: Session) -> None:
    job = db.scalars(select(Job).where(Job.external_id == "1")).one()
    payload = {
        "job_id": str(job.id),
        "contact": {"name": "Ada", "role": "leadership"},
        "sender": {"name": "Asha", "github_login": "octo"},
    }
    resp = client.post("/api/v1/outreach/draft", json=payload)
    assert resp.status_code == 200, resp.text
    draft = resp.json()
    assert draft["source"] == "template"
    assert "github.com/octo" in draft["body"]  # proof comes from the analysed profile
    assert draft["decision"]["choice"] in {"send", "revise"}
    assert set(draft["decision"]["probabilities"]) == {"send", "revise", "dont_send"}

    edited = {"job_id": str(job.id), "subject": "", "body": "Click here!!! [Name]"}
    review = client.post("/api/v1/outreach/review", json=edited).json()
    assert review["decision"]["choice"] != "send"  # lint failures block sending
    assert any(not c["ok"] for c in review["checks"])

    boast = {
        "job_id": str(job.id),
        "subject": "Backend intern",
        "body": draft["body"].replace("Hi Ada,", "Hi Ada,\n\nI'm a senior engineer, top 1%."),
        "contact": payload["contact"],
        "sender": payload["sender"],
    }
    checks = {
        c["id"]: c for c in client.post("/api/v1/outreach/review", json=boast).json()["checks"]
    }
    assert checks["claims"]["ok"] is False and "senior" in checks["claims"]["detail"]
    assert {c["id"]: c for c in draft["checks"]}["claims"]["ok"]  # the template claims nothing new

    nobody = {**payload, "sender": {"name": "Asha"}}
    assert client.post("/api/v1/outreach/draft", json=nobody).status_code == 422


def test_template_groups_skills_that_share_one_piece_of_evidence() -> None:
    line = "- Built REST endpoints in FastAPI and PostgreSQL serving 2,000 requests a day"
    ctx = replace(
        CTX,
        proofs=[
            Proof("REST APIs", None, line),
            Proof("SQL", None, line),
            Proof("CI/CD", None, "Cut test time by 40% with pytest and GitHub Actions CI"),
        ],
    )
    body = template_draft(ctx).body
    assert body.count("2,000 requests a day") == 1  # one line, quoted once
    assert '- REST APIs and SQL: "Built REST endpoints' in body  # list marker stripped
    assert "CI/CD" in body


def test_a_good_llm_body_survives_a_subject_that_is_too_long() -> None:
    body = (
        "Hi Ada,\n\nI built a FastAPI service: "
        "https://github.com/asha/todo/blob/abc/app/main.py#L1-L9\n\n"
        "Would you be open to a 10-minute chat about the Backend Engineer Intern role?\n\nAsha"
    )
    long = "Backend Engineer Intern at Acme: FastAPI service, PostgreSQL schema and Docker deploys"
    d = draft_email(FakeLLM(lambda _: {"subject": long, "body": body}), CTX)
    assert d.source == "llm" and d.body == body
    assert d.subject == template_draft(CTX).subject  # only the subject is replaced


def test_proof_check_accepts_a_resume_line_quoted_mid_sentence() -> None:
    line = "Built REST endpoints in FastAPI and PostgreSQL serving 2,000 requests a day"
    ctx = replace(CTX, proofs=[Proof("FastAPI", None, line)])
    body = (
        "Hi Ada,\n\nI'm Asha, applying for the Backend Engineer Intern role at Acme. I have "
        "built REST  endpoints in FastAPI and PostgreSQL serving 2,000 requests a day.\n\n"
        "Would you be open to a short chat?\n\nAsha"
    )
    checks = {c.id: c.ok for c in lint_draft("Backend intern at Acme", body, ctx)}
    assert checks["proof"]  # case and spacing differ, the words are the same


# ---------- claims the sender can't back ----------

CLAIMS_CTX = replace(
    CTX,
    held_skills={"FastAPI", "PostgreSQL", "Docker", "Python"},
    facts="Cut test time by 40% with pytest fixtures. Python service with PostgreSQL.",
)


def test_claims_not_in_the_resume_or_code_are_flagged() -> None:
    body = (
        "Hi Ada,\n\nI'm a senior CS student with 5 years of Python and strong Kubernetes "
        "skills. I cut test time by 40% and served 9,000 users with FastAPI.\n\n"
        "Would you be open to a short chat?\n\nAsha"
    )
    assert unbacked_claims(body, CLAIMS_CTX) == [
        "senior",
        "strong",
        "Kubernetes",
        "5 years",
        "9,000",
    ]
    check = {c.id: c for c in lint_draft("Backend intern at Acme", body, CLAIMS_CTX)}["claims"]
    assert not check.ok and "senior" in check.detail and "9,000" in check.detail


def test_what_the_job_asks_for_and_verbatim_quotes_are_not_claims() -> None:
    body = (
        "Hi Ada,\n\nThe Backend Engineer Intern role at Acme asks for Kubernetes, which you "
        'run at scale. My resume says "Cut test time by 40% with pytest fixtures." and I '
        "built a FastAPI service with PostgreSQL.\n\nWould a 10-minute chat work?\n\nAsha"
    )
    assert unbacked_claims(body, CLAIMS_CTX) == []


def test_template_drafts_make_no_unbacked_claims() -> None:
    d = template_draft(CLAIMS_CTX)
    assert unbacked_claims(d.body, CLAIMS_CTX) == []
