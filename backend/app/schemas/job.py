"""API request/response shapes for jobs."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

WorkMode = Literal["remote", "hybrid", "onsite", "unknown"]
EmploymentType = Literal["full_time", "internship", "contract", "part_time", "unknown"]
ExperienceLevel = Literal["intern", "entry", "mid", "senior", "unknown"]


class JobSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    company_name: str
    location: str | None
    country: str | None
    work_mode: str
    employment_type: str
    experience_level: str
    experience_min_years: int | None
    posted_at: datetime | None
    source: str
    source_url: str


class JobDetail(JobSummary):
    description: str
    apply_url: str | None
    department: str | None
    experience_max_years: int | None
    status: str
    last_seen_at: datetime


class JobPage(BaseModel):
    items: list[JobSummary]
    total: int
    limit: int
    offset: int


class JobFilters(BaseModel):
    work_mode: list[WorkMode] | None = None
    employment_type: list[EmploymentType] | None = None
    experience_level: list[ExperienceLevel] | None = None
    country: str | None = Field(default=None, max_length=64)
    company: str | None = Field(default=None, max_length=200)
