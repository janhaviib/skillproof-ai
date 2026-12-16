"""Supervised outreach: find public contacts for a job, draft an email grounded in proof,
review edits. Nothing is sent from here; the browser opens the user's own mail client."""

import functools
import logging
from collections.abc import Iterator
from dataclasses import asdict
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.profiles import llm_dependency
from app.api.v1.resume import profile_from_analysis
from app.core.config import get_settings
from app.core.rate_limit import rate_limit
from app.db.session import get_db
from app.integrations.github.client import GitHubClient
from app.integrations.llm.base import LLMClient
from app.models.job import Job, JobSkill
from app.modules.job_intelligence.ingest import BoardConfig, load_board_configs
from app.modules.matching.ranker import STATUS_ORDER, CandidateSkills, load_candidate
from app.modules.outreach.contacts import (
    cached_github_people,
    company_domains,
    email_patterns,
    emails_in_posting,
    work_contacts,
)
from app.modules.outreach.decide import Decision, Judge, LLMJudge
from app.modules.outreach.draft import (
    Check,
    DraftContext,
    Proof,
    draft_email,
    review_draft,
)
from app.modules.resume.profile import candidate_from_resume, merge_candidates
from app.schemas.outreach import (
    CheckOut,
    ContactIn,
    ContactOut,
    ContactsRequest,
    ContactsResponse,
    DecisionOut,
    DraftRequest,
    DraftResponse,
    ProofOut,
    ReviewRequest,
    ReviewResponse,
    SenderIn,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/outreach", tags=["outreach"])
_limit = Depends(rate_limit("outreach", "outreach_per_hour"))

NOTICE = (
    "Public sources only: addresses the company published, and people who chose to publish "
    "theirs on GitHub. Pattern guesses are unverified. Write to one or two people per "
    "company, only about a role that fits you, and stop if they don't reply after one "
    "follow-up."
)


def llm_for_drafts() -> LLMClient | None:
    return llm_dependency()


def judge_dependency() -> Judge | None:
    if get_settings().decision_provider != "llm":
        return None
    llm = llm_dependency()
    return LLMJudge(llm) if llm is not None else None


def github_dependency() -> Iterator[GitHubClient]:
    settings = get_settings()
    with httpx.Client(timeout=settings.http_timeout_seconds) as http:
        yield GitHubClient(http, settings.github_token)


@functools.cache
def _boards() -> dict[tuple[str, str], BoardConfig]:
    try:
        configs = load_board_configs(get_settings().job_sources_file)
    except OSError:
        return {}
    return {(b.source, b.slug): b for b in configs}


def _job(db: Session, job_id: object) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "job not found")
    return job


@router.post("/contacts", response_model=ContactsResponse, dependencies=[_limit])
def contacts(
    body: ContactsRequest,
    db: Annotated[Session, Depends(get_db)],
    gh: Annotated[GitHubClient, Depends(github_dependency)],
) -> ContactsResponse:
    job = _job(db, body.job_id)
    board = _boards().get((job.source, job.company_slug))
    domains = company_domains(job, body.domain or (board.domain if board else None))
    found = emails_in_posting(job.description or "", job.company_name)
    org = board.github_org if board else None
    if org:
        found += work_contacts(cached_github_people(gh, org), domains)
    if body.person and domains:
        found += email_patterns(body.person.first_name, body.person.last_name, domains[0])
    unique = list({c.email: c for c in reversed(found)}.values())[::-1]  # first source wins
    return ContactsResponse(
        company=job.company_name,
        domains=domains,
        github_org=org,
        contacts=[ContactOut(**asdict(c)) for c in unique],
        notice=NOTICE,
    )


def _candidate(db: Session, sender: SenderIn) -> CandidateSkills:
    candidate: CandidateSkills | None = None
    if sender.github_login:
        candidate = load_candidate(db, sender.github_login)
        if candidate is None:
            raise HTTPException(404, "GitHub profile not analysed yet")
    if sender.resume is not None:
        from_resume = candidate_from_resume(profile_from_analysis(sender.resume))
        candidate = merge_candidates(candidate, from_resume) if candidate else from_resume
    assert candidate is not None  # SenderIn requires one of the two
    return candidate


def _context(db: Session, job: Job, contact: ContactIn, sender: SenderIn | None) -> DraftContext:
    proofs: list[Proof] = []
    job_says: list[str] = []
    held_skills: set[str] = set()
    facts: list[str] = []
    if sender is not None:
        candidate = _candidate(db, sender)
        held = candidate.held
        held_skills = set(held)
        facts = [candidate.profile_text, *(h.quote for h in held.values() if h.quote)]
        if sender.resume is not None:
            facts.append(sender.resume.summary)
        skills = db.scalars(select(JobSkill).where(JobSkill.job_id == job.id))
        ranked = sorted(
            (js for js in skills if js.skill_name in held),
            key=lambda js: (
                js.importance != "required",
                STATUS_ORDER.index(held[js.skill_name].status),
                js.skill_name,
            ),
        )
        for js in ranked:
            h = held[js.skill_name]
            url = h.evidence_url if h.status in {"demonstrated", "detected", "implied"} else None
            if url or h.quote:
                proofs.append(Proof(js.skill_name, url, None if url else h.quote))
                job_says.append(js.snippet)
    return DraftContext(
        sender_name=sender.name if sender else "",
        job_title=job.title,
        company=job.company_name,
        contact_name=contact.name,
        contact_role=contact.role,
        proofs=proofs[:4],
        job_says=job_says[:4],
        held_skills=held_skills,
        facts=" ".join(facts),
    )


def _review_out(checks: list[Check], decision: Decision) -> dict[str, Any]:
    return {
        "checks": [CheckOut(**asdict(c)) for c in checks],
        "decision": DecisionOut(**asdict(decision)),
    }


@router.post("/draft", response_model=DraftResponse, dependencies=[_limit])
def draft(
    body: DraftRequest,
    db: Annotated[Session, Depends(get_db)],
    llm: Annotated[LLMClient | None, Depends(llm_for_drafts)],
    judge: Annotated[Judge | None, Depends(judge_dependency)],
) -> DraftResponse:
    job = _job(db, body.job_id)
    ctx = _context(db, job, body.contact, body.sender)
    if not ctx.proofs:
        raise HTTPException(
            422, "nothing in your profile matches this job's skills yet, so there's no proof "
            "to show; pick a better-matching job",
        )  # fmt: skip
    d = draft_email(llm, ctx)
    checks, decision = review_draft(judge, d.subject, d.body, ctx)
    return DraftResponse(
        subject=d.subject,
        body=d.body,
        source=d.source,
        proofs=[ProofOut(**asdict(p)) for p in ctx.proofs],
        **_review_out(checks, decision),
    )


@router.post("/review", response_model=ReviewResponse, dependencies=[_limit])
def review(
    body: ReviewRequest,
    db: Annotated[Session, Depends(get_db)],
    judge: Annotated[Judge | None, Depends(judge_dependency)],
) -> ReviewResponse:
    job = _job(db, body.job_id)
    ctx = _context(db, job, body.contact, body.sender)
    checks, decision = review_draft(judge, body.subject, body.body, ctx)
    return ReviewResponse(**_review_out(checks, decision))
