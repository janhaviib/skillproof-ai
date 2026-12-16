"""Outreach: contacts from public sources, drafts and their review."""

import uuid

from pydantic import BaseModel, Field, model_validator

from app.schemas.resume import ResumeAnalysis


class PersonIn(BaseModel):
    first_name: str = Field(min_length=1, max_length=60)
    last_name: str = Field(default="", max_length=60)


class ContactsRequest(BaseModel):
    job_id: uuid.UUID
    domain: str | None = Field(default=None, max_length=100, pattern=r"^[A-Za-z0-9.-]+\.[a-z]+$")
    person: PersonIn | None = None


class ContactOut(BaseModel):
    name: str | None
    email: str
    role: str
    source: str
    source_url: str | None
    verified: bool
    note: str


class ContactsResponse(BaseModel):
    company: str
    domains: list[str]
    github_org: str | None
    contacts: list[ContactOut]
    notice: str


class SenderIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    github_login: str | None = Field(default=None, max_length=39)
    resume: ResumeAnalysis | None = None

    @model_validator(mode="after")
    def _needs_proof(self) -> "SenderIn":
        if not self.github_login and not self.resume:
            raise ValueError("add a GitHub login or a resume, so the email can show proof")
        return self


class ContactIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    role: str = Field(default="unknown", pattern="^(recruiting|leadership|engineering|unknown)$")


class DraftRequest(BaseModel):
    job_id: uuid.UUID
    contact: ContactIn = Field(default_factory=ContactIn)
    sender: SenderIn


class ReviewRequest(BaseModel):
    job_id: uuid.UUID
    subject: str = Field(max_length=200)
    body: str = Field(max_length=5000)
    contact: ContactIn = Field(default_factory=ContactIn)
    sender: SenderIn | None = None


class CheckOut(BaseModel):
    id: str
    label: str
    ok: bool
    detail: str


class DecisionOut(BaseModel):
    question: str
    choice: str
    probabilities: dict[str, float]
    source: str
    threshold: float


class ProofOut(BaseModel):
    skill: str
    url: str | None
    quote: str | None


class ReviewResponse(BaseModel):
    checks: list[CheckOut]
    decision: DecisionOut


class DraftResponse(ReviewResponse):
    subject: str
    body: str
    source: str
    proofs: list[ProofOut]
