# Roadmap: features worth adding

Ordered by how much each one adds to the product (and to how it reads in an interview) against
the effort. All of them can be built free.

## High value, small effort

1. **Application tracker.** Save a job, mark applied / interview / offer / rejected, and see
   it beside the outreach tracker. Same localStorage pattern; the board view is mostly UI.
2. **Job alerts.** "Email me new matches above 70 every Monday." The daily ingestion already
   knows which jobs are new; a weekly GitHub Actions job can rank them per subscribed profile
   and send through a free transactional tier (Resend or Brevo), one email per user per week.
3. **Tailored resume bullets.** For a chosen job, rewrite your existing bullets to name the
   skills the job asks for, **using only facts from your resume and repositories**. Reuses the
   draft linter (no invented links, no numbers that are not in the source).
4. **Interview prep from the gap.** For a match, generate 5 questions on the skills you have
   but only listed, with links to your own code to talk through.

## High value, more effort

5. **Accounts with GitHub OAuth.** Lets the tracker sync across devices, allows private repos
   for analysis, and stops anyone from viewing any public username's matches.
6. **Analysis job queue** (see [system design](system-design.md)). Faster responses, retries,
   and progress that survives a restart.
7. **Learning plan.** Turn "learn next" into a 2–4 week plan with one small project per skill,
   and re-score matches when the project lands on GitHub — closes the loop the product
   promises.
8. **More sources.** Ashby boards, Workable, and Indian startups' boards; YC's public job list.
9. **Eval dashboard in the app.** Show search nDCG, extraction precision and judge agreement
   over time; Elip-style teams love evals that are visible.

## Polish

10. Shareable proof card: a public page `skillproof.me/u/<login>` with demonstrated skills and
    their code links (opt-in).
11. Browser extension: show your SkillProof fit on any Greenhouse/Lever job page.
12. Reply detection: connect Gmail read-only (OAuth, user opt-in) to mark replies in the
    tracker automatically. Never send through it.

## Deliberately not on the list

- Mass or automated cold email (thousands a day). It breaks anti-spam law, gets the user's
  Gmail suspended, and burns the companies the user wants to work for. The supervised
  outreach flow is the version of this that works. See decision D27.
- Scraping LinkedIn or paid contact databases. Against their terms and not free.
