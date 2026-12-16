import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

GITHUB_LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
REPO_NAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")


class AnalyseGitHubRequest(BaseModel):
    username: str = Field(examples=["janhaviib"])
    repos: list[str] | None = Field(
        default=None,
        max_length=10,
        description="Analyse only these repos (owner/name, owned by username)",
    )
    max_repos: int = Field(default=6, ge=1, le=10)
    use_llm: bool = True

    @field_validator("username")
    @classmethod
    def valid_login(cls, v: str) -> str:
        if not GITHUB_LOGIN.match(v):
            raise ValueError("not a valid GitHub username")
        return v.lower()

    @model_validator(mode="after")
    def repos_belong_to_user(self) -> "AnalyseGitHubRequest":
        for name in self.repos or []:
            if not REPO_NAME.match(name):
                raise ValueError(f"not a repository name: {name!r}")
            if name.split("/")[0].lower() != self.username:
                raise ValueError(f"{name} is not owned by {self.username}")
        return self


class AnalysisRunOut(BaseModel):
    id: uuid.UUID
    github_login: str
    status: str
    use_llm: bool
    llm_model: str | None
    prompt_version: str | None
    input_tokens: int
    output_tokens: int
    stats: dict[str, Any]
    error_message: str | None
    created_at: datetime
    finished_at: datetime | None


class EvidenceOut(BaseModel):
    id: uuid.UUID  # cite as [evidence:<id>]
    repository: str
    path: str
    line_start: int
    line_end: int
    evidence_type: str
    permalink: str
    excerpt: str
    status: Literal["detected", "demonstrated"]
    extractor: Literal["rules", "llm"]
    rationale: str
    confidence: float


class SkillOut(BaseModel):
    name: str
    category: str
    status: Literal["detected", "demonstrated"]
    confidence: float
    repositories: list[str]
    evidence: list[EvidenceOut]


class RepositoryOut(BaseModel):
    full_name: str
    html_url: str
    summary: str | None
    primary_language: str | None
    analysed_commit_sha: str | None
    analysed_at: datetime | None


class ProfileOut(BaseModel):
    github_login: str
    repositories: list[RepositoryOut]
    demonstrated: list[SkillOut]
    detected: list[SkillOut]
    ai_reading: bool = Field(
        default=False, description="The AI is still reading repositories; skills may improve"
    )
