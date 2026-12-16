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

## D11. Two extractors, one rule: no evidence, no skill (Day 3)

**Decision:** Skills come from (a) deterministic rules over manifests and configs and
(b) an LLM reading a sample of source code. Both must point at a file and line range.
**Why:** Rules are free, fast and always right about what a manifest lists, but a
dependency only shows a technology is *used*. Code shows what someone *built*. The LLM is
good at reading code but can invent things, so its claims are treated as untrusted until
checked.
**Statuses:** `detected` (manifest, config, README, or a "demonstrated" claim whose only
surviving evidence is config) and `demonstrated` (cited source or test code). A third
status, `validated`, is reserved for a later assessment step; the LLM can never set it.

## D12. The model cites line numbers; code verifies them (Day 3)

**Decision:** Files are sent with line numbers and an id. The model returns
`(file_id, line_start, line_end, reason)` per citation through structured output (a JSON
schema built from Pydantic models, every object closed). Code then drops any citation
whose file wasn't sent, whose lines don't exist, whose range is over 80 lines, or whose
lines are blank. Skills with no valid citation are removed. Drops are counted per run
(`citations_dropped / citations_total`), which becomes a quality metric on Day 6.
**Why:** "Valid JSON" is not "true". Checking citations against the real file is cheap
and catches the most damaging failure: confident skills with made-up evidence.

## D13. Repository content is untrusted input (Day 3)

**Decision:** Never fetch `.env`, keys, certificates, vendored or generated files. Redact
key-shaped strings before anything is stored or sent. Wrap file content in
`<untrusted_file>` tags and tell the model it is data, not instructions. The output is a
fixed schema with no actions, so a prompt injection in a README can at worst produce a
wrong claim, and that claim still needs a valid citation.
**Also:** analysis never infers who wrote the code or how good the author is. Commit
authorship isn't checked yet, so a profile describes the *repositories*, which is stated
in the UI copy rather than implied.

## D14. Claude behind a provider-neutral interface; confidence from code (Day 3)

**Decision:** `LLMClient.extract(system, user, schema) -> validated Pydantic object` is the
only thing the app depends on. The Claude implementation uses `claude-opus-5-5` with
`effort=low` (a focused extraction task; raise it only if evals show gains), server-side
refusal fallbacks, a refusal check before reading content, and one retry on invalid output.
Confidence per evidence item is a fixed table (manifest 0.40, language file 0.50, LLM
"detected" 0.40, demonstrated in source 0.75, in a test 0.80); per skill it is the best item
plus 0.05 per extra repository, capped at 0.95.
**Why:** Numbers a model assigns to itself are not calibrated and change between runs. A
table is predictable, explainable in an interview, and can be calibrated later against
labeled data. Swapping providers means one new class, nothing else.
**Cost control:** at most 6 repositories, 12 source files and 150 KB of text per repository;
the token counts of every run are stored on `analysis_runs`.

## D15. Job skills by rules that read the posting's structure (Day 4)

**Decision:** A skill is *required* unless it appears under a "Nice to have / Preferred /
Bonus" heading or on a line that says "a plus", "preferred", "exposure to"; skills under
"Benefits", "About us" or legal headings, in the company's opening paragraph, or naming the
company's own product (MongoDB at MongoDB, Elasticsearch at Elastic) are ignored. A skill
in the title is required. Each skill keeps the sentence it came from.
**Why:** Postings already say what's required; reading their structure is free, instant
and reproducible for 5,300 jobs. Checking samples caught real errors before they reached
ranking: every MongoDB sales job "required" MongoDB, "customers can be more agile" counted
as Agile, "Excel at working with customers" as Excel. Words that are also English
("Go", "React", "REST", "Excel", "Express", "C") have case-sensitive patterns, each covered
by a true and a false test.
**LLM:** optional, on a sample; it only *adds* skills, and each needs a quote that appears
verbatim in the posting, the same idea as verified line citations in D12.
**Versioned:** `jobs.skills_version = rules-vN:<content_hash>`, so changing the rules or a
job re-extracts exactly what's affected.

## D16. A linear score with published weights, not a learned ranker (Day 4)

**Decision:** `100 × (0.55 skills + 0.20 semantic + 0.15 level + 0.10 freshness)`. Skill
coverage weights required 1 / preferred 0.5, credits demonstrated 1.0 / detected 0.6 /
implied 0.4, and adds 1 to the denominator so a one-skill job can't hit 100%. Semantic
similarity is rescaled from the range actually measured on live data (p10 0.53, p90 0.65),
not an assumed one; the first guess (0.55–0.85) made that component nearly constant.
**Why:** With no labeled data, a learned model would only learn my guesses, but hidden. A
linear score is explainable item by item ("you have 4 of 6 required skills") and every
response includes the components, so the total can be checked by hand. Day 6 tunes the
weights against labeled matches.

## D17. Filter what a profile can't speak to (Day 4)

**Decision:** Matching only scores jobs at a compatible level, in engineering/data functions
by default, that share at least one skill with the profile. Near-duplicate postings are
folded into the best one.
**Why:** A GitHub profile says nothing about fit for sales or design roles, and an intern
shouldn't see "Senior Staff Engineer" at any score. A job with no shared skill can't be
explained, so it isn't shown. These are filters, not penalties, because a penalty still
lets a bad job win when everything else is weak. That is exactly how Product Design and
Account Executive roles reached the top in the first live run.

## D18. Skill gaps ranked by score gain, not by frequency (Day 4)

**Decision:** For each skill your top 30 matches ask for, re-score each job as if you had
demonstrated it and average the gain. Split into *learn* (missing) and *strengthen*
(only detected or implied).
**Why:** "Most frequent skill in job ads" is the same list for everyone. Gain is specific
to your profile and the jobs that already suit you, weights required above preferred
automatically, and comes from the same formula as ranking, so the two never disagree.
Implications (FastAPI implies Python and REST APIs, pgvector implies PostgreSQL and SQL)
give partial credit and always name the skill that implied them.


## D19. A hand-written tool loop on the Messages API (Day 5)

**Choice:** the agent loop is our own code (`modules/agent/loop.py`, about 150 lines), calling
the Messages API with tools. Not the SDK's tool runner, not a hosted agent platform.
**Why:** the loop is where the product's guarantees live, and each needs control a generic
runner doesn't give: write messages to Postgres only after the call that follows them
succeeds; repair a conversation that crashed between a tool call and its result; tell the
model to answer when the step limit is reached, and still close every open tool call; check
citations against the IDs tools returned. The tools need our database and embedding model
in-process, so a hosted sandbox would add an API hop for every call. Anthropic's Managed
Agents would be the choice for long-running agents that need their own file system and
compute; this agent only needs six fast database queries.
**Trade-off:** we own retries, limits and persistence ourselves, so they have tests (the
model is scripted in tests; one test runs the real SDK against a mocked HTTP layer).

## D20. Append-only history, thinking blocks replayed unchanged (Day 5)

**Choice:** a conversation is a list of messages stored exactly as sent or received, never
edited. The system prompt and tool list are constants. Per-user context (login, date,
remembered facts) goes in the first user message, not the system prompt.
**Why:** on this model each thinking block is bound to the exact history before it; editing,
reordering or deleting an earlier message invalidates every later block (and can be
rejected). Append-only also keeps the prompt cache valid: with `cache_control` on the
request, each tool step re-reads the conversation from cache and pays full price only for
the new part. A refusal is the one thing not replayed: the declined response is replaced by
a fixed reply before it is stored.
**Trade-off:** no client-side trimming of old turns. Conversations here are short (tool
results are 2-5k characters); if they grow, server-side compaction is the append-safe
option.

## D21. Citations checked by code, memory written only by a tool (Day 5)

**Choice:** the agent cites `[job:<id>]` and `[evidence:<id>]`. After each answer, code
collects every `job_id` / `evidence_id` that tool results contained in the conversation and
marks each citation verified or not; the API returns the count of unverified ones. Long-term
memory is written only through the `remember` tool (one sentence, deduplicated, capped at 50
per candidate), never by parsing the conversation.
**Why:** "answers come from tool results" should be measurable, not a hope in the prompt. An
ID the tools never returned is a fabrication by definition, and the check costs nothing at
runtime. The unverified-citation rate becomes an eval metric on Day 6. Memory through a tool
makes every write visible in the tool-call log and easy to delete (`DELETE /agent/memories`).
**Trade-off:** the check proves a cited job exists in the conversation, not that the sentence
about it is right; that needs an LLM judge or labelled answers (Day 6).


## D22. Free by default: Groq or Ollama, Claude optional (Day 5)

**Choice:** the default LLM provider is Groq's free tier (`openai/gpt-oss-120b`, no card).
Ollama (a model on your own computer) and any OpenAI-compatible server work through the same
adapter (`integrations/llm/openai_compat.py`, plain httpx). Claude stays available with
`LLM_PROVIDER=anthropic`.
**Why:** the app should be usable by students, who are its users, at no cost. Search,
matching and skill gaps never needed an LLM. The two LLM features were already behind a
provider-neutral interface, so this is one new class per interface and no change to the
pipeline, the agent loop or the stored conversation format (thinking blocks, Claude-only,
are simply not sent to other providers).
**Free-tier constraints, handled in code:**
- Groq counts each whole request, prompt **plus the reserved `max_tokens`**, against 8,000
  tokens per minute. Found the hard way: a ~3,900-token agent request with 4,096 answer
  tokens reserved was refused ("Requested 8035"). So on Groq every request gets a 7,000-token
  budget (`LLM_REQUEST_TOKEN_BUDGET`): `max_tokens` is lowered to the room the prompt leaves.
  If Groq still says "Limit L, Requested N", its own prompt count (N − max_tokens) sets the
  answer room for one retry.
- In long agent conversations, older tool results are replaced by a one-line note in the
  copy sent to the model (oldest first, never the round being answered) until the request
  fits. The stored conversation and the citation check keep everything.
- Also on Groq: 12 KB of code per repository instead of 150 KB (`ANALYSIS_MAX_TOTAL_BYTES`),
  and low agent effort (less hidden reasoning per step). Values set in `.env` win.
- A 429 waits as long as the server asks (Retry-After or Groq's reset headers) and retries.
- Servers without `json_schema` output (found on llama-cpp-python; older Ollama) fall back to
  `json_object` with the schema in the prompt. Pydantic validates either way.
- Found by running the agent against a real local server: null assistant content next to tool
  calls is rejected by some servers (we send ""), some report bad requests as HTTP 500 (not
  retried), and some end a tool call with `finish_reason: stop` (treated as tool use).
**Trade-off:** a smaller open model makes more mistakes than Claude in code reading and tool
choice. The citation check (D21) catches made-up IDs whichever model answers, and Day 6's
evals will measure the difference instead of assuming it.

## D23. Evals: pooled graded labels, honest about their limits (Day 6)

**Choice:** search is judged TREC-style. For each of 22 queries the top results of keyword,
semantic and hybrid search (and of the weight ablation) are pooled, and every pooled job gets
a grade: 0 not relevant, 1 partly, 2 a clear fit. Labels are keyed by `source:external_id`, so
they survive re-ingestion on another machine. Metrics are P@10, NDCG@10 (the ideal ranking
uses every judged job for the query, not just the retrieved ones), MRR, judged@10 coverage,
and a count of failed queries (NDCG < 0.3), because the average hides the worst case.
Extraction is scored with micro precision/recall/F1 against 11 postings labelled by hand, plus
required-vs-preferred accuracy. The agent is scored per scenario on tool choice, arguments,
answering, and the unverified-citation rate.
**Why:** pooling is the standard way to judge ranked lists without labelling 5,300 jobs per
query; reporting judged@10 shows the pool was deep enough (it is 1.0 for every mode).
**Caveats:** the judgments were made by Claude from each job's title, company and extracted
skills, then spot-checked, not by several independent people, so treat differences of a few
points as noise. 22 queries is small. The agent eval calls a real LLM and is not run in CI
(a scripted model checks the scoring code instead).
**Outcome:** semantic-only search has the best average; hybrid has the fewest failures. Hybrid
stays the default and the ablation is reported rather than tuned on the same 22 queries.

## D24. The web app: an editorial design, no backend changes (Day 6)

**Choice:** React 19 + TypeScript on Vite, Tailwind CSS v4, TanStack Query for server state,
React Router. The app talks only to the existing API (the dev server proxies `/api`, so no
CORS change). The look is editorial rather than "dashboard": warm paper and ink colours, a
serif (Instrument Serif) for headlines and numbers, Geist for text, mono labels, hairline
rules, one deep-green accent. Skill states have one visual language everywhere (solid dot
demonstrated, half detected, ring implied, dashed missing).
**Why:** the product's promise is evidence, so the interface puts the evidence one click
away: every match opens to its score breakdown, the job's own words, and a permalink to the
lines of your code; agent answers show numbered sources, and a source the backend could not
verify is struck through in red rather than hidden. No sign-up: a GitHub username is the
session (kept in localStorage), which matches the API.
**Details that matter:** the agent page is code-split (the markdown renderer loads on first
visit); dark mode follows the system and is set before first paint; filters are debounced;
reduced motion is respected; dialogs close on Esc and return focus.

## D25. Free hosting: one image on Render, Postgres on Neon (Day 7)

**Choice:** a root `Dockerfile` builds the web app with Node and serves it from FastAPI
(`STATIC_DIR`), so the whole product is one container and one URL. It runs as a free Render
web service (`render.yaml`), redeployed when CI passes on `main`; the database is Neon
(Postgres 17 + pgvector); a daily GitHub Actions job refreshes jobs straight into Neon.
**Why:** it has to cost nothing for a student to run, with no card. The first plan was a
Hugging Face Docker Space (16 GB RAM), but in 2026 Hugging Face made Docker Spaces need a paid
plan. Render's free tier still has no card, builds the Dockerfile from GitHub and wakes on
request; Neon's free 0.5 GB fits the ~140 MB database. Ingestion runs in GitHub Actions, not
in the web container, so a refresh never competes with visitors and the index stays fresh
while the service sleeps.
**Fitting 512 MB, measured:** idle the API used 372 MB (the embedding model is ~230 MB of
it) and bursts of parallel requests reached 745 MB. A ranking itself needs ~20 MB (traced),
so the growth was the allocator: glibc gives each thread its own arena. One arena
(`MALLOC_ARENA_MAX=1`) with eager trimming, no ONNX Runtime memory arena, one ONNX thread,
one ranking at a time and 8 request threads bring it to 316 MB idle and 457 MB peak over
bursts of 60 mixed requests, with no growth over 120 sequential ones. Measured query time
went from 76 to 88 ms on a full core; a free instance has 0.1 CPU, so expect about 1 s.
**Public-facing safeguards:** one Groq key and one GitHub token are shared by every visitor,
so the two endpoints that spend them (GitHub analysis, agent messages) are limited per IP
with a sliding one-hour window, in memory (one instance). The client IP comes from the
proxy header only when `TRUST_PROXY_HEADERS` is set. Error details stay in logs. Hosted
database URLs (`postgres://`, `postgresql://`) are converted to the psycopg driver.
**Trade-offs:** the free service sleeps after 15 minutes without visitors and takes about a
minute to wake; in-memory limits reset on restart and would not hold across instances.

## D26. Resume upload: stateless, with weaker credit than code (level-up)

**Choice:** `POST /resume/analyze` parses PDF (pypdf), DOCX (stdlib zip + XML) or text in
memory, finds catalogue skills, and returns the analysis; nothing is stored. Matching and
per-job fit take the analysis back from the client. A skill used in a bullet is
**described** (credit 0.5), one only in a skills list is **listed** (0.3), against
**demonstrated** 1.0 and **detected** 0.6 from code. With a GitHub login too, the stronger
status wins per skill.
**Why:** a resume is a claim, code is evidence; the ranking should say so. Keeping the file off
the server avoids storing personal data at all. Limits (2 MB, 6 pages, 30k characters, 5 MB of
DOCX XML) stop zip bombs and huge uploads. Scanned PDFs get a clear "no text" error rather
than an empty profile.
**Fit view:** per job, coverage of the required skills and three kinds of advice: *missing*
(learn it), *show* (you only list it, so add a bullet), *name it* (you used it but never said
the word the job uses).

## D27. Supervised outreach, not automated mass email (level-up)

**Asked for:** an agent that writes and sends thousands of cold emails a day.
**Choice:** a supervised flow. For one job: find 1–3 public contacts, draft one email grounded
in your proven skills, have a judge review it, and **you** open it in your own Gmail and press
send. A tracker enforces a daily cap (15), one email per person per job, one follow-up after 5
business days, and a do-not-contact list (addresses or whole domains).
**Why:** unsolicited bulk email from a personal account breaks CAN-SPAM, GDPR and India's DPDP
Act expectations, gets the Gmail account rate-limited or suspended within days, and makes the
student look like spam to exactly the companies they want. Reply rates for specific,
proof-linked notes are far higher than for volume. The server never sends mail, so the
product cannot be turned into a spam cannon.

## D28. Contacts from public sources only (level-up)

**Choice:** three sources, each labelled in the UI: (1) addresses printed in the job post;
(2) public members of the company's GitHub org who chose to publish an email on the
company's domain (noreply addresses dropped; a personal address such as gmail.com is never
shown, and an unverified first.last guess at the work address links to their profile instead,
because live QA showed most published addresses are personal); (3) name-and-domain pattern guesses marked *unverified*, never on
personal domains (gmail.com etc.). Org lookups are cached for 24 hours.
**Why:** free, within each source's terms, and honest about certainty. Paid enrichment APIs
(and LinkedIn scraping) were ruled out by the free-only constraint and by their terms.

## D29. A decision layer: probabilities from a judge, the threshold in code (level-up)

**Choice:** `decide(judge, question, choices, ctx, threshold, fallback, backup)`. A judge
returns a probability for each fixed choice (`send`, `revise`, `dont_send`); code normalises
them, applies the threshold (0.6), and falls back to a rule judge if the LLM fails or returns
nonsense. Deterministic lint checks run first (subject length, word count, placeholders, spam
phrases, links only to your own proof, a specific detail, a question); **any failed check
means the answer is never "send"**, whatever the model says.
**Why:** this is the useful core of "decision model" products: a calibrated-looking
distribution over a small set of actions, with the cut-off owned by code, logged and
testable. It works with the free LLM or with no LLM at all.

## D30. Monorepo (Bun + Turborepo) and a new look (level-up)

**Monorepo:** `apps/api` (Python, uv), `apps/web` (React), `packages/api-types` (TypeScript
types generated from the FastAPI OpenAPI schema). Bun workspaces install; Turborepo runs
`lint`, `typecheck`, `test` and `build` across packages with caching. The Python app keeps uv;
its `package.json` only wraps uv so Turbo can schedule it. CI regenerates the types and fails
on drift, so the web app cannot silently fall out of step with the API.
**Design (supersedes D24's look):** the editorial style read as generic. The new style is
bold and consumer: a cream and ink palette, Bricolage Grotesque for display, Geist for text,
"sticker" cards with a solid offset shadow, and colours with one meaning each (mint = proven,
sun = worth learning, coral = action, lilac = info). Motion is small and respects reduced
motion.
**End-to-end tests:** Playwright drives the built app on desktop and phone viewports against
the real API and a seeded database (`app.seed_demo`, hashing embedder, no LLM key), so the
whole path — resume → matches → fit → draft → judge → tracker → do-not-contact — is tested
offline and repeatably in CI.

## D31. A claim check: the email may only say what the resume or code backs (after QA)

**Found in live QA:** a model-written draft called the test candidate "a senior CS student"
with "strong SQL and data modeling skills"; the resume said neither, yet the judge rated it
85% send.
**Choice:** a deterministic check in code, not another model call. It reads only
first-person sentences and bullet lines (so "the role asks for Kubernetes" is not a claim),
drops text quoted word for word from the resume, and flags: catalogue skills the sender
doesn't hold (from GitHub or the resume), numbers and "N years" that appear nowhere in their
resume or profile, and self-ratings ("senior", "strong", "expert", "final-year", ...) the
resume doesn't use. Any flag blocks sending, like every other failed check; the prompt also
tells the model not to describe the sender beyond the context.
**Trade-offs:** it can't see skills outside the catalogue ("data modeling") or a paraphrased
false claim with no skill, number or rating in it; the user still reads every email.

## D32. A precise-tool look (supersedes D30's design)

**Why:** the bold consumer style (cream, stickers with offset shadows, tilted cards) read as
playful, not professional, for a tool people use to apply for jobs.
**Choice:** a dense, quiet tool in the style of Linear or Raycast. Dark by default with a
light toggle; one grey scale and a single indigo accent for actions; Geist only; 1px
borders, no offset shadows or rotation; dense match rows with a mono rank, a thin stacked
score bar and a mono score; and a ⌘K / Ctrl+K command menu to jump to any page, switch the
theme or search jobs. Colour still carries one meaning each: green = proven, amber = worth
learning, red = blocked.
**Kept:** every API call, every route and every label the end-to-end tests rely on; no
backend change.

## D33. Open the app on the rule results; let the AI finish in the background

**Found:** a live analysis of 4 repositories took 233 s. Groq's free tier allows 8,000
tokens per minute on every model, so the AI reads about one repository a minute, and failed
AI answers were retried after another rate-limit wait. One empty repository counted as a
failure.
**Choice:** two phases. (A) Every repository is fetched from GitHub in parallel (and each
repository's files in parallel) and read by the rules; the results are stored and the run
becomes `enriching`, so the reading screen opens the app within seconds. (B) The AI reads one
repository at a time and replaces that repository's evidence with rules + AI as soon as it
finishes. `GET /profiles/{login}/skills` reports `ai_reading`, and the web app polls while it
is true, shows a note on the Overview and rescores matches as skills are upgraded. A run left
`enriching` for over 20 minutes (say, after a restart) no longer counts as reading. Empty
repositories (GitHub 409) are `skipped`, not failed.
**Trade-off:** for a minute or two, matches use detected skills only and then improve. The
total AI time is unchanged; only the waiting moved off the user's screen.
**Follow-ups (same day):** a cut-off AI answer (`max_tokens`) is no longer resent as is:
the clients raise `LLMTruncated` at once and the analysis retries once with about half the
code (configs first); Groq's "Failed to validate JSON" (strict output that broke off) gets
the same retry. On a re-read, a repository that already has AI evidence keeps it on
screen until the new AI pass replaces it; if that pass fails, fresh rule results are stored.
