# Deploying SkillProof for free

The live app is one Docker image (the root `Dockerfile`): the API serves the built web app,
so there is one URL and no CORS to configure. Everything below is on free tiers with no card.

| Piece | Where | Free tier |
|---|---|---|
| App (API + web) | Hugging Face Spaces, Docker | 2 vCPU, 16 GB RAM; sleeps after 48 h without visitors |
| Database | Neon Postgres + pgvector | 0.5 GB (the app uses ~140 MB); sleeps when idle, wakes in ~1 s |
| Daily job refresh | GitHub Actions (`refresh-jobs.yml`) | free for public repos |
| LLM | Groq | ~1,000 requests/day, 8,000 tokens/min |

Takes about 30 minutes, most of it waiting. Do the steps in order.

## 1. Database (Neon)

1. Sign up at <https://neon.tech> (GitHub login works).
2. **Create project**: name `skillproof`, Postgres **17**, region **AWS US East (N. Virginia)**
   (close to Hugging Face's servers, so queries are fast).
3. On the project dashboard click **Connect**. Turn **Connection pooling off** (the direct
   connection is simpler and enough for one app), and copy the connection string. It looks like
   `postgresql://neondb_owner:...@ep-xxxx.us-east-1.aws.neon.tech/neondb?sslmode=require`.
   This is a password: keep it out of chat, code and screenshots. The app accepts it as is.

## 2. Fill the database (GitHub Actions)

1. On GitHub: repository **Settings → Secrets and variables → Actions → New repository
   secret**. Name `DATABASE_URL`, value: the Neon connection string.
2. **Actions** tab → **Refresh jobs** → **Run workflow**. The first run creates the tables,
   loads ~5,300 jobs, extracts their skills and embeds them (~10 minutes). After that it runs
   every day by itself and only touches what changed.

## 3. Keys the app needs

- **Groq** (agent and AI code reading): <https://console.groq.com/keys> → create key. You
  probably have one already in your local `.env`; a separate key for the live app is better.
- **GitHub token** (raises GitHub's limit from 60 to 5,000 requests/hour, needed once more
  than a couple of people use it): GitHub → Settings → Developer settings → **Fine-grained
  tokens** → Generate. Repository access: **Public repositories**, no permissions. 90 days.

## 4. The app (Hugging Face Spaces)

1. Sign up at <https://huggingface.co/join>.
2. **New Space** (<https://huggingface.co/new-space>): name `skillproof`, SDK **Docker**,
   template **Blank**, hardware **CPU basic (free)**, **Public**. Create.
3. In the Space: **Settings → Variables and secrets → New secret**, add three:
   - `DATABASE_URL`: the Neon connection string
   - `LLM_API_KEY`: the Groq key
   - `GITHUB_TOKEN`: the GitHub token
4. Create a token that can push to the Space: your profile → **Settings → Access Tokens →
   Create new token**, type **Write**. Copy it.
5. Back on GitHub (**Settings → Secrets and variables → Actions**):
   - **Secrets** tab: `HF_TOKEN` = that token
   - **Variables** tab: `HF_SPACE` = `<your-hf-username>/skillproof`
6. **Actions** → **Deploy** → **Run workflow**. It copies the app to the Space, which builds the
   Dockerfile (3-6 minutes; watch the **Logs** tab of the Space). From now on every push to
   `main` that passes CI deploys by itself.
7. Open `https://<your-hf-username>-skillproof.hf.space`. The health check is at
   `/api/v1/health/ready`; it says what's missing if anything is.

## What the public deployment does differently

Set in the Dockerfile, so local development is unchanged:

- Serves the web app at `/` (`STATIC_DIR`), API at `/api/v1`, docs at `/docs`.
- **Per-visitor limits** on what spends the shared free quotas (`RATE_LIMITS=true`): 6 GitHub
  analyses and 40 agent messages per hour per IP. Change them with the `ANALYSES_PER_HOUR` and
  `AGENT_MESSAGES_PER_HOUR` Space variables. Search, matching and everything else is unlimited.
- Error details stay in the logs, not in responses (`APP_ENV=production`).

## When something is wrong

| Symptom | Fix |
|---|---|
| Deploy run says "HF_TOKEN or HF_SPACE is not set" | Step 4.5; the variable goes on the **Variables** tab, not Secrets |
| Space log: `could not translate host name` / `password authentication failed` | `DATABASE_URL` secret in the Space is wrong; copy it again from Neon |
| App opens but has no jobs | Run **Refresh jobs** (step 2) and wait for it to finish |
| "limit reached" for GitHub analysis | GitHub's own limit: add `GITHUB_TOKEN` (step 3) |
| Agent says the language model is unavailable | `LLM_API_KEY` missing in the Space, or Groq's daily limit; it resets daily |
| First visit takes a minute | The Space was asleep after 48 h without visitors; it wakes on its own |
| Scheduled refresh stopped | GitHub pauses schedules after 60 days without commits; re-enable it in the Actions tab |
