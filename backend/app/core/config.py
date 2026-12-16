"""Application settings, read from environment variables (and a local .env file)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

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
    warm_embedding_model: bool = True  # load the model when the API starts

    # Search
    search_candidates_per_retriever: int = 50  # top-K taken from keyword and from vector search
    rrf_k: int = 60  # reciprocal rank fusion constant (60 is the value from the original paper)

    # GitHub (Day 3). A token is optional: it raises the API limit from 60 to 5,000 requests/hour.
    github_token: str | None = None
    analysis_max_repos: int = 6
    analysis_max_source_files: int = 12  # per repository, sent to the LLM
    analysis_max_file_bytes: int = 40_000
    analysis_max_total_bytes: int = 150_000  # per repository: caps LLM cost

    # LLM (Day 3). Provider-neutral interface; "anthropic" is the implemented provider.
    llm_provider: str = "anthropic"
    llm_model: str = "claude-opus-5-5"
    # Extraction is a focused task, so effort starts low; raise it only if evals show gains.
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "low"
    llm_max_tokens: int = 16000

    # Career agent (Day 5). Multi-step tool use benefits from more thinking than extraction.
    agent_model: str = "claude-opus-5-5"
    agent_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    agent_max_tokens: int = 16000
    # Model calls per user message. A safety bound on cost, far above what a normal question
    # needs (2-5); when reached, the agent is told to answer with what it already has.
    agent_max_steps: int = 10


@lru_cache
def get_settings() -> Settings:
    return Settings()
