"""Application settings, read from environment variables (and a local .env file)."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    app_env: str = "development"
    app_name: str = "SkillProof AI"
    frontend_origin: str = "http://localhost:5173"

    database_url: str = "postgresql+psycopg://skillproof:skillproof@localhost:5432/skillproof"

    # Job ingestion
    job_sources_file: Path = REPO_ROOT / "data" / "sources" / "companies.yaml"
    http_timeout_seconds: float = 20.0
    http_max_retries: int = 3

    # Embeddings (Day 2). bge-small-en-v1.5: 384 dims, MIT license, ~67 MB quantized ONNX.
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimensions: int = 384
    # BGE's recommended instruction for short search queries (passages get no prefix).
    embedding_query_prefix: str = "Represent this sentence for searching relevant passages: "
    embedding_batch_size: int = 64
    embedding_cache_dir: Path = Path.home() / ".cache" / "fastembed"

    # Search
    search_candidates_per_retriever: int = 50  # top-K taken from keyword and from vector search
    rrf_k: int = 60  # reciprocal rank fusion constant (60 is the value from the original paper)


@lru_cache
def get_settings() -> Settings:
    return Settings()
