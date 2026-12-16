from typing import Literal

from pydantic import BaseModel

from app.schemas.job import JobSummary

TargetLevel = Literal["intern", "entry", "mid", "senior"]
JobFunction = Literal["engineering", "data", "design", "product", "business", "other"]


class MatchedSkillOut(BaseModel):
    skill: str
    importance: Literal["required", "preferred"]
    your_status: Literal["demonstrated", "detected", "described", "implied", "listed"]
    implied_by: str | None
    your_evidence: str | None  # permalink into your code
    your_quote: str | None = None  # the resume line that shows it
    job_says: str  # the job's own words


class MissingSkillOut(BaseModel):
    skill: str
    importance: Literal["required", "preferred"]
    job_says: str


class ScoreBreakdown(BaseModel):
    skills: float
    semantic: float
    level: float
    freshness: float
    weights: dict[str, float]
    semantic_similarity: float | None  # raw cosine similarity, before rescaling


class JobMatch(BaseModel):
    job: JobSummary
    score: float  # 0-100
    breakdown: ScoreBreakdown
    reasons: list[str]
    matched: list[MatchedSkillOut]
    missing_required: list[MissingSkillOut]
    missing_preferred: list[MissingSkillOut]
    similar_postings: int  # near-duplicates folded into this result


class MatchResponse(BaseModel):
    github_login: str
    target_level: TargetLevel
    functions: list[JobFunction]
    profile_skills: int
    jobs_scored: int
    items: list[JobMatch]


class GapExample(BaseModel):
    title: str
    company: str
    job_says: str


class SkillGapOut(BaseModel):
    skill: str
    category: str
    kind: Literal["learn", "strengthen"]
    current_status: str | None
    avg_score_gain: float
    required_in: int
    preferred_in: int
    examples: list[GapExample]


class SkillGapResponse(BaseModel):
    github_login: str
    target_level: TargetLevel
    jobs_considered: int
    gaps: list[SkillGapOut]
