# Design decisions

Short records of *why*. Each one is a likely interview question.

## D1. Job data from Greenhouse and Lever public APIs (Day 1)

**Decision:** Index jobs from companies' public job-board APIs, configured in
`data/sources/companies.yaml`.
**Why:** It's real and keeps changing (jobs open and close daily), which is the hard part of a
jobs index. It's legal and stable, since companies publish these APIs for exactly this. It returns
structured JSON, so there's no fragile HTML scraping.
**Trade-off:** It only covers companies that use these two applicant tracking systems.
Adding a source means writing one class that returns `SourceJob` objects.

## D2. Incremental refresh with a content hash (Day 1)

**Decision:** Each job stores a SHA-256 of its normalized title, company, location and
description. On refresh: new → insert; hash changed → update and set `needs_embedding`;
unchanged → touch `last_seen_at`; missing from the board → `expired`.
**Why:** Embedding is the expensive step. A refresh where 98% of jobs didn't change should
cost about 2% of a full re-index. Expiring missing jobs means we never recommend a closed role.
**Detail:** Unchanged jobs still get their *derived* fields (country, work mode…) recomputed.
Improving a normalization rule then reaches every job on the next refresh without
re-embedding anything. There's a test for this.
**Failure handling:** If a board errors, its run is recorded as `failed` and its jobs are
**not** expired. A flaky API must not wipe out real listings.

## D3. Rules before LLMs for normalization (Day 1)

**Decision:** Work mode, employment type, experience and country use deterministic rules.
**Why:** They're free, instant, testable and explainable, which is good enough for these
fields. Every rule returns `unknown` when unsure instead of guessing (e.g. a location of just
"Hybrid" has no country). LLMs are saved for what rules do badly: extracting required skills
from free text (Day 4).
**Known weakness:** Seniority from titles is crude ("Account Manager" counts as senior). This
gets measured on Day 6 and fixed if it hurts matching.

## D4. Bounded retries, and which errors to retry (Day 1)

**Decision:** Retry network errors, 429 and 5xx up to 3 times with exponential backoff (1 s, 2 s,
4 s). Never retry other 4xx errors.
**Why:** A 404 means the board token is wrong, and retrying won't fix it. A 503 often clears
in seconds.

## D5. Modular monolith, sync SQLAlchemy, no task queue yet

**Decision:** One FastAPI app with clear modules (api → repositories/modules → db).
Ingestion runs as a CLI command, which a scheduler (cron or the host's scheduled jobs) can call.
**Why:** At this scale, a queue (Redis + Dramatiq) adds moving parts without benefit.
The ingestion function is already idempotent, so moving it onto a queue later is easy.

## D6. Postgres + pgvector instead of a separate vector database

**Decision:** Store embeddings in Postgres with pgvector.
**Why:** Hybrid search needs full-text search, structured filters (location, experience)
and vector similarity in one query. Keeping it all in one database avoids syncing two
stores and lets one SQL query do filtering and ranking together.
