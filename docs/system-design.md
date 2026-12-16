# System design

How SkillProof is built today, what limits each part, and the next step when traffic grows.
The rule throughout: **keep the free deployment simple, and make each scaling step a
configuration change or one new component, not a rewrite.**

## Today

```
                      ┌──────── Render (free, 1 instance, 512 MB) ────────┐
browser ── HTTPS ────▶│ FastAPI  /api/v1/*   +   built React app at /      │
                      │  stateless: no sessions, no files on disk          │
                      └──────┬──────────────┬──────────────┬───────────────┘
                             │              │              │
                     Neon Postgres     Groq (LLM)     GitHub API
                     + pgvector        free key       one token
                     jobs, vectors,    drafts, agent,  repos, org
                     profiles, agent   judge           members
                     memory, limits
                             ▲
GitHub Actions (daily) ──────┘  ingest → normalize → extract skills → embed changed jobs
```

| Concern | How it works now | Why it holds |
|---|---|---|
| API state | Stateless processes; the browser keeps the session (GitHub login, resume analysis, outreach tracker) | Any instance can serve any request, so scaling out is adding instances |
| Resume files | Parsed in memory, never stored; the client sends the analysis back for matching | Nothing personal at rest, nothing to replicate or delete |
| Outreach tracker | In the browser (localStorage) | Your contacts and drafts stay on your device; no server mail queue to abuse |
| Rate limits | Fixed hourly window, one atomic `INSERT … ON CONFLICT … RETURNING` per request in `rate_limit_hits`, `RATE_LIMIT_BACKEND=postgres` | Shared by every instance; survives restarts; the free instance sleeps a lot |
| Ingestion | A separate GitHub Actions job, incremental by content hash | Never competes with visitors; only changed jobs are re-embedded |
| Search | Postgres full-text (GIN) and pgvector (HNSW), merged with RRF, filters inside both | One database, two indexes, 2–80 ms |
| Matching | One SQL candidate pull, ranking in Python, semaphore-bounded | Bounded memory on 512 MB |
| External APIs | GitHub org lookups cached 24 h per org; LLM calls fall back to templates and rules | A slow or failing provider degrades quality, not availability |
| Decisions | LLM judge returns probabilities; code applies a threshold; rule judge as backup | Deterministic gate; the model never gets the final say on "send" |

## Bottlenecks, in the order they will appear

1. **Cold starts (free tier).** The instance sleeps after 15 minutes. Fix: a paid instance,
   or any host that keeps one instance warm. No code change.
2. **CPU for embeddings.** Query embedding is on the request path (~80 ms on a full core,
   about 1 s on 0.1 CPU). Fix: more CPU first; then cache query embeddings by normalised text
   (a small LRU table keyed by hash), since job search queries repeat a lot.
3. **LLM quota.** Drafts, judge calls and the agent share one free key. Fix: per-user keys
   (bring your own), or a paid key with the same adapter. Rate limits already cap the cost per
   visitor.
4. **GitHub analysis is synchronous-ish and slow** (seconds to a minute per profile). Today it
   runs in a background thread per request. Fix: move it to a **job queue** (Postgres
   `SELECT … FOR UPDATE SKIP LOCKED` first, so no new infrastructure; Redis/SQS later) with a
   separate worker process. The API already returns an analysis id and the client already polls.
5. **Database connections.** Each instance holds a small pool. Past a few instances use
   Neon's pooled endpoint (PgBouncer) or a pooler in front of Postgres.
6. **Vector index size.** 5,300 jobs is tiny. HNSW in pgvector is fine into the low millions
   of rows; past that, partition by country or freshness, or move vectors to a dedicated store.
   The embedding interface already isolates this.

## Scaling steps, concretely

| Step | Change | Code needed |
|---|---|---|
| 2+ API instances | Set instance count; limits already in Postgres | None |
| Warm instances | Paid plan or always-on host | None |
| Analysis queue | `analysis_jobs` table + worker (`python -m app.worker`) using `SKIP LOCKED` | One module, one process type |
| Read replicas | Point search/matching reads at a replica URL | A second engine for read-only repositories |
| Query-embedding cache | LRU table keyed by query hash and model name | One function in `ai/embeddings` |
| More job sources | Add boards to `companies.yaml`; Ashby client next to Greenhouse/Lever | One client module |
| Accounts | GitHub OAuth; move the outreach tracker and resume analysis server-side, encrypted, with delete | New `users` table, auth dependency |

## What is deliberately not here

- **No server-side email sending and no bulk sending.** Mail is opened in the user's own
  Gmail one message at a time, under a daily cap and a do-not-contact list. This keeps the
  product inside anti-spam law (CAN-SPAM, GDPR's legitimate-interest test, India's DPDP Act)
  and keeps users' sender reputation intact. See decision D27.
- **No paid enrichment APIs.** Contacts come only from public sources: the job post itself,
  people who chose to publish an email on their public GitHub profile, and clearly labelled
  pattern guesses. See decision D26.
- **No microservices.** One deployable, modules with clear boundaries
  (`modules/resume`, `modules/outreach`, `modules/matching`, …). Splitting is easy later because
  the modules talk through functions and Pydantic types, not shared globals.

## Testing pyramid

| Layer | What | Count |
|---|---|---|
| Unit + integration (API) | pytest against a real Postgres + pgvector; parsers tested on real API responses; LLM and GitHub faked at the HTTP boundary | 228 |
| Unit (web) | Vitest for outreach rules (daily cap, follow-ups, do-not-contact) | 9 |
| End-to-end | Playwright on desktop and phone viewports against the real built app, real API and a seeded database (hashing embedder, no LLM key, so runs are offline and repeatable) | 10 |
| Contract | OpenAPI schema → generated TypeScript types; CI fails if they drift | — |
| Evals | Labelled search queries, labelled postings, agent scenarios | `python -m app.evals all` |
