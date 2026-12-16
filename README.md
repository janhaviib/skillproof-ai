# SkillProof AI

An AI career agent for students and early-career developers. It reads your GitHub projects,
builds a skill profile where **every skill points to evidence in your code**, and matches you
to real, current jobs with **ranking you can inspect** ("matched because…, missing…").
No GitHub yet? **Upload a resume** instead. Then **reach out**: find public contacts for a
role, get a short email grounded in your proven skills, checked by a judge, and send it
yourself from Gmail.

**Live app: <https://skillproof-2j9l.onrender.com>** (free tier: the first visit after 15
idle minutes takes about a minute to wake up)
· [Evals](#evals-measured-not-assumed) · [Design decisions](docs/decisions.md) · [System design](docs/system-design.md)
· [Demo script](docs/demo.md) · [Roadmap](docs/roadmap.md) · [Free domains](docs/domains.md)

![A match opened: the score broken into skills, role fit, level and freshness, with the job's own words and a link to the code that proves each skill](docs/screenshots/match-breakdown.jpg)

Built in 7 days: live job index, hybrid semantic search, evidence-backed skill profiles from
GitHub, matching with a score you can check, skill gaps, a career agent that cites its
sources, measured quality, a web app, and a free deployment. See [the plan](docs/plan.md).

## What works today

- **Live jobs index:** about 5,300 real postings from 22 company job boards (Greenhouse and
  Lever public APIs), including about 770 in India.
- **Incremental refresh:** re-running ingestion inserts new jobs, updates changed ones, expires
  removed ones, and skips unchanged ones. Only changed jobs get flagged for re-embedding.
  A full refresh of 5,300 jobs takes about 16 seconds.
- **Normalization:** deterministic rules extract work mode, employment type, experience
  level and years, and country. When a rule isn't confident it says `unknown` instead of guessing.
- **Hybrid search:** natural-language queries run through Postgres full-text search *and*
  pgvector semantic search (`BAAI/bge-small-en-v1.5`), merged with Reciprocal Rank Fusion.
  Every result shows why it ranked: keyword rank, semantic similarity, and which retriever
  found it. Filters apply inside both retrievers. Queries take 2–80 ms.
- **Incremental embeddings:** only new or changed jobs are re-embedded; vectors are tagged
  with the model that made them, so a model swap can never mix vector spaces.
- **GitHub skill profile:** give a username; public repositories are pinned to a commit and a
  small, high-signal set of files is read (manifests, configs, top source files, a few tests;
  never `.env`, keys, vendored or generated code). Secrets are redacted before anything is
  stored or sent to the LLM.
  - *Rules* read manifests and configs: a dependency line makes a skill **detected**.
  - *An LLM* (structured output against a JSON schema) reads the code and cites
    `file id + line range` for each skill. **Every citation is checked by code**: the file
    must be one we sent, the lines must exist and not be blank. Bad citations are dropped
    and counted; a skill with no surviving evidence is not reported. A **demonstrated**
    claim that only cites config is downgraded to detected.
  - Confidence is computed by code from the kind of evidence, never by the model. Every
    piece of evidence is a GitHub permalink to the exact lines at the analysed commit.
- **Job skills:** every job's required and nice-to-have skills, from rules that follow the
  posting's sections ("Requirements", "Nice to have", "Benefits"), skip company blurbs and the
  company's own product, and keep the sentence each skill came from. About 17,300 skills
  across 5,300 jobs in under a minute; re-extracted only when a job changes. An optional
  LLM pass adds skills the rules miss, kept only if its quote appears word for word.
- **Matching with a visible score:** `score = 100 × (0.55 skills + 0.20 semantic + 0.15 level
  + 0.10 freshness)`. Every match lists the components, the skills you have (with a link to
  the code that shows each one and the job's own words asking for it), what's missing, and
  short reasons. Implied skills get partial credit and say why ("REST APIs, implied by
  FastAPI"). Jobs at the wrong level, in non-engineering functions, or demanding more years
  than the level allows are filtered out; near-duplicate postings are folded together.
- **Skill gaps:** for each skill your best matches ask for, the average score gain if you
  demonstrated it, split into *learn* (missing) and *strengthen* (only detected or implied).
- **Career agent:** a tool-calling loop over six tools (`get_profile`, `search_jobs`,
  `match_jobs`, `get_job`, `skill_gaps`, `remember`), written by hand on the Messages API.
  - *Grounded:* it cites `[job:<id>]` and `[evidence:<id>]`, and code checks every cited ID
    against the IDs that tools returned in the conversation; unbacked citations are flagged.
  - *Conversation memory:* every message is stored and replayed **append-only**, thinking
    blocks included, so the model's reasoning stays valid across turns and the prompt cache
    stays warm (each tool step pays full price only for what was appended).
  - *Long-term memory:* the agent saves stated goals ("wants remote backend internships") and
    starts later conversations with them. `DELETE /agent/memories/{login}` forgets them.
  - *Safe by construction:* tools are scoped to one candidate (the model never passes a
    login), schemas are strict, bad inputs come back as readable errors, job text is treated
    as data not instructions, and a step limit bounds cost. A crash mid-loop is repaired on
    the next message; a failed model call never leaves a half-written history.
- **Resume upload and matcher:** drop a PDF, DOCX or text resume. It is parsed in memory and
  never stored. Skills used in a bullet count as *described*, skills only in a list as
  *listed*, both weaker than code. You get six resume checks (contact, links, sections,
  numbers, length, show-don't-list), ranked matches, and for any job a **fit view**: coverage
  of its required skills plus fixes (*learn it*, *show it*, *name it the way the job does*).
  With a GitHub login as well, the stronger evidence wins per skill.
- **Supervised outreach:** for a job, find up to a few **public** contacts (addresses in the
  post, people who published an email on the company's GitHub org, and clearly labelled
  pattern guesses), draft an email from your proof, and see a **verdict** from the decision
  layer. You open it in your own Gmail; nothing is sent by the server. A tracker keeps a
  daily cap of 15, one email per person per job, a follow-up after 5 business days, and a
  do-not-contact list. Why not mass email: [D27](docs/decisions.md).
- **Decision layer:** a judge (the free LLM, or rules with no LLM) returns probabilities for
  `send` / `revise` / `dont_send`; code applies the threshold, and any failed lint check
  (spam phrases, placeholders, links that aren't yours, no question) blocks sending.
- **Claim check:** every first-person sentence is compared with your resume and code. A skill
  you don't hold, a number or "N years" that appears nowhere, or a self-rating like "senior"
  or "strong" is named in red ("Not in your resume or code: senior, Rust, 9 years") and
  blocks sending until you remove or prove it. What the job asks for, and lines quoted word
  for word from your resume, are not counted as claims.
- **API:** `POST /jobs/search`, browse and filter jobs, `POST /profiles/github`,
  `GET /analysis/{id}`, `GET /profiles/{login}/skills`, `GET /profiles/{login}/matches`,
  `GET /profiles/{login}/skill-gaps`, `POST /agent/conversations`,
  `POST /agent/conversations/{id}/messages`, `POST /resume/{analyze,matches,fit}`,
  `POST /outreach/{contacts,draft,review}`, health and readiness checks.
- **Web app** (`apps/web`): enter a GitHub username or upload a resume, watch the analysis, then browse ranked
  matches (open any role to see how its score adds up and the code behind each skill), what
  to learn next, your evidence, job search with a switch between keyword, meaning and hybrid,
  and the career agent, whose answers read like an article with numbered, checked sources.
  A dense, dark-first tool look (light mode one click away), a ⌘K / Ctrl+K command menu to
  jump to any page or search jobs, keyboard friendly, works on a phone.
- **Deployed for free:** one Docker image (API + web app) on Render's free tier, tuned to
  fit 512 MB (measured), Postgres on Neon, jobs refreshed daily by GitHub Actions,
  redeployed on every green push to `main`.
  Per-visitor limits protect the shared free quotas. How to: [docs/deploy.md](docs/deploy.md).
- **Evals:** labelled search queries, labelled job postings and agent scenarios, run with one
  command; results below.
- **Quality:** 228 backend tests (parsers tested on real API responses; ingestion, embeddings and
  search tested on a real Postgres + pgvector), 9 web unit tests, and 10 Playwright end-to-end
  tests on desktop and phone that drive the real app from resume upload to the outreach
  tracker. Ruff, mypy, TypeScript, and CI on every push; generated API types must match the
  OpenAPI schema.
- **Honest notes:** what search still gets wrong, and why, is in
  [docs/search-quality-notes.md](docs/search-quality-notes.md).

## Evals: measured, not assumed

Run them with `uv run python -m app.evals all` (search + extraction, no LLM needed) and
`uv run python -m app.evals agent --login <username>` (uses your configured LLM). Labels live
in `data/evals/`; method and caveats in [docs/decisions.md](docs/decisions.md) (D23).

**Search: 22 natural-language queries, top 10, 468 graded judgments (0/1/2)**

| Mode | P@10 | NDCG@10 | MRR | Failed queries (NDCG < 0.3) | Median latency |
|---|---|---|---|---|---|
| Keyword (Postgres full-text) | 0.536 | 0.475 | 0.647 | 8 | ~50 ms |
| Semantic (bge-small, pgvector) | **0.718** | **0.663** | 0.879 | 2 | ~11 ms |
| Hybrid (RRF, k=60) | 0.668 | 0.618 | **0.882** | **1** | ~60 ms |

Every one of the top 10 results in every mode is judged (judged@10 = 1.0), so no score is
inflated by unjudged results.

What this says, honestly:
- **Semantic beats hybrid on average.** Keyword search drags hybrid down on concept queries:
  stemming makes "database internals" match *Internal Audit* and "computer vision" match
  *Compute Platform*.
- **Hybrid has the best worst case.** Semantic search scores 0.0 on "android kotlin";
  keyword search wins on exact-technology queries (Spark, Android/Kotlin, embedded C++,
  full-stack TypeScript), and fusion keeps those from failing. One failed query instead of two.
- **Down-weighting keyword search** (offline ablation, the app is unchanged):

  | Keyword weight in RRF | 1.0 (shipped) | 0.5 | 0.3 | 0.0 (semantic only) |
  |---|---|---|---|---|
  | NDCG@10 | 0.620 | 0.634 | 0.657 | 0.663 |
  | Failed queries | 1 | 2 | 2 | 2 |

  The trade is average quality against robustness. With 22 queries the differences are
  small, so hybrid stays the default; the next step is more labelled queries, then a
  query-dependent weight (lean on keywords when the query names a technology).

**Job-skill extraction: 11 real postings labelled by hand (required / nice to have)**

| Precision | Recall | F1 | Required-vs-preferred accuracy |
|---|---|---|---|
| 0.959 | 0.940 | 0.949 | 89% |

The misses are instructive: "familiarity with Python" read as *nice to have*; "Generative
AI" found in a company blurb; Git and REST APIs missed when only implied. A regression test
keeps F1 ≥ 0.9.

**Agent: 10 scenarios** scored on tool choice (did it call the tools the question needs?),
arguments (e.g. `work_mode=remote` for "remote roles"), whether it answered, citations, and
the share of citations that tools never returned (should be 0). Run it with your own key;
it cleans up the conversations it creates. CI runs the same scoring against a scripted model.

## Screens

| Start with a username | Your overview |
|---|---|
| ![Landing page: "Don't list it. Prove it." with the GitHub box and a preview of the matches screen](docs/screenshots/landing.jpg) | ![Overview: best matches, what to learn next, the career agent](docs/screenshots/overview.jpg) |

## Architecture

```
                 ┌──────────── one container (Render, free) ───────────┐
browser ─────────▶ FastAPI: /api/v1 (API) + / (built React app)        │──▶ Neon Postgres + pgvector
                 └─────────────────────────────────────────────────────┘        ▲
GitHub Actions, daily: ingest ─▶ normalize ─▶ extract skills ─▶ embed ──────────┘

companies.yaml ─▶ Greenhouse / Lever ─▶ normalize ─▶ upsert by content hash ─▶ jobs (+ tsvector)
                                                     (new / changed /          │ needs_embedding
                                                      unchanged / expired)     ▼
                                                                    embed changed jobs ─▶ job_embeddings
                                                                    (bge-small, ONNX)     (pgvector HNSW)

query ─▶ ┬─ full-text search (filters) ─ top 50 ─┐
         └─ embed query ─▶ vector search (filters) ─ top 50 ─┴─▶ RRF merge ─▶ results + score breakdown

username ─▶ repos ─▶ pin commit SHA ─▶ pick files ─▶ redact secrets ─┬─ manifest rules ──────────┐
                                                                    └─ LLM, cites file+lines ────┴─▶ verify citations
                                                                         ─▶ evidence (permalink) + skill + confidence
```

| Layer | Choice |
|---|---|
| API | FastAPI + Pydantic v2 |
| DB | PostgreSQL 18 + pgvector (SQLAlchemy 2, Alembic migrations) |
| Embeddings | `BAAI/bge-small-en-v1.5` via fastembed (ONNX, no PyTorch) |
| Search | Postgres full-text (GIN) + pgvector (HNSW) + Reciprocal Rank Fusion |
| LLM | Provider-neutral interface. **Free by default:** Groq (`openai/gpt-oss-120b`) or Ollama (local) through one OpenAI-compatible adapter. Optional: Claude (`claude-opus-5-5`) via the `anthropic` SDK |
| Packaging | uv (`pyproject.toml` + `uv.lock`) |
| Web | React 19 + TypeScript, Vite, Tailwind CSS v4, TanStack Query, React Router |
| Monorepo | Bun workspaces + Turborepo; `packages/api-types` generated from the OpenAPI schema |
| Decisions | Judge → probabilities over fixed choices → threshold and rule fallback in code |
| Quality | pytest, ruff, mypy, Vitest, Playwright, GitHub Actions; evals in `app/evals` |
| Hosting (free) | Render (Docker, `render.yaml`), Neon Postgres, GitHub Actions for the daily refresh |

Why these choices: [docs/decisions.md](docs/decisions.md).

## Run it locally (Windows PowerShell)

Prerequisites: [Docker Desktop](https://www.docker.com/products/docker-desktop/),
[uv](https://docs.astral.sh/uv/getting-started/installation/), Git.
Using VS Code? Follow [docs/vscode-setup.md](docs/vscode-setup.md): extensions, debugging, tests.

```powershell
git clone https://github.com/janhaviib/skillproof-ai.git
cd skillproof-ai
Copy-Item .env.example .env
docker compose up -d                      # Postgres + pgvector
cd apps/api
uv sync                                   # install dependencies
uv run alembic upgrade head               # create tables
uv run python -m app.ingest_cli --embed   # pull ~5,300 jobs, then embed them (first time: 5-10 min)
uv run uvicorn app.main:app --reload      # API at http://localhost:8000/docs
```

Try it: <http://localhost:8000/api/v1/jobs?country=India&employment_type=internship>, or search:

```powershell
Invoke-RestMethod -Method Post http://localhost:8000/api/v1/jobs/search `
  -ContentType "application/json" `
  -Body '{"query": "python backend engineer", "filters": {"country": "India"}, "limit": 5}' |
  Select-Object -ExpandProperty items | ForEach-Object { $_.job.title }
```

More example requests: `apps/api/api.http` (VS Code REST Client).

Talk to the career agent. It needs an LLM, and the default is free: create a key at
<https://console.groq.com/keys> (no card) and put `LLM_API_KEY=...` in `.env`. Or run a model
on your own computer with Ollama, or use Claude; see `.env.example`. Analyse the profile first:

```powershell
uv run python -m app.analyze_cli janhaviib    # build the skill profile (once)
uv run python -m app.agent_cli janhaviib      # then ask: "Which backend internships fit me?"
```

Open the web app (needs [Bun](https://bun.sh/) 1.4+), with the API still running in
another terminal. From the repository root:

```powershell
bun install
bun run --cwd apps/web dev                 # http://localhost:5173
```

Or run everything through Turborepo: `bun run dev` (API and web together), `bun run check`
(lint, type checks and tests for every package).

Run the checks:

```powershell
uv run pytest -q
uv run ruff check .
uv run mypy app
```

End-to-end tests (Playwright) build the app, migrate and seed a separate database
(`skillproof_e2e`, create it once with the `vector` extension), and drive the real app on
desktop and phone sizes. No LLM key is needed:

```powershell
cd apps/web
bunx playwright install chromium   # once
bun run e2e
```

(On macOS/Linux, use `cp .env.example .env` instead of `Copy-Item`.)

## Project layout

```
apps/
  api/                           Python, FastAPI (uv; package.json only wraps uv for Turborepo)
    app/
      api/v1/                    HTTP routes (thin: validate, call, return)
      core/                      settings, JSON logging, rate limits (memory or Postgres)
      db/  models/  schemas/  repositories/
      integrations/job_sources/  Greenhouse and Lever API clients
      integrations/github/       read-only GitHub client
      integrations/llm/          provider-neutral LLM interface: Groq/Ollama (OpenAI-compatible), Claude
      modules/job_intelligence/  normalization, ingestion, embedding pipeline
      modules/developer_intelligence/  file selection, manifest rules, LLM extraction, analysis
      modules/skill_evidence/    skill catalogue, implications, finding skills in job text
      modules/matching/          ranking with score breakdown, skill gaps
      modules/resume/            parse PDF/DOCX/text, resume profile and checks, per-job fit
      modules/outreach/          public contacts, grounded drafts + lint, decision layer
      modules/agent/             career agent: tools, tool-calling loop, memory, citation checks
      ai/embeddings/  ai/retrieval/   embedding models, hybrid search and rank fusion
      evals/                     `python -m app.evals {search,extraction,agent,all}`
      *_cli.py, seed_demo.py     command-line entry points
    migrations/                  Alembic
    tests/                       fixtures are real API responses
  web/                           React + TypeScript app
    src/pages/                   Landing, Overview, Matches, Resume, Outreach, Learn, Proof, Search, Ask
    src/lib/outreach.ts          tracker rules: daily cap, follow-ups, do-not-contact
    e2e/                         Playwright specs (desktop + phone)
packages/
  api-types/                     TypeScript types generated from the API's OpenAPI schema
Dockerfile                       the whole app in one image (deployment)
render.yaml                      the live service (Render Blueprint)
turbo.json, package.json         Turborepo tasks and Bun workspaces
data/evals/                      labelled queries, postings and agent scenarios
data/sources/companies.yaml      which job boards to index (+ company domain and GitHub org)
docs/                            plan, decisions, system design, roadmap, domains, deploy, demo
```

## Data sources

Jobs come only from the public, read-only job-board APIs that companies publish so their
openings can be listed: [Greenhouse Job Board API](https://developers.greenhouse.io/job-board.html)
and [Lever Postings API](https://github.com/lever/postings-api). There is no scraping. Every job keeps a
link to the original posting, and jobs removed from a board are marked expired.

## Known limits and what's next

- **No accounts.** A GitHub username is the session, so anyone can view a public profile's
  matches or clear its agent memories. Next: GitHub OAuth, which also allows private repos.
- **One instance.** Rate limits are now in Postgres (shared across instances), but GitHub
  analysis still runs in a background thread. Next: a Postgres-backed job queue and a worker;
  see [docs/system-design.md](docs/system-design.md).
- **Outreach tracker lives in your browser.** Clearing site data clears it. Next: accounts.
- **Evals are small.** 22 search queries and 11 labelled postings; labels by one judge. Next:
  more queries, real users' clicks as labels, then a query-dependent fusion weight.
- **22 company boards.** Next: more Greenhouse/Lever boards and Ashby, chosen with users.
