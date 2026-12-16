import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.ai.embeddings.embedder import Embedder, get_embedder
from app.ai.retrieval.hybrid import search_jobs
from app.core.config import get_settings
from app.db.session import get_db
from app.repositories import job_repository
from app.schemas.job import (
    EmploymentType,
    ExperienceLevel,
    JobDetail,
    JobFilters,
    JobPage,
    JobSearchHit,
    JobSearchRequest,
    JobSearchResponse,
    JobSummary,
    SearchScores,
    WorkMode,
)

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=JobPage)
def browse_jobs(
    db: Annotated[Session, Depends(get_db)],
    work_mode: Annotated[list[WorkMode] | None, Query()] = None,
    employment_type: Annotated[list[EmploymentType] | None, Query()] = None,
    experience_level: Annotated[list[ExperienceLevel] | None, Query()] = None,
    country: Annotated[str | None, Query(max_length=64)] = None,
    company: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JobPage:
    filters = JobFilters(
        work_mode=work_mode,
        employment_type=employment_type,
        experience_level=experience_level,
        country=country,
        company=company,
    )
    rows, total = job_repository.list_jobs(db, filters, limit, offset)
    return JobPage(
        items=[JobSummary.model_validate(r) for r in rows], total=total, limit=limit, offset=offset
    )


@router.post("/search", response_model=JobSearchResponse)
def search(
    body: JobSearchRequest,
    db: Annotated[Session, Depends(get_db)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
) -> JobSearchResponse:
    """Natural-language job search. `mode` lets you compare keyword, semantic and hybrid."""
    settings = get_settings()
    candidates = search_jobs(
        db,
        embedder,
        body.query,
        body.filters,
        body.limit,
        mode=body.mode,
        candidates_per_retriever=settings.search_candidates_per_retriever,
        rrf_k=settings.rrf_k,
    )
    jobs = job_repository.get_jobs_by_ids(db, [c.job_id for c in candidates])
    items = [
        JobSearchHit(
            job=JobSummary.model_validate(jobs[c.job_id]),
            scores=SearchScores(
                rrf_score=round(c.rrf_score, 6),
                keyword_rank=c.keyword_rank,
                keyword_score=round(c.keyword_score, 4) if c.keyword_score is not None else None,
                semantic_rank=c.semantic_rank,
                semantic_similarity=(
                    round(c.semantic_similarity, 4) if c.semantic_similarity is not None else None
                ),
                matched_by=c.sources,
            ),
        )
        for c in candidates
    ]
    return JobSearchResponse(
        query=body.query,
        mode=body.mode,
        embedding_model=embedder.model_name if body.mode != "keyword" else None,
        items=items,
    )


@router.get("/{job_id}", response_model=JobDetail)
def job_detail(job_id: uuid.UUID, db: Annotated[Session, Depends(get_db)]) -> JobDetail:
    job = job_repository.get_job(db, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return JobDetail.model_validate(job)
