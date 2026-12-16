"""Per-client rate limits for the endpoints that spend shared, free quota.

A public deployment shares one Groq key and one GitHub token among all visitors, so one
visitor (or a script) must not be able to use them up. A sliding one-hour window per client
IP, kept in memory: enough for a single instance. With several instances this would move to
Postgres or Redis.
"""

import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import HTTPException, Request

from app.core.config import get_settings

WINDOW_SECONDS = 3600.0


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, bucket: str, client: str, per_hour: int) -> None:
        """Record a hit, or raise 429 (with Retry-After) if the client is over its limit."""
        now = self.clock()
        with self._lock:
            hits = self._hits[(bucket, client)]
            while hits and now - hits[0] >= WINDOW_SECONDS:
                hits.popleft()
            if len(hits) >= per_hour:
                retry = max(1, int(WINDOW_SECONDS - (now - hits[0])) + 1)
                minutes = max(1, round(retry / 60))
                raise HTTPException(
                    429,
                    f"limit reached: {per_hour} per hour on this free demo. "
                    f"Try again in about {minutes} min, or run SkillProof locally (no limits).",
                    headers={"Retry-After": str(retry)},
                )
            hits.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    if get_settings().trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded.strip():
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit(bucket: str, setting: str) -> Callable[[Request], None]:
    """FastAPI dependency: `Depends(rate_limit("agent", "agent_messages_per_hour"))`."""

    def dependency(request: Request) -> None:
        settings = get_settings()
        if settings.rate_limits:
            limiter.check(bucket, client_ip(request), int(getattr(settings, setting)))

    return dependency
