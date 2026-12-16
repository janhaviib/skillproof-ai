"""Resume upload and matching. Stateless: the uploaded file is read in memory and dropped;
matching takes the analysis back from the client, so nothing about a resume is stored."""

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import Embedder, get_embedder
from app.api.v1.matching import to_out
from app.core.rate_limit import rate_limit
from app.db.session import get_db
from app.modules.matching.ranker import load_candidate, rank_jobs
from app.modules.resume.fit import job_fit
from app.modules.resume.parse import MAX_BYTES, ResumeError, extract_text
from app.modules.resume.profile import (
    ResumeProfile,
    ResumeSkill,
    candidate_from_resume,
    merge_candidates,
    resume_profile,
)
from app.schemas.job import JobFilters, JobSummary
from app.schemas.matching import MatchResponse
from app.schemas.resume import (
    FitSkillOut,
    ResumeAnalysis,
    ResumeFitRequest,
    ResumeFitResponse,
    ResumeMatchRequest,
    SuggestionOut,
)

router = APIRouter(prefix="/resume", tags=["resume"])
_limit = Depends(rate_limit("resume", "resumes_per_hour"))


def profile_from_analysis(r: ResumeAnalysis) -> ResumeProfile:
    """The analysis the client sent back, as the module's dataclass."""
    return ResumeProfile(
        skills=[ResumeSkill(s.name, s.status, s.quote, s.section) for s in r.skills],
        sections=r.sections,
        github_login=r.github_login,
        checks=[],
        word_count=r.word_count,
        summary=r.summary,
    )


@router.post("/analyze", response_model=ResumeAnalysis, dependencies=[_limit])
async def analyze(file: Annotated[UploadFile, File()]) -> ResumeAnalysis:
    data = await file.read(MAX_BYTES + 1)
    try:
        text = extract_text(file.filename or "", data)
    except ResumeError as e:
        raise HTTPException(e.status, str(e)) from e
    profile = resume_profile(text)
    return ResumeAnalysis.model_validate(
        {**asdict(profile), "skills": [asdict(s) for s in profile.skills]}
    )


@router.post("/matches", response_model=MatchResponse, dependencies=[_limit])
def matches(
    body: ResumeMatchRequest,
    db: Annotated[Session, Depends(get_db)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
) -> MatchResponse:
    candidate = candidate_from_resume(profile_from_analysis(body.resume))
    if body.github_login:
        github = load_candidate(db, body.github_login)
        if github is None:
            raise HTTPException(404, "GitHub profile not analysed yet")
        candidate = merge_candidates(github, candidate)
    funcs = tuple(body.functions or ("engineering", "data"))
    filters = JobFilters(country=body.country, work_mode=body.work_mode)
    ranked, scored = rank_jobs(
        db, candidate, embedder, filters, body.level, query=body.query, functions=funcs
    )
    return MatchResponse(
        github_login=candidate.login,
        target_level=body.level,
        functions=list(funcs),
        profile_skills=len(candidate.held),
        jobs_scored=scored,
        items=[to_out(s) for s in ranked[: body.limit]],
    )


@router.post("/fit", response_model=ResumeFitResponse, dependencies=[_limit])
def fit(body: ResumeFitRequest, db: Annotated[Session, Depends(get_db)]) -> ResumeFitResponse:
    result = job_fit(db, profile_from_analysis(body.resume), body.job_id)
    if result is None:
        raise HTTPException(404, "job not found")
    return ResumeFitResponse(
        job=JobSummary.model_validate(result.job),
        coverage=result.coverage,
        required_covered=result.required_covered,
        required_total=result.required_total,
        matched=[FitSkillOut(**asdict(m)) for m in result.matched],
        suggestions=[SuggestionOut(**asdict(s)) for s in result.suggestions],  # type: ignore[arg-type]
    )
