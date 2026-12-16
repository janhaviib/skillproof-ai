import type { JobMatch } from "../lib/api";
import { ago, where } from "../lib/format";
import { cx, ScoreBar, StatusDot } from "./ui";

export function MatchRow({ match, rank, onOpen, compact }: { match: JobMatch; rank: number; onOpen: () => void; compact?: boolean }) {
  const { job } = match;
  const meta = [...where(job), ago(job.posted_at)].filter(Boolean);
  const proven = match.matched.filter((m) => m.your_status === "demonstrated").length;
  const shown = match.matched.filter((m) => m.your_status === "described").length;
  return (
    <li>
      <button
        onClick={onOpen}
        className={cx(
          "group grid w-full grid-cols-[2rem_1fr_auto] items-center gap-4 text-left transition-colors hover:bg-brass-soft/40 sm:grid-cols-[2.5rem_1fr_9rem]",
          compact ? "px-4 py-3.5" : "px-5 py-4",
        )}
      >
        <span
          className={cx(
            "grid size-8 place-items-center rounded-full border-2 border-rule-strong font-display text-sm tabular",
            rank === 1 ? "bg-sun text-[#17121f]" : rank <= 3 ? "bg-lilac-soft text-ink" : "bg-surface text-ink-2",
          )}
        >
          {rank}
        </span>
        <span className="min-w-0">
          <span className="block truncate text-[15px] font-medium text-ink group-hover:underline group-hover:decoration-rule-strong group-hover:underline-offset-4">
            {job.title}
          </span>
          <span className="mt-0.5 block truncate text-sm text-ink-3">
            {job.company_name}
            {meta.length > 0 && ` · ${meta.join(" · ")}`}
          </span>
          {!compact && (
            <span className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-2">
              <span className="inline-flex items-center gap-1.5">
                <StatusDot state={proven > 0 ? "demonstrated" : "detected"} />
                {match.matched.length} of your skills{proven > 0 && <span className="text-ink-3"> · {proven} proven in code</span>}
                {shown > 0 && <span className="text-ink-3"> · {shown} in your bullets</span>}
              </span>
              {match.missing_required.length > 0 && (
                <span className="inline-flex items-center gap-1.5">
                  <StatusDot state="missing" />
                  {match.missing_required.length} to learn
                </span>
              )}
            </span>
          )}
        </span>
        <span className="flex flex-col items-end gap-2">
          <span className="font-display text-[2.1rem] leading-none text-ink tabular">{Math.round(match.score)}</span>
          <ScoreBar breakdown={match.breakdown} className="hidden w-full sm:block" />
        </span>
      </button>
    </li>
  );
}

export function MatchListSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <ul className="divide-y divide-rule">
      {Array.from({ length: rows }, (_, i) => (
        <li key={i} className="grid grid-cols-[2.5rem_1fr_6rem] items-center gap-4 px-5 py-4">
          <div className="skeleton h-5 w-5" />
          <div className="space-y-2">
            <div className="skeleton h-4 w-2/3" />
            <div className="skeleton h-3 w-1/3" />
          </div>
          <div className="skeleton ml-auto h-7 w-10" />
        </li>
      ))}
    </ul>
  );
}
