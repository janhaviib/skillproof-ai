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

## D7. fastembed (ONNX) instead of sentence-transformers (Day 2)

**Decision:** Run `BAAI/bge-small-en-v1.5` through fastembed (ONNX Runtime).
**Why:** It's the same model with similar vectors, but no PyTorch: the install is about 100 MB
instead of 1–2 GB, and it loads in about 1 s. That matters for deploying on a small, cheap
instance. The spec named Sentence Transformers; this changes the runtime, not the model.
**Model choice:** bge-small-en-v1.5 has 384 dimensions, an MIT license, a ~67 MB quantized
file, and is strong for its size on retrieval benchmarks. The model sits behind an
`Embedder` interface, so swapping it is a config change plus `embed_cli --reembed`.
**Tests and CI:** They use a `HashingEmbedder` (no download, deterministic). It tests the
plumbing; search quality is measured separately with evals.

## D8. Hybrid retrieval with Reciprocal Rank Fusion (Day 2)

**Decision:** Run Postgres full-text search and pgvector search separately (top 50 each,
same filters), then merge with RRF: `score = Σ 1/(60 + rank)`.
**Why:** Keyword search nails exact terms (Kubernetes, FastAPI); vector search gets meaning
("first job building ML models"). Their raw scores aren't comparable, so ranks are fused
instead. RRF needs no tuning data. We don't have labeled data yet; Day 6 creates it.
**Every result explains itself:** keyword rank and score, semantic rank and similarity, and
which retriever found it. `mode=keyword|semantic|hybrid` exists so Day 6 can compare them.
**Keyword uses OR:** On real data, AND semantics (Postgres's default) returned nothing for
"python backend internship". OR plus ranking returns jobs matching the most words first.

## D9. Filters inside the retrievers; HNSW with iterative scan (Day 2)

**Decision:** Hard filters (country, work mode, experience…) are part of both SQL queries.
Vector search uses an HNSW index with `hnsw.iterative_scan = relaxed_order` (pgvector 0.8).
**Why:** Filtering *after* taking the top 50 could leave 0 results (e.g. "internships in
India" when the 50 nearest jobs are all senior US roles). A plain HNSW scan has the same
problem inside the index; iterative scan keeps searching until enough rows pass the
filters. Measured: an HNSW index scan for the top 50 takes under 1 ms on 5.3k jobs.

## D10. Embeddings in their own table, tagged with model name (Day 2)

**Decision:** `job_embeddings(job_id, model_name, content_hash, embedding vector(384))`.
**Why:** Vectors from different models live in different spaces, so comparing them gives
garbage. Search only compares vectors whose `model_name` matches the current model.
Only jobs whose content hash changed are re-embedded: a daily refresh embeds a few jobs,
not 5,000. The initial embed of 5,318 jobs took about 6 minutes on 4 CPUs.
