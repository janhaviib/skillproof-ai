"""Import every model here so Alembic autogenerate can see all tables."""

from app.models.agent import AgentConversation, AgentMemory, AgentMessage
from app.models.job import IngestionRun, Job, JobEmbedding, JobSkill
from app.models.profile import (
    AnalysisRun,
    Candidate,
    Repository,
    RepositoryEvidence,
    Skill,
    SkillEvidence,
)

__all__ = [
    "AgentConversation",
    "AgentMemory",
    "AgentMessage",
    "AnalysisRun",
    "Candidate",
    "IngestionRun",
    "Job",
    "JobEmbedding",
    "JobSkill",
    "Repository",
    "RepositoryEvidence",
    "Skill",
    "SkillEvidence",
]
