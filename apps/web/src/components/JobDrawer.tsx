import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Send, X } from "lucide-react";
import { Link } from "react-router";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, type JobMatch } from "../lib/api";
import { ago, level, where } from "../lib/format";
import { cx, ErrorNote, Legend, ScoreBar, ScoreNumber, Skeleton, SkillChip, StatusDot } from "./ui";

/** Side panel with everything about one job. With a match, it also explains the score. */
export function JobDrawer({
  jobId,
  match,
  onClose,
  extra,
}: {
  jobId: string;
  match?: JobMatch;
  onClose: () => void;
  extra?: ReactNode;
}) {
  const job = useQuery({ queryKey: ["job", jobId], queryFn: () => api.job(jobId) });
  const panel = useRef<HTMLDivElement>(null);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    panel.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
      previous?.focus();
    };
  }, [onClose]);

  const summary = match?.job ?? job.data;
  const meta = summary
    ? [...where(summary), level(summary.experience_level), ago(summary.posted_at)].filter(Boolean)
    : [];
  const applyUrl = job.data?.apply_url ?? summary?.source_url;

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label={summary?.title ?? "Job"}>
      <div className="fade-in absolute inset-0 bg-ink/25 backdrop-blur-[2px]" onClick={onClose} />
      <div
        ref={panel}
        tabIndex={-1}
        className="drawer-in absolute inset-y-0 right-0 flex w-full max-w-[680px] flex-col border-l border-rule-strong bg-paper outline-none"
      >
        <div className="flex items-center justify-between border-b border-rule-strong px-6 py-3">
          <p className="eyebrow">{summary?.company_name ?? "Job"}</p>
          <button onClick={onClose} className="rounded-full p-1.5 text-ink-2 hover:bg-sunken hover:text-ink" aria-label="Close">
            <X className="size-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto">
          <div className="px-6 pt-7 pb-6">
            {summary ? (
              <>
                <h2 className="font-display text-[2rem] leading-[1.1] text-ink">{summary.title}</h2>
                <p className="mt-2 text-sm text-ink-2">
                  {summary.company_name}
                  {meta.length > 0 && <span className="text-ink-3"> · {meta.join(" · ")}</span>}
                </p>
              </>
            ) : (
              <div className="space-y-3">
                <Skeleton className="h-8 w-3/4" />
                <Skeleton className="h-4 w-1/2" />
              </div>
            )}
            <div className="mt-5 flex flex-wrap gap-3">
              {applyUrl && (
                <a
                  href={applyUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="border border-rule-strong hover:bg-sunken inline-flex h-9 items-center gap-2 rounded-md bg-coral text-white px-3.5 text-sm font-medium text-white"
                >
                  Apply on {summary?.source === "lever" ? "Lever" : "Greenhouse"}
                  <ArrowUpRight className="size-4" />
                </a>
              )}
              <Link
                to={`/app/outreach/new?job=${jobId}`}
                className="border border-rule-strong hover:bg-sunken inline-flex h-9 items-center gap-2 rounded-md bg-surface px-3.5 text-sm font-medium text-ink"
              >
                <Send className="size-4" /> Reach out
              </Link>
            </div>
          </div>

          {extra}
          {match && <MatchExplanation match={match} />}

          <section className="border-t border-rule-strong/10 px-6 py-6">
            <p className="eyebrow mb-3">The posting</p>
            {job.isPending && (
              <div className="space-y-2">
                {Array.from({ length: 6 }, (_, i) => (
                  <Skeleton key={i} className="h-4" />
                ))}
              </div>
            )}
            {job.error && <ErrorNote error={job.error} />}
            {job.data && (
              <div className="relative">
                <div
                  className={cx(
                    "space-y-3 text-[15px] leading-relaxed whitespace-pre-line text-ink-2",
                    !expanded && "max-h-80 overflow-hidden",
                  )}
                >
                  {job.data.description}
                </div>
                {!expanded && job.data.description.length > 900 && (
                  <div className="absolute inset-x-0 bottom-0 flex h-28 items-end justify-center bg-gradient-to-t from-paper via-paper/90 to-transparent">
                    <button onClick={() => setExpanded(true)} className="text-sm font-medium text-ink underline underline-offset-4">
                      Read the full posting
                    </button>
                  </div>
                )}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}

function MatchExplanation({ match }: { match: JobMatch }) {
  const missing = [...match.missing_required, ...match.missing_preferred];
  return (
    <>
      <section className="border-t border-rule-strong/10 px-6 py-6">
        <div className="flex items-end justify-between gap-4">
          <div>
            <p className="eyebrow">Match score</p>
            <div className="mt-2">
              <ScoreNumber value={match.score} size="lg" />
            </div>
          </div>
          {match.similar_postings > 0 && (
            <p className="max-w-[14rem] text-right text-xs text-ink-3">
              +{match.similar_postings} near-identical posting{match.similar_postings > 1 ? "s" : ""} folded into this one
            </p>
          )}
        </div>
        <ScoreBar breakdown={match.breakdown} showLegend className="mt-6" />
        {match.reasons.length > 0 && (
          <ul className="mt-6 space-y-2 text-sm text-ink-2">
            {match.reasons.map((r) => (
              <li key={r} className="flex gap-2.5">
                <span className="mt-2 size-1 shrink-0 rounded-full bg-ink-3" />
                {r}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="border-t border-rule-strong/10 px-6 py-6">
        <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
          <p className="eyebrow">What you bring · {match.matched.length}</p>
          <Legend states={[...new Set(match.matched.map((m) => m.your_status))]} />
        </div>
        {match.matched.length === 0 ? (
          <p className="text-sm text-ink-3">None of this job's listed skills show up in your work yet.</p>
        ) : (
          <ul className="divide-y divide-rule">
            {match.matched.map((m) => (
              <li key={m.skill} className="grid gap-1 py-3 sm:grid-cols-[11rem_1fr]">
                <div className="flex items-center gap-2 text-sm font-medium text-ink">
                  <StatusDot state={m.your_status} />
                  {m.skill}
                  {m.importance === "preferred" && <span className="text-xs font-normal text-ink-3">nice to have</span>}
                </div>
                <div className="text-sm text-ink-2">
                  <q className="text-ink-2 italic">{m.job_says}</q>
                  <div className="mt-1 text-xs text-ink-3">
                    {m.your_evidence ? (
                      <a href={m.your_evidence} target="_blank" rel="noreferrer" className="font-mono font-medium text-accent hover:underline">
                        your proof ↗
                      </a>
                    ) : m.your_quote ? (
                      <span>
                        your resume: <q className="text-ink-2">{m.your_quote}</q>
                      </span>
                    ) : m.implied_by ? (
                      <>implied by {m.implied_by}</>
                    ) : (
                      m.your_status
                    )}
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {missing.length > 0 && (
        <section className="border-t border-rule-strong/10 px-6 py-6">
          <p className="eyebrow mb-4">Worth learning · {missing.length}</p>
          <div className="flex flex-wrap gap-2">
            {match.missing_required.map((m) => (
              <SkillChip key={m.skill} name={m.skill} state="missing" title={`Required — “${m.job_says}”`} />
            ))}
            {match.missing_preferred.map((m) => (
              <SkillChip key={m.skill} name={`${m.skill} · optional`} state="missing" title={`Nice to have — “${m.job_says}”`} />
            ))}
          </div>
        </section>
      )}
    </>
  );
}
