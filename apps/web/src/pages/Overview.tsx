import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowRight, ArrowUpRight } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { JobDrawer } from "../components/JobDrawer";
import { MatchListSkeleton, MatchRow } from "../components/MatchRow";
import { Button, ErrorNote, Segmented, Skeleton, SkillChip } from "../components/ui";
import { api, type JobMatch, type Level } from "../lib/api";
import { greeting, plural } from "../lib/format";
import { LEVEL_OPTIONS, LEVELS, usePref } from "../lib/prefs";
import { useLogin } from "../lib/session";
import { useProfile } from "./AppLayout";

const PROMPTS = [
  "Which of my matches should I apply to first, and why?",
  "What one skill would open up the most roles for me?",
  "Find remote backend roles that fit what I've built.",
];

export function Overview() {
  const login = useLogin()!;
  const navigate = useNavigate();
  const [level, setLevel] = usePref<Level>("level", "intern", LEVELS);
  const [open, setOpen] = useState<JobMatch | null>(null);
  const profile = useProfile(login);
  const matches = useQuery({ queryKey: ["matches", login, level, "", "", ""], queryFn: () => api.matches(login, { level }, 5) });
  const gaps = useQuery({ queryKey: ["gaps", login, level, ""], queryFn: () => api.gaps(login, { level }, 4) });
  const reread = useMutation({ mutationFn: () => api.analyse(login), onSuccess: (run) => navigate(`/analyze/${run.id}`) });

  const demonstrated = profile.data?.demonstrated ?? [];
  const detected = profile.data?.detected ?? [];
  const aiReading = profile.data?.ai_reading ?? false;
  const rulesOnly = profile.data && !aiReading && demonstrated.length === 0 && detected.length > 0;

  return (
    <div className="mx-auto max-w-6xl px-6 py-10 lg:px-10 lg:py-14">
      <header className="rise flex flex-wrap items-end justify-between gap-6">
        <div>
          <p className="eyebrow">{new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}</p>
          <h1 className="mt-2 font-display text-[2rem] leading-[1.1] tracking-[-0.02em] text-ink">
            {greeting()}, {login}.
          </h1>
          <p className="mt-3 text-[15px] text-ink-2">
            {profile.data ? (
              <>
                {demonstrated.length > 0 ? (
                  <>
                    <span className="text-ink">{plural(demonstrated.length, "skill")} proven in code</span>
                    {" · "}
                    {detected.length} detected
                  </>
                ) : (
                  <>
                    <span className="text-ink">{plural(detected.length, "skill")} detected</span>, none proven in code yet
                  </>
                )}
                {" · "}{plural(profile.data.repositories.length, "repository")}
                {matches.data && <> · {matches.data.jobs_scored.toLocaleString()} roles scored</>}
              </>
            ) : (
              <span className="inline-block h-4 w-72 skeleton align-middle" />
            )}
          </p>
        </div>
        <Segmented label="Target level" value={level} options={[...LEVEL_OPTIONS]} onChange={setLevel} />
      </header>

      {aiReading && (
        <div className="rise mt-8 flex items-center gap-3 rounded-lg border border-rule bg-surface px-3.5 py-3.5" role="status">
          <span className="relative flex size-2.5 shrink-0">
            <span className="absolute inline-flex size-full animate-ping rounded-full bg-chart-1 opacity-60" />
            <span className="relative inline-flex size-2.5 rounded-full bg-chart-1" />
          </span>
          <p className="text-sm text-ink-2">
            <span className="font-medium text-ink">The AI is still reading your code.</span> Skills turn from detected to
            proven as each repository finishes, and your matches update on their own. About a minute per repository.
          </p>
        </div>
      )}

      {rulesOnly && (
        <div className="rise mt-8 flex flex-wrap items-center justify-between gap-4 rounded-lg border border-brass/30 bg-brass-soft/50 px-3.5 py-4">
          <p className="max-w-2xl text-sm text-ink-2">
            <span className="font-medium text-ink">Your skills are detected, not yet proven.</span> They come from dependency
            files only. Re-read with AI to link skills to the code that uses them — proven skills score higher.
          </p>
          <Button variant="secondary" busy={reread.isPending} onClick={() => reread.mutate()}>
            Re-read with AI
          </Button>
        </div>
      )}

      <div className="mt-10 grid gap-8 lg:grid-cols-[1.6fr_1fr] lg:items-start">
        <section className="rise overflow-hidden sticker rounded-xl bg-surface [animation-delay:60ms]">
          <div className="flex items-center justify-between border-b border-rule px-5 py-4">
            <h2 className="font-display text-2xl text-ink">Best matches</h2>
            <Link to="/app/matches" className="inline-flex items-center gap-1 text-sm text-ink-2 hover:text-ink">
              All matches <ArrowRight className="size-3.5" />
            </Link>
          </div>
          {matches.isPending && <MatchListSkeleton />}
          {matches.error && (
            <div className="p-5">
              <ErrorNote error={matches.error} />
            </div>
          )}
          {matches.data && matches.data.items.length === 0 && (
            <p className="px-5 py-10 text-center text-sm text-ink-3">No matches at this level yet. Try another level.</p>
          )}
          {matches.data && (
            <ul className="divide-y divide-rule">
              {matches.data.items.map((m, i) => (
                <MatchRow key={m.job.id} match={m} rank={i + 1} onOpen={() => setOpen(m)} compact />
              ))}
            </ul>
          )}
        </section>

        <div className="space-y-8">
          <section className="rise sticker rounded-xl bg-surface [animation-delay:120ms]">
            <div className="flex items-center justify-between border-b border-rule px-5 py-4">
              <h2 className="font-display text-2xl text-ink">Learn next</h2>
              <Link to="/app/learn" className="inline-flex items-center gap-1 text-sm text-ink-2 hover:text-ink">
                Why <ArrowRight className="size-3.5" />
              </Link>
            </div>
            <ol className="divide-y divide-rule">
              {gaps.isPending &&
                Array.from({ length: 4 }, (_, i) => (
                  <li key={i} className="px-5 py-3.5">
                    <Skeleton className="h-4 w-1/2" />
                  </li>
                ))}
              {gaps.data?.gaps.map((g) => (
                <li key={g.skill} className="flex items-baseline justify-between gap-4 px-5 py-3.5">
                  <div className="min-w-0">
                    <p className="flex items-center gap-2 text-[15px] font-medium text-ink">
                      {g.skill}
                      {g.kind === "strengthen" && (
                        <span className="rounded-full border border-rule px-1.5 py-px font-mono text-[10px] uppercase tracking-wider text-ink-3">
                          prove it
                        </span>
                      )}
                    </p>
                    <p className="truncate text-xs text-ink-3">
                      asked for in {g.required_in + g.preferred_in} of your top {gaps.data.jobs_considered} matches
                    </p>
                  </div>
                  <span className="shrink-0 font-mono text-sm text-brass tabular">+{g.avg_score_gain.toFixed(1)}</span>
                </li>
              ))}
              {gaps.error && (
                <li className="p-5">
                  <ErrorNote error={gaps.error} />
                </li>
              )}
            </ol>
          </section>

          <section className="rise rounded-lg border border-rule bg-surface p-6 [animation-delay:180ms]">
            <p className="font-mono text-[11px] tracking-[0.08em] text-ink-3 uppercase">Career agent</p>
            <h2 className="mt-2 font-display text-xl leading-tight text-ink">Ask about your matches.</h2>
            <p className="mt-1.5 text-sm text-ink-2">Answers cite the jobs and code they rely on.</p>
            <ul className="mt-5 space-y-1.5">
              {PROMPTS.map((p) => (
                <li key={p}>
                  <Link
                    to={`/app/ask?q=${encodeURIComponent(p)}`}
                    className="group flex items-start justify-between gap-3 rounded-md border border-rule px-3 py-2 text-sm text-ink-2 transition-colors hover:border-rule-strong hover:bg-sunken hover:text-ink"
                  >
                    {p}
                    <ArrowUpRight className="mt-0.5 size-3.5 shrink-0 opacity-50 group-hover:opacity-100" />
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>

      <section className="rise mt-12 [animation-delay:240ms]">
        <div className="flex items-baseline justify-between gap-4">
          <h2 className="font-display text-2xl text-ink">Your proof</h2>
          <Link to="/app/proof" className="inline-flex items-center gap-1 text-sm text-ink-2 hover:text-ink">
            See the evidence <ArrowRight className="size-3.5" />
          </Link>
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          {profile.isPending && Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-7 w-24 rounded-full" />)}
          {demonstrated.map((s) => (
            <SkillChip key={s.name} name={s.name} state="demonstrated" />
          ))}
          {detected.map((s) => (
            <SkillChip key={s.name} name={s.name} state="detected" />
          ))}
        </div>
      </section>

      {open && <JobDrawer jobId={open.job.id} match={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
