"""Job matches and skill gaps for an analysed GitHub profile."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import Embedder, get_embedder
from app.db.session import get_db
from app.modules.matching.gaps import skill_gaps
from app.modules.matching.ranker import (
    WEIGHTS,
    CandidateSkills,
    ScoredJob,
    explain,
    load_candidate,
    rank_jobs,
)
from app.schemas.job import JobFilters, JobSummary, WorkMode
from app.schemas.matching import (
    GapExample,
    JobFunction,
    JobMatch,
    MatchedSkillOut,
    MatchResponse,
    MissingSkillOut,
    ScoreBreakdown,
    SkillGapOut,
    SkillGapResponse,
    TargetLevel,
)

router = APIRouter(prefix="/profiles", tags=["matching"])


def _candidate(db: Session, login: str) -> CandidateSkills:
    candidate = load_candidate(db, login)
    if candidate is None:
        raise HTTPException(404, "profile not found; POST /api/v1/profiles/github first")
    return candidate


def to_out(s: ScoredJob) -> JobMatch:
    return JobMatch(
        job=JobSummary.model_validate(s.job),
        score=s.score,
        breakdown=ScoreBreakdown(
            **s.components, weights=WEIGHTS, semantic_similarity=s.semantic_similarity
        ),
        reasons=explain(s),
        matched=[
            MatchedSkillOut(
                skill=m.skill,
                importance=m.importance,
                your_status=m.your_status,  # type: ignore[arg-type]
                implied_by=m.via,
                your_evidence=m.your_evidence,
                your_quote=m.your_quote,
                job_says=m.job_snippet,
            )
            for m in s.matched
        ],  # fmt: skip
        missing_required=[
            MissingSkillOut(skill=m.skill, importance="required", job_says=m.job_snippet)
            for m in s.missing
            if m.importance == "required"
        ],
        missing_preferred=[
            MissingSkillOut(skill=m.skill, importance="preferred", job_says=m.job_snippet)
            for m in s.missing
            if m.importance == "preferred"
        ],
        similar_postings=len(s.similar_postings),
    )


@router.get("/{login}/matches", response_model=MatchResponse)
def matches(
    login: str,
    db: Annotated[Session, Depends(get_db)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    level: TargetLevel = "intern",
    country: Annotated[str | None, Query(max_length=64)] = None,
    work_mode: Annotated[list[WorkMode] | None, Query()] = None,
    functions: Annotated[list[JobFunction] | None, Query()] = None,
    query: Annotated[
        str | None, Query(max_length=300, description="e.g. 'backend, payments'")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> MatchResponse:
    candidate = _candidate(db, login)
    funcs = tuple(functions or ("engineering", "data"))
    ranked, scored = rank_jobs(
        db, candidate, embedder, JobFilters(country=country, work_mode=work_mode), level,
        query=query, functions=funcs,
    )  # fmt: skip
    return MatchResponse(
        github_login=candidate.login,
        target_level=level,
        functions=list(funcs),
        profile_skills=len(candidate.held),
        jobs_scored=scored,
        items=[to_out(s) for s in ranked[:limit]],
    )


@router.get("/{login}/skill-gaps", response_model=SkillGapResponse)
def gaps(
    login: str,
    db: Annotated[Session, Depends(get_db)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    level: TargetLevel = "intern",
    country: Annotated[str | None, Query(max_length=64)] = None,
    work_mode: Annotated[list[WorkMode] | None, Query()] = None,
    functions: Annotated[list[JobFunction] | None, Query()] = None,
    top: Annotated[
        int, Query(ge=5, le=100, description="how many best matches to learn from")
    ] = 30,
    limit: Annotated[int, Query(ge=1, le=30)] = 10,
) -> SkillGapResponse:
    candidate = _candidate(db, login)
    ranked, _ = rank_jobs(
        db, candidate, embedder, JobFilters(country=country, work_mode=work_mode), level,
        functions=tuple(functions or ("engineering", "data")),
    )  # fmt: skip
    considered = ranked[:top]
    return SkillGapResponse(
        github_login=candidate.login,
        target_level=level,
        jobs_considered=len(considered),
        gaps=[
            SkillGapOut(
                skill=g.skill,
                category=g.category,
                kind=g.kind,  # type: ignore[arg-type]
                current_status=g.current_status,
                avg_score_gain=g.avg_score_gain,
                required_in=g.required_in,
                preferred_in=g.preferred_in,
                examples=[GapExample(title=t, company=c, job_says=q) for t, c, q in g.example_jobs],
            )
            for g in skill_gaps(considered, candidate.held, limit)
        ],  # fmt: skip
    )
