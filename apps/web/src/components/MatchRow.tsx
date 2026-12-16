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
          "group grid w-full grid-cols-[1.5rem_1fr_auto] items-center gap-4 text-left transition-colors hover:bg-sunken sm:grid-cols-[1.5rem_1fr_7rem_2.5rem]",
          compact ? "px-4 py-2.5" : "px-4 py-3",
        )}
      >
        <span className="font-mono text-xs text-ink-3 tabular">{rank}</span>
        <span className="min-w-0">
          <span className="block truncate text-[14px] font-medium text-ink">{job.title}</span>
          <span className="mt-0.5 flex min-w-0 flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-ink-3">
            <span className="truncate">
              {job.company_name}
              {meta.length > 0 && ` · ${meta.join(" · ")}`}
            </span>
            {!compact && (
              <>
                <span className="inline-flex items-center gap-1.5">
                  <StatusDot state={proven > 0 ? "demonstrated" : "detected"} />
                  {match.matched.length} of your skills
                  {proven > 0 && ` · ${proven} proven in code`}
                  {shown > 0 && ` · ${shown} in your bullets`}
                </span>
                {match.missing_required.length > 0 && (
                  <span className="inline-flex items-center gap-1.5">
                    <StatusDot state="missing" />
                    {match.missing_required.length} to learn
                  </span>
                )}
              </>
            )}
          </span>
        </span>
        <ScoreBar breakdown={match.breakdown} className="hidden sm:block" />
        <span className="text-right font-mono text-[15px] font-medium text-ink tabular">{Math.round(match.score)}</span>
      </button>
    </li>
  );
}

export function MatchListSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <ul className="divide-y divide-rule">
      {Array.from({ length: rows }, (_, i) => (
        <li key={i} className="grid grid-cols-[1.5rem_1fr_6rem] items-center gap-4 px-4 py-3">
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
