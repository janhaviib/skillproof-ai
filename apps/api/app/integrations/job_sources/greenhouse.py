"""Greenhouse public Job Board API.

Docs: https://developers.greenhouse.io/job-board.html
Endpoint: GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true
Public, read-only, no API key: companies publish these boards so their jobs can be listed.
"""

from datetime import datetime
from typing import Any

import httpx

from app.integrations.job_sources.base import SourceError, SourceJob, get_json

BASE_URL = "https://boards-api.greenhouse.io/v1/boards"


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def parse_greenhouse(
    payload: dict[str, Any], company_slug: str, company_name: str
) -> list[SourceJob]:
    if not isinstance(payload.get("jobs"), list):
        raise SourceError("unexpected Greenhouse response: no 'jobs' list")
    jobs: list[SourceJob] = []
    for item in payload["jobs"]:
        departments = item.get("departments") or []
        jobs.append(
            SourceJob(
                source="greenhouse",
                external_id=str(item["id"]),
                company_slug=company_slug,
                company_name=company_name,
                title=(item.get("title") or "").strip(),
                # Greenhouse returns HTML that is itself HTML-escaped; normalize handles both.
                description_html_or_text=item.get("content") or "",
                source_url=item.get("absolute_url") or "",
                apply_url=item.get("absolute_url"),
                location=(item.get("location") or {}).get("name"),
                department=departments[0].get("name") if departments else None,
                posted_at=_parse_dt(item.get("first_published") or item.get("updated_at")),
                raw={k: v for k, v in item.items() if k != "content"},
            )
        )
    return jobs


class GreenhouseSource:
    name = "greenhouse"

    def __init__(self, client: httpx.Client, max_retries: int = 3) -> None:
        self.client = client
        self.max_retries = max_retries

    def fetch_jobs(self, company_slug: str, company_name: str) -> list[SourceJob]:
        payload = get_json(
            self.client,
            f"{BASE_URL}/{company_slug}/jobs",
            params={"content": "true"},
            max_retries=self.max_retries,
        )
        return parse_greenhouse(payload, company_slug, company_name)
