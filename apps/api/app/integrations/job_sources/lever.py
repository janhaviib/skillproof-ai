"""Lever public Postings API.

Docs: https://github.com/lever/postings-api
Endpoint: GET https://api.lever.co/v0/postings/{company}?mode=json
Public, read-only, no API key.
"""

from datetime import UTC, datetime
from typing import Any

import httpx

from app.integrations.job_sources.base import SourceError, SourceJob, get_json

BASE_URL = "https://api.lever.co/v0/postings"


def _description(item: dict[str, Any]) -> str:
    """Lever splits a posting into an intro, titled lists (requirements etc.) and a closing."""
    parts = [item.get("descriptionPlain") or item.get("description") or ""]
    for section in item.get("lists") or []:
        parts.append(f"{section.get('text', '')}\n{section.get('content', '')}")
    parts.append(item.get("additionalPlain") or item.get("additional") or "")
    return "\n\n".join(p for p in parts if p)


def parse_lever(payload: Any, company_slug: str, company_name: str) -> list[SourceJob]:
    if not isinstance(payload, list):
        raise SourceError("unexpected Lever response: expected a list of postings")
    jobs: list[SourceJob] = []
    for item in payload:
        categories = item.get("categories") or {}
        created_ms = item.get("createdAt")
        jobs.append(
            SourceJob(
                source="lever",
                external_id=str(item["id"]),
                company_slug=company_slug,
                company_name=company_name,
                title=(item.get("text") or "").strip(),
                description_html_or_text=_description(item),
                source_url=item.get("hostedUrl") or "",
                apply_url=item.get("applyUrl"),
                location=categories.get("location"),
                department=categories.get("team") or categories.get("department"),
                commitment=categories.get("commitment"),
                workplace_type=item.get("workplaceType"),
                posted_at=datetime.fromtimestamp(created_ms / 1000, UTC) if created_ms else None,
                raw={k: v for k, v in item.items() if k not in ("description", "lists")},
            )
        )
    return jobs


class LeverSource:
    name = "lever"

    def __init__(self, client: httpx.Client, max_retries: int = 3) -> None:
        self.client = client
        self.max_retries = max_retries

    def fetch_jobs(self, company_slug: str, company_name: str) -> list[SourceJob]:
        payload = get_json(
            self.client,
            f"{BASE_URL}/{company_slug}",
            params={"mode": "json"},
            max_retries=self.max_retries,
        )
        return parse_lever(payload, company_slug, company_name)
