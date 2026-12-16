"""Application settings, read from environment variables (and a local .env file)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _repo_root() -> Path:
    """The folder holding data/: the monorepo root in development, /srv in the image."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "data" / "sources").is_dir():
            return parent
    return here.parents[min(4, len(here.parents) - 1)]


REPO_ROOT = _repo_root()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    app_env: str = "development"
    app_name: str = "SkillProof AI"
    frontend_origin: str = "http://localhost:5173"

    database_url: str = "postgresql+psycopg://skillproof:skillproof@localhost:5432/skillproof"

    # Deployment (Day 7). STATIC_DIR: the built web app (frontend/dist) to serve at "/", so one
    # container serves both; unset in development, where Vite serves it.
    static_dir: Path | None = None
    # Per-IP limits on the endpoints that spend shared quota (GitHub API, the LLM). Off by
    # default; the Docker image turns them on. In-memory, so per instance (we run one).
    rate_limits: bool = False
    analyses_per_hour: int = 6
    agent_messages_per_hour: int = 40
    # memory: per instance, exact (one instance). postgres: shared by every instance.
    rate_limit_backend: Literal["memory", "postgres"] = "memory"
    resumes_per_hour: int = 30
    outreach_per_hour: int = 30  # contact lookups + drafts; each may call GitHub or the LLM
    # Who judges drafts: "llm" (the configured LLM, free on Groq) or "rules" (no model).
    decision_provider: Literal["llm", "rules"] = (
        "llm"  # parsing is local and cheap; this only stops scripted abuse
    )
    # Rankings computed at once (0: no limit). 1 on a 512 MB host: each holds a pool of jobs
    # in memory, and a fractional CPU gains nothing from running them in parallel.
    matching_concurrency: int = 0
    # Requests handled at once (FastAPI runs our sync endpoints in a thread pool; 0: its
    # default of 40). Fewer threads, less memory; extra requests wait their turn.
    max_threads: int = 0
    # Behind a hosting proxy (Hugging Face, Render) the client is the first X-Forwarded-For hop.
    trust_proxy_headers: bool = False

    # Job ingestion
    job_sources_file: Path = REPO_ROOT / "data" / "sources" / "companies.yaml"
    http_timeout_seconds: float = 20.0
    http_max_retries: int = 3

    # Embeddings (Day 2). bge-small-en-v1.5: 384 dims, MIT license, ~67 MB quantized ONNX.
    # "hashing": a deterministic stand-in with no model download, for end-to-end tests and
    # offline demos. Search quality is poor with it; never use it in production.
    embedding_backend: Literal["fastembed", "hashing"] = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimensions: int = 384
    # BGE's recommended instruction for short search queries (passages get no prefix).
    embedding_query_prefix: str = "Represent this sentence for searching relevant passages: "
    embedding_batch_size: int = 64
    embedding_cache_dir: Path = Path.home() / ".cache" / "fastembed"
    warm_embedding_model: bool = True  # load the model when the API starts
    # ONNX threads (empty: one per core). 1 on small hosts: less memory, and a 0.1-CPU free
    # instance gains nothing from more.
    embedding_threads: int | None = None
    embedding_low_memory: bool = False  # true on 512 MB hosts: see FastEmbedEmbedder

    # Search
    search_candidates_per_retriever: int = 50  # top-K taken from keyword and from vector search
    rrf_k: int = 60  # reciprocal rank fusion constant (60 is the value from the original paper)

    # GitHub (Day 3). A token is optional: it raises the API limit from 60 to 5,000 requests/hour.
    github_token: str | None = None
    analysis_max_repos: int = 6
    analysis_max_source_files: int = 12  # per repository, sent to the LLM
    analysis_max_file_bytes: int = 40_000
    analysis_max_total_bytes: int = 150_000  # per repository: caps LLM cost

    # LLM. Provider-neutral interface with two implementations:
    # - "groq" (default, free: no card, ~1,000 requests/day) and "ollama" (free, runs on your
    #   own computer) through one OpenAI-compatible adapter;
    # - "anthropic" (Claude, paid) through the official SDK.
    # Leave the model/URL empty to get the provider's default (PROVIDER_DEFAULTS).
    llm_provider: Literal["groq", "ollama", "openai_compatible", "anthropic"] = "groq"
    llm_model: str = ""
    llm_base_url: str = ""
    # Key for OpenAI-compatible providers (Groq). GROQ_API_KEY works too. Never commit it.
    llm_api_key: str = Field(
        default="", validation_alias=AliasChoices("llm_api_key", "groq_api_key")
    )
    # Extraction is a focused task, so effort starts low; raise it only if evals show gains.
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "low"
    llm_max_tokens: int = 16000
    # Most tokens one request may use, prompt + answer room (0: no limit). Free tiers count
    # both against a per-minute limit; Groq's default (set below) keeps requests under 8,000.
    llm_request_token_budget: int = 0

    # Career agent (Day 5). Multi-step tool use benefits from more thinking than extraction.
    agent_model: str = ""  # empty: same as llm_model
    agent_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    agent_max_tokens: int = 16000
    # Model calls per user message. A safety bound on cost, far above what a normal question
    # needs (2-5); when reached, the agent is told to answer with what it already has.
    agent_max_steps: int = 10

    @field_validator("database_url", mode="before")
    @classmethod
    def _psycopg_driver(cls, url: object) -> object:
        """Accept the URLs hosts hand out (postgres://, postgresql://) and use psycopg 3."""
        if isinstance(url, str):
            for prefix in ("postgres://", "postgresql://"):
                if url.startswith(prefix):
                    return "postgresql+psycopg://" + url.removeprefix(prefix)
        return url

    @model_validator(mode="after")
    def _provider_defaults(self) -> "Settings":
        base_url, model = PROVIDER_DEFAULTS[self.llm_provider]
        self.llm_base_url = self.llm_base_url or base_url
        self.llm_model = self.llm_model or model
        self.agent_model = self.agent_model or self.llm_model
        if self.llm_provider in FREE_TIER_PROVIDERS:
            # Groq's free tier allows 8,000 tokens per minute and counts a whole request
            # (prompt + max_tokens) at once. Explicit settings in .env always win.
            free_tier = {
                "llm_request_token_budget": 7_000,
                # ~3,500 tokens of code per repository, leaving room for prompt and answer
                "analysis_max_total_bytes": 12_000,
                # less hidden reasoning per step: fewer tokens against the per-minute limit
                "agent_effort": "low",
            }
            for name, value in free_tier.items():
                if name not in self.model_fields_set:
                    setattr(self, name, value)
        return self


# provider -> (base URL, default model)
PROVIDER_DEFAULTS: dict[str, tuple[str, str]] = {
    "groq": ("https://api.groq.com/openai/v1", "openai/gpt-oss-120b"),
    "ollama": ("http://localhost:11434/v1", "qwen3:4b"),
    "openai_compatible": ("", ""),
    "anthropic": ("", "claude-opus-5-5"),
}
FREE_TIER_PROVIDERS = {"groq"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
