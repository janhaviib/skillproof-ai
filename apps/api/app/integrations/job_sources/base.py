"""Shared types and HTTP helper for job-board sources."""

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

import httpx

logger = logging.getLogger(__name__)


@dataclass
class SourceJob:
    """A job as fetched from a source, before normalization. Every source maps into this."""

    source: str
    external_id: str
    company_slug: str
    company_name: str
    title: str
    description_html_or_text: str
    source_url: str
    apply_url: str | None = None
    location: str | None = None
    department: str | None = None
    commitment: str | None = None  # source's own employment-type label, if any
    workplace_type: str | None = None  # source's own remote/hybrid/onsite label, if any
    posted_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict)


class JobSource(Protocol):
    name: str

    def fetch_jobs(self, company_slug: str, company_name: str) -> list[SourceJob]: ...


class SourceError(Exception):
    """A permanent problem with a board (e.g. 404: wrong board token). Not retried."""


def get_json(
    client: httpx.Client, url: str, *, params: dict[str, str] | None = None, max_retries: int = 3
) -> Any:
    """GET a JSON document with bounded retries and exponential backoff.

    Retries only transient failures (network errors, 429, 5xx). A 4xx other than 429
    means the request itself is wrong, so it raises SourceError immediately.
    """
    for attempt in range(max_retries + 1):
        try:
            resp = client.get(url, params=params)
        except httpx.TransportError as exc:
            if attempt == max_retries:
                raise SourceError(f"network error for {url}: {exc}") from exc
        else:
            if resp.status_code == 200:
                try:
                    return resp.json()
                except ValueError as exc:  # e.g. an HTML maintenance page with status 200
                    raise SourceError(f"{url} returned a body that is not valid JSON") from exc
            if resp.status_code != 429 and resp.status_code < 500:
                raise SourceError(f"{url} returned HTTP {resp.status_code}")
            if attempt == max_retries:
                raise SourceError(f"{url} still failing after retries: HTTP {resp.status_code}")
        delay = 2**attempt
        logger.warning("retrying request", extra={"url": url, "attempt": attempt + 1})
        time.sleep(delay)
    raise AssertionError("unreachable")
