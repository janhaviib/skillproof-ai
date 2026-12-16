# SkillProof AI

An AI career agent for students and early-career developers. It reads your GitHub projects,
builds a skill profile where **every skill points to evidence in your code**, and matches you
to real, current jobs with **ranking you can inspect** ("matched because…, missing…").

> Status: **Day 5 of 7 complete.** Live job index, hybrid semantic search, evidence-backed skill profiles from GitHub, job matching with a score you can check, skill gaps, and a career agent that answers from tool results and cites them. See [the plan](docs/plan.md).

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
- **API:** `POST /jobs/search`, browse and filter jobs, `POST /profiles/github`,
  `GET /analysis/{id}`, `GET /profiles/{login}/skills`, `GET /profiles/{login}/matches`,
  `GET /profiles/{login}/skill-gaps`, `POST /agent/conversations`,
  `POST /agent/conversations/{id}/messages`, health and readiness checks.
- **Quality:** 175 tests (parsers tested on real API responses; ingestion, embeddings and search
  tested on a real Postgres + pgvector), ruff, mypy, and CI on every push.
- **Honest notes:** what search still gets wrong, and why, is in
  [docs/search-quality-notes.md](docs/search-quality-notes.md).

## Architecture (so far)

```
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
| Quality | pytest, ruff, mypy, GitHub Actions |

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
cd backend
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

More example requests: `backend/api.http` (VS Code REST Client).

Talk to the career agent. It needs an LLM, and the default is free: create a key at
<https://console.groq.com/keys> (no card) and put `LLM_API_KEY=...` in `.env`. Or run a model
on your own computer with Ollama, or use Claude; see `.env.example`. Analyse the profile first:

```powershell
uv run python -m app.analyze_cli janhaviib    # build the skill profile (once)
uv run python -m app.agent_cli janhaviib      # then ask: "Which backend internships fit me?"
```

Run the checks:

```powershell
uv run pytest -q
uv run ruff check .
uv run mypy app
```

(On macOS/Linux, use `cp .env.example .env` instead of `Copy-Item`.)

## Project layout

```
backend/
  app/
    api/v1/                    HTTP routes (thin: validate, call, return)
    core/                      settings, JSON logging
    db/                        engine and sessions
    models/                    SQLAlchemy tables
    schemas/                   Pydantic request/response shapes
    repositories/              database queries
    integrations/job_sources/  Greenhouse and Lever API clients
    integrations/github/       read-only GitHub client (2 API calls per repo)
    integrations/llm/          provider-neutral LLM interface: Groq/Ollama (OpenAI-compatible), Claude
    modules/job_intelligence/  normalization, ingestion, embedding pipeline
    modules/developer_intelligence/  file selection, manifest rules, LLM extraction, analysis
    modules/skill_evidence/    skill catalogue, implications, finding skills in job text
    ai/embeddings/             embedding model interface (+ a fake for tests)
    ai/retrieval/              hybrid search and rank fusion
    modules/matching/          ranking with score breakdown, skill gaps
    modules/agent/             career agent: tools, tool-calling loop, memory, citation checks
    ingest_cli.py              `python -m app.ingest_cli [--embed]`
    embed_cli.py               `python -m app.embed_cli [--reembed]`
    analyze_cli.py             `python -m app.analyze_cli <username> [--repo o/r] [--no-llm]`
    job_skills_cli.py          `python -m app.job_skills_cli [--llm --limit N]`
    agent_cli.py               `python -m app.agent_cli <username>`: chat in the terminal
  migrations/                  Alembic
  tests/                       fixtures are real API responses
data/sources/companies.yaml    which job boards to index
docs/                          plan and design decisions
```

## Data sources

Jobs come only from the public, read-only job-board APIs that companies publish so their
openings can be listed: [Greenhouse Job Board API](https://developers.greenhouse.io/job-board.html)
and [Lever Postings API](https://github.com/lever/postings-api). There is no scraping. Every job keeps a
link to the original posting, and jobs removed from a board are marked expired.
