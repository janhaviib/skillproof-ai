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


class JobSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500, examples=["python backend internship"])
    filters: JobFilters = Field(default_factory=JobFilters)
    limit: int = Field(default=20, ge=1, le=50)
    mode: Literal["hybrid", "keyword", "semantic"] = "hybrid"


class SearchScores(BaseModel):
    """Why a job ranked where it did. Every number comes from the retrievers, nothing invented."""

    rrf_score: float
    keyword_rank: int | None
    keyword_score: float | None
    semantic_rank: int | None
    semantic_similarity: float | None
    matched_by: list[str]


class JobSearchHit(BaseModel):
    job: JobSummary
    scores: SearchScores


class JobSearchResponse(BaseModel):
    query: str
    mode: str
    embedding_model: str | None
    items: list[JobSearchHit]
