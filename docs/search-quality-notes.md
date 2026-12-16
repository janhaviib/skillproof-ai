# Search quality notes

Observations from running real queries against the live index (5,318 jobs). These
become test cases for the Day 6 evals. Each records what we saw, why, and what fixes it.

## Fixed

| Query | Problem | Cause | Fix |
|---|---|---|---|
| `python backend internship` (keyword) | 0 results | Postgres full-text defaults to AND: no job has all 3 words | OR semantics + ranking (D8) |

## Fixed on Day 4 (in matching)

| Problem | Fix |
|---|---|
| Internship queries returned Senior roles | Matching takes a target level and only scores compatible levels (intern sees intern, entry, unknown); jobs asking for more years than the level allows are dropped |
| `SDE 1` vs `SDE-III` | Numbered titles are normalized: SDE-III / Engineer 3 are senior, SDE-1 / Engineer I entry, "Intermediate" mid. Applied to every job on the next refresh |
| Near-duplicate titles crowd the top | Postings from one company whose titles differ only by location, team suffix or number are folded into one result (`similar_postings`) |
| Sales/design/PM roles matched on "SQL" | Job function from the title; matching shows engineering and data roles by default (`functions=` to change) |

## Still open

| Problem | Why | Next |
|---|---|---|
| Plain `/jobs/search` still ignores seniority in the query text | Search has a level *filter*, but doesn't read "internship" out of the query | Day 5: the agent turns "internships in India" into filters before searching |
| Unknown-level jobs (about 11%) get a neutral level score | The posting doesn't say | Could ask the LLM; measure first (Day 6) |
| Weights are hand-picked | No labeled data yet | Day 6 evaluates them against labeled matches |
| A thin profile scores low everywhere | A rules-only profile has only "detected" skills (credit 0.6) | Expected: run the analysis with Claude so code evidence counts |

## Works well

- Exact technologies: `kubernetes` → Kubernetes/K8s SRE roles in both retrievers.
- Synonyms: semantic search finds "K8s" and "Frontend Developer" roles that keyword search
  ranks lower.
- Latency: 2–80 ms per query (keyword, semantic or hybrid) on a laptop-class CPU.

## Measured on Day 6

The evals (`python -m app.evals search`) put numbers on the notes above: semantic search
NDCG@10 0.663, hybrid 0.618, keyword 0.475 over 22 labelled queries. Keyword search fails on
8 of them, mostly through stemming ("database internals" → *Internal Audit*, "computer
vision" → *Compute Platform*); semantic search fails on 2 ("android kotlin" scores 0.0);
hybrid fails on 1. Full table and the keyword-weight ablation are in the README.
