"""Import every model here so Alembic autogenerate can see all tables."""

from app.models.job import IngestionRun, Job

__all__ = ["IngestionRun", "Job"]
