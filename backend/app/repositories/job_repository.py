"""Database queries for jobs. Routers and services call these instead of writing SQL inline."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.job import Job
from app.schemas.job import JobFilters


def _filtered(filters: JobFilters) -> Any:
    stmt = select(Job).where(Job.status == "active")
    if filters.work_mode:
        stmt = stmt.where(Job.work_mode.in_(filters.work_mode))
    if filters.employment_type:
        stmt = stmt.where(Job.employment_type.in_(filters.employment_type))
    if filters.experience_level:
        stmt = stmt.where(Job.experience_level.in_(filters.experience_level))
    if filters.country:
        stmt = stmt.where(func.lower(Job.country) == filters.country.lower())
    if filters.company:
        # Escape LIKE wildcards so user input is matched literally ("%" means a percent sign).
        escaped = filters.company.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(Job.company_name.ilike(f"%{escaped}%", escape="\\"))
    return stmt


def list_jobs(db: Session, filters: JobFilters, limit: int, offset: int) -> tuple[list[Job], int]:
    stmt = _filtered(filters)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(Job.posted_at.desc().nulls_last(), Job.id).limit(limit).offset(offset)
    ).all()
    return list(rows), total


def get_job(db: Session, job_id: uuid.UUID) -> Job | None:
    return db.get(Job, job_id)
