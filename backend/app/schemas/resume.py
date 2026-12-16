"""Resume analysis and matching. The client sends the analysis back for matching, so nothing
about a resume is kept on the server between requests."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.job import JobSummary, WorkMode
from app.schemas.matching import JobFunction, TargetLevel

ResumeStatus = Literal["described", "listed"]


class ResumeSkillOut(BaseModel):
    name: str = Field(max_length=100)
    status: ResumeStatus
    quote: str = Field(max_length=300)  # the resume line, contact details removed
    section: str = Field(max_length=32)


class CheckOut(BaseModel):
    id: str
    label: str
    ok: bool
    detail: str


class ResumeAnalysis(BaseModel):
    skills: list[ResumeSkillOut] = Field(max_length=150)
    sections: list[str] = Field(default_factory=list, max_length=20)
    github_login: str | None = Field(default=None, max_length=39)
    checks: list[CheckOut] = Field(default_factory=list, max_length=20)
    word_count: int = 0
    summary: str = Field(default="", max_length=2000)

    @field_validator("skills")
    @classmethod
    def _known_skills_only(cls, skills: list[ResumeSkillOut]) -> list[ResumeSkillOut]:
        from app.modules.skill_evidence.catalogue import CATALOGUE

        return [s for s in skills if s.name in CATALOGUE]


class ResumeMatchRequest(BaseModel):
    resume: ResumeAnalysis
    github_login: str | None = Field(
        default=None, max_length=39, description="merge with an analysed GitHub profile"
    )
    level: TargetLevel = "intern"
    country: str | None = Field(default=None, max_length=64)
    work_mode: list[WorkMode] | None = None
    functions: list[JobFunction] | None = None
    query: str | None = Field(default=None, max_length=300)
    limit: int = Field(default=20, ge=1, le=50)


class ResumeFitRequest(BaseModel):
    resume: ResumeAnalysis
    job_id: uuid.UUID


class FitSkillOut(BaseModel):
    skill: str
    importance: str
    your_status: str
    your_line: str | None


class SuggestionOut(BaseModel):
    kind: Literal["missing", "show", "name_it"]
    skill: str
    importance: str
    job_says: str
    advice: str
    your_line: str | None


class ResumeFitResponse(BaseModel):
    job: JobSummary
    coverage: float
    required_covered: int
    required_total: int
    matched: list[FitSkillOut]
    suggestions: list[SuggestionOut]
