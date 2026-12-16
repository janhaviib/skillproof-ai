"""Per-client rate limits for the endpoints that spend shared, free quota.

A public deployment shares one Groq key and one GitHub token among all visitors, so one
visitor (or a script) must not be able to use them up. Two implementations:

- RateLimiter: a sliding one-hour window per client IP, in memory. Exact, no I/O, but each
  instance counts on its own. Right for one instance (the free deployment).
- PostgresRateLimiter: a fixed one-hour window per client, one atomic upsert per request, so
  every instance shares the count. RATE_LIMIT_BACKEND=postgres once you run more than one.
"""

import random
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import HTTPException, Request
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import engine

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


def _too_many(per_hour: int, retry: int) -> HTTPException:
    minutes = max(1, round(retry / 60))
    return HTTPException(
        429,
        f"limit reached: {per_hour} per hour on this free demo. "
        f"Try again in about {minutes} min, or run SkillProof locally (no limits).",
        headers={"Retry-After": str(retry)},
    )


_UPSERT = text(
    """
    INSERT INTO rate_limit_hits (bucket, client, window_start, hits)
    VALUES (:bucket, :client, :window, 1)
    ON CONFLICT (bucket, client, window_start)
    DO UPDATE SET hits = rate_limit_hits.hits + 1
    RETURNING hits
    """
)


class PostgresRateLimiter:
    """Fixed hourly windows in a small table. The upsert is atomic, so concurrent requests on
    different instances can't both slip under the limit."""

    def __init__(self, clock: Callable[[], float] = time.time, prune_every: int = 500) -> None:
        self.clock = clock
        self.prune_every = prune_every

    def check(self, bucket: str, client: str, per_hour: int) -> None:
        now = self.clock()
        window = int(now // WINDOW_SECONDS) * int(WINDOW_SECONDS)
        with engine.begin() as conn:
            hits = conn.execute(
                _UPSERT, {"bucket": bucket, "client": client[:64], "window": window}
            ).scalar_one()
        if random.randrange(self.prune_every) == 0:
            self.prune()
        if hits > per_hour:
            raise _too_many(per_hour, max(1, int(window + WINDOW_SECONDS - now)))

    def prune(self, keep_windows: int = 2) -> None:
        cutoff = int(self.clock() // WINDOW_SECONDS) * int(WINDOW_SECONDS)
        cutoff -= (keep_windows - 1) * int(WINDOW_SECONDS)
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM rate_limit_hits WHERE window_start < :c"), {"c": cutoff})

    def reset(self) -> None:
        with engine.begin() as conn:
            conn.execute(text("TRUNCATE rate_limit_hits"))


limiter = RateLimiter()
_postgres_limiter = PostgresRateLimiter()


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
            active = _postgres_limiter if settings.rate_limit_backend == "postgres" else limiter
            active.check(bucket, client_ip(request), int(getattr(settings, setting)))

    return dependency
