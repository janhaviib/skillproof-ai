# Demo script (about 2 minutes)

For a screen recording (Windows: Win+Alt+R with the Xbox Game Bar, or OBS). Use the live
link, a profile that has been analysed with AI, light mode, browser zoom 100%.

1. **Landing (10 s).** "Your code is the résumé." Type the username, press Enter.
2. **Analysis (15 s).** It pins each repository to a commit, reads a small set of files, and an
   LLM links each skill to exact lines. Every citation is checked by code; bad ones are dropped.
3. **Overview (15 s).** Proven vs detected skills, best matches, what to learn next.
4. **Open a match (30 s).** The score is a formula you can see: skills, role fit, level,
   freshness. For each skill: the job's own words, and "your proof" opens the exact lines on
   GitHub. Missing skills are listed with how much each would add.
5. **Search (15 s).** Same query in Words, Meaning and Hybrid: keyword search finds "Internal
   Audit" for "database internals", meaning search doesn't. Say the eval numbers (README).
6. **Ask the agent (30 s).** "Which of my matches should I apply to first, and why?" Point at
   the activity line (which tools it called), the numbered sources, and say that every
   citation is checked against what the tools returned; an unverified one would be struck
   through in red.
7. **Close (5 s).** Free to run (Groq, Neon, Hugging Face), evals in the README, link to repo.

Talking points if asked: why RRF and not a learned ranker (no labels yet; now there are 468),
why append-only history (prompt caching and valid reasoning blocks), how the free-tier token
budget is enforced, what the evals say semantic vs hybrid, what you would build next.
