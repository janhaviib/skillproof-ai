import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.repositories import job_repository
from app.schemas.job import (
    EmploymentType,
    ExperienceLevel,
    JobDetail,
    JobFilters,
    JobPage,
    JobSummary,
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


@router.get("/{job_id}", response_model=JobDetail)
def job_detail(job_id: uuid.UUID, db: Annotated[Session, Depends(get_db)]) -> JobDetail:
    job = job_repository.get_job(db, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return JobDetail.model_validate(job)
