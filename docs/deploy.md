# Deploying SkillProof for free

The live app is one Docker image (the root `Dockerfile`): the API serves the built web app,
so there is one URL and no CORS to configure. Everything below is free with no card.

| Piece | Where | Free tier |
|---|---|---|
| App (API + web) | Render web service, Docker (`render.yaml`) | 512 MB RAM (the app peaks at ~460 MB, measured), 0.1 CPU; sleeps after 15 min idle, wakes in ~1 min |
| Database | Neon Postgres + pgvector | 0.5 GB (the app uses ~140 MB); wakes in ~1 s |
| Daily job refresh | GitHub Actions (`refresh-jobs.yml`) | free for public repos |
| LLM | Groq | ~1,000 requests/day, 8,000 tokens/min |

Hugging Face Spaces was the first plan, but Docker Spaces need a paid plan since 2026.

## 1. Database (Neon)

1. Sign up at <https://neon.tech> (GitHub login works).
2. **Create project**: name `skillproof`, Postgres **17**, region **AWS US East 1 (N. Virginia)**
   (the Render service runs in Virginia too, so queries are fast).
3. **Connect** → turn **Connection pooling off** → copy the connection string
   (`postgresql://neondb_owner:...@ep-....us-east-1.aws.neon.tech/neondb?sslmode=require`).
   It contains a password: keep it out of chat, code and screenshots. The app accepts it as is.

## 2. Fill the database (GitHub Actions)

1. GitHub repo → **Settings → Secrets and variables → Actions → New repository secret**:
   `DATABASE_URL` = the Neon connection string.
2. **Actions → Refresh jobs → Run workflow**. The first run creates the tables and loads,
   extracts and embeds ~5,300 jobs: 20-35 minutes, because every row crosses the internet.
   Every stage saves as it goes, so if it stops (45-minute limit), run it again and it
   continues. Afterwards it runs daily and only touches what changed (a few minutes).

## 3. Keys

- **Groq**: <https://console.groq.com/keys> → create key (a separate one from your laptop's).
- **GitHub token** (GitHub allows 60 requests/hour without one; each repository costs 2):
  GitHub → Settings → Developer settings → **Fine-grained tokens** → Generate. Repository
  access **Public repositories**, no permissions, 90 days.

## 4. The app (Render)

1. Sign up at <https://dashboard.render.com/register> with **GitHub** (no card), and allow it
   to see the `skillproof-ai` repository.
2. **New → Blueprint** → pick `janhaviib/skillproof-ai`. Render reads `render.yaml` and shows
   one free web service, `skillproof`.
3. It asks for the three secrets: `DATABASE_URL` (Neon), `LLM_API_KEY` (Groq),
   `GITHUB_TOKEN`. Paste them there (the Render form is the right place for them). **Apply**.
4. The first build takes 5-10 minutes (Node builds the web app, Python installs, the
   embedding model downloads). Watch **Logs**; it's live when it says
   `Uvicorn running on http://0.0.0.0:10000`.
5. Open `https://skillproof.onrender.com` (or the URL Render shows if that name is taken).
   `/api/v1/health/ready` says what is missing, if anything.

From now on, every push to `main` that passes CI redeploys by itself.

## What the public deployment does differently

Set in the Dockerfile, so local development is unchanged:

- Serves the web app at `/` (`STATIC_DIR`), the API at `/api/v1`, docs at `/docs`.
- **Per-visitor limits** on what spends the shared free quotas: 6 GitHub analyses and 40 agent
  messages per hour per IP (`ANALYSES_PER_HOUR`, `AGENT_MESSAGES_PER_HOUR` in Render's
  Environment tab). Search, matching and everything else is unlimited.
- **Fits 512 MB**: one malloc arena, one ONNX thread, no ONNX memory arena, one ranking at a
  time. Measured 316 MB idle, 457 MB peak (decision D25).
- Error details stay in the logs (`APP_ENV=production`).

## When something is wrong

| Symptom | Fix |
|---|---|
| Render log: `could not translate host name` / `password authentication failed` | `DATABASE_URL` in Render → Environment is wrong; copy it again from Neon |
| App opens but has no jobs | Run **Refresh jobs** (step 2) and let it finish |
| "limit reached" on GitHub analysis | GitHub's own limit: add `GITHUB_TOKEN` (step 3) |
| Agent: "the language model is unavailable" | `LLM_API_KEY` missing in Render, or Groq's daily limit (resets daily) |
| First visit shows Render's loading page for a minute | The free service was asleep after 15 min idle; it wakes on its own |
| Render log: "Ran out of memory" | Lower `MAX_THREADS` to 4 in Render → Environment; tell me the log line |
| Scheduled refresh stopped | GitHub pauses schedules after 60 days without commits; re-enable it in Actions |
