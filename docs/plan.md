# 7-day plan

The goal is a small product that works end to end and is deployed, with measured quality,
rather than a long feature list. Each day ends with something that runs.

| Day | Build | Done when |
|---|---|---|
| 1 ✅ | Setup, live job index (Greenhouse + Lever), normalization, incremental refresh, jobs API, CI | ~5,300 real jobs; refresh is idempotent; 54 tests pass |
| 2 ✅ | Embeddings (pgvector), hybrid search: Postgres full-text + vector, merged with reciprocal rank fusion; re-embed only changed jobs | `POST /jobs/search` returns relevant jobs for natural-language queries |
| 3 ✅ | GitHub analysis of public repos by username: deterministic manifest parsing, then LLM extraction as schema-validated structured output, every skill linked to file-path evidence | Username in, evidence-backed skill profile out |
| 4 ✅ | LLM job-skill extraction; matching and ranking with a visible score breakdown; skill-gap analysis | "Top jobs for you" with reasons and missing skills |
| 5 ✅ | Career agent: a tool-calling loop (profile, search, job details, skill gaps) with conversation memory | Answers come from tool results, with evidence IDs |
| 6 ✅ | Evals: labeled queries (Precision@K, NDCG for keyword vs. vector vs. hybrid), extraction accuracy, agent tool-choice accuracy; web app | Results table in the README |
| 7 ✅ | Deploy (free: Hugging Face Spaces + Neon + GitHub Actions), demo script, README polish | Live link |

## Deliberately not in this week

Login/OAuth, private repositories, token encryption, a task queue (Redis/Dramatiq),
and recruiter features. Each is a reasonable next step and is listed as
such, so the core (search, matching, agent, evals) gets the time.
