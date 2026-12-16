"""Candidate profiles from GitHub. Analysis is slow (GitHub + LLM), so it runs in the
background: POST returns 202 with an id, and the client polls GET /analysis/{id}."""

import logging
import uuid
from typing import Annotated

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.rate_limit import rate_limit
from app.db.session import SessionLocal, get_db
from app.integrations.github.client import GitHubClient
from app.integrations.llm.base import LLMClient
from app.integrations.llm.factory import get_llm
from app.models.profile import AnalysisRun, Candidate
from app.modules.developer_intelligence.analyze import get_or_create_candidate, run_analysis
from app.repositories.profile_repository import get_profile
from app.schemas.profile import AnalyseGitHubRequest, AnalysisRunOut, ProfileOut

logger = logging.getLogger(__name__)
router = APIRouter(tags=["profiles"])


def llm_dependency() -> LLMClient | None:
    """Overridable in tests. None when the provider can't be built (e.g. no SDK credentials)."""
    try:
        return get_llm()
    except Exception:  # noqa: BLE001
        logger.warning("LLM unavailable; analysis will be rules-only", exc_info=True)
        return None


def make_http_client() -> httpx.Client:
    """Separate function so tests can swap in a fake GitHub (httpx.MockTransport)."""
    return httpx.Client(timeout=get_settings().http_timeout_seconds, follow_redirects=True)


def run_in_background(run_id: uuid.UUID, req: AnalyseGitHubRequest, llm: LLMClient | None) -> None:
    with make_http_client() as http, SessionLocal() as db:
        gh = GitHubClient(http, get_settings().github_token)
        run_analysis(db, run_id, gh, llm if req.use_llm else None, req.repos, req.max_repos)


def _run_out(run: AnalysisRun, login: str) -> AnalysisRunOut:
    return AnalysisRunOut(
        id=run.id, github_login=login, status=run.status, use_llm=run.use_llm,
        llm_model=run.llm_model, prompt_version=run.prompt_version,
        input_tokens=run.input_tokens, output_tokens=run.output_tokens, stats=run.stats or {},
        error_message=run.error_message, created_at=run.created_at, finished_at=run.finished_at,
    )  # fmt: skip


@router.post(
    "/profiles/github",
    response_model=AnalysisRunOut,
    status_code=202,
    dependencies=[Depends(rate_limit("analysis", "analyses_per_hour"))],
)
def analyse_github(
    req: AnalyseGitHubRequest,
    background: BackgroundTasks,
    db: Annotated[Session, Depends(get_db)],
    llm: Annotated[LLMClient | None, Depends(llm_dependency)],
) -> AnalysisRunOut:
    candidate = get_or_create_candidate(db, req.username)
    use_llm = req.use_llm and llm is not None
    run = AnalysisRun(candidate_id=candidate.id, status="pending", use_llm=use_llm, stats={})
    db.add(run)
    db.commit()
    db.refresh(run)
    background.add_task(run_in_background, run.id, req.model_copy(update={"use_llm": use_llm}), llm)
    return _run_out(run, candidate.github_login)


@router.get("/analysis/{run_id}", response_model=AnalysisRunOut)
def get_analysis(run_id: uuid.UUID, db: Annotated[Session, Depends(get_db)]) -> AnalysisRunOut:
    run = db.get(AnalysisRun, run_id)
    if run is None:
        raise HTTPException(404, "analysis not found")
    candidate = db.get(Candidate, run.candidate_id)
    assert candidate is not None
    return _run_out(run, candidate.github_login)


@router.get("/profiles/{login}/skills", response_model=ProfileOut)
def profile_skills(login: str, db: Annotated[Session, Depends(get_db)]) -> ProfileOut:
    profile = get_profile(db, login)
    if profile is None:
        raise HTTPException(404, "profile not found; POST /api/v1/profiles/github first")
    return profile
