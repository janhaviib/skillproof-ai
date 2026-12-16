# Search quality notes

Observations from running real queries against the live index (5,318 jobs). These
become test cases for the Day 6 evals. Each records what we saw, why, and what fixes it.

## Fixed

| Query | Problem | Cause | Fix |
|---|---|---|---|
| `python backend internship` (keyword) | 0 results | Postgres full-text defaults to AND: no job has all 3 words | OR semantics + ranking (D8) |

## Open (to fix in Day 4 ranking)

| Query | What we saw | Cause | Planned fix |
|---|---|---|---|
| `python backend internship` | Top hits are *Senior* Backend Engineer | Embeddings capture topic, not seniority; "internship" is one word of three | Experience-compatibility score in ranking; detect level words in the query |
| `first job building machine learning models` | Staff / Senior ML roles | Same | Same |
| `SDE 1` | `SDE-III` ranks first | Tokenizers see "SDE" and drop or ignore the numeral | Normalize level suffixes (I/II/III, 1/2/3) into experience level |
| `machine learning` | Near-duplicate titles (ML Engineer L2/L3/4 at one company) crowd the top | Same posting at several levels | Diversify results: limit per company/title family |

## Works well

- Exact technologies: `kubernetes` → Kubernetes/K8s SRE roles in both retrievers.
- Synonyms: semantic search finds "K8s" and "Frontend Developer" roles that keyword search
  ranks lower.
- Latency: 2–80 ms per query (keyword, semantic or hybrid) on a laptop-class CPU.
