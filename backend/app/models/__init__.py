"""Import every model here so Alembic autogenerate can see all tables."""

from app.models.job import IngestionRun, Job, JobEmbedding
from app.models.profile import (
    AnalysisRun,
    Candidate,
    Repository,
    RepositoryEvidence,
    Skill,
    SkillEvidence,
)

__all__ = [
    "AnalysisRun",
    "Candidate",
    "IngestionRun",
    "Job",
    "JobEmbedding",
    "Repository",
    "RepositoryEvidence",
    "Skill",
    "SkillEvidence",
]
