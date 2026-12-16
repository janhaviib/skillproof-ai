import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { MapPin, Search, X } from "lucide-react";
import { useState } from "react";
import { JobDrawer } from "../components/JobDrawer";
import { MatchListSkeleton, MatchRow } from "../components/MatchRow";
import { cx, Empty, ErrorNote, Legend, PageHeader, Segmented } from "../components/ui";
import { api, type JobMatch, type Level, type WorkMode } from "../lib/api";
import { LEVEL_OPTIONS, LEVELS, usePref } from "../lib/prefs";
import { useLogin } from "../lib/session";
import { useDebounced } from "../lib/useDebounced";

type Mode = WorkMode | "any";

export function Matches() {
  const login = useLogin()!;
  const [level, setLevel] = usePref<Level>("level", "intern", LEVELS);
  const [mode, setMode] = usePref<Mode>("work-mode", "any", ["any", "remote", "hybrid", "onsite"]);
  const [country, setCountry] = useState("");
  const [focus, setFocus] = useState("");
  const [open, setOpen] = useState<JobMatch | null>(null);
  const c = useDebounced(country.trim());
  const q = useDebounced(focus.trim());
  const workMode = mode === "any" ? undefined : mode;

  const matches = useQuery({
    queryKey: ["matches", login, level, mode, c, q],
    queryFn: () => api.matches(login, { level, work_mode: workMode, country: c, query: q }, 30),
    placeholderData: keepPreviousData,
  });

  return (
    <div className="mx-auto max-w-5xl px-6 py-10 lg:px-10 lg:py-14">
      <PageHeader eyebrow="Matches" title="Roles that fit what you've built.">
        Ranked by skills you've shown, how close the role is to your work, level and freshness. Open any role to see exactly
        how its score adds up.
      </PageHeader>

      <div className="z-20 -mx-2 mb-6 flex flex-wrap items-center gap-2 rounded-2xl border border-rule bg-paper/90 p-2 backdrop-blur sm:gap-3 lg:sticky lg:top-3">
        <Segmented label="Level" value={level} options={[...LEVEL_OPTIONS]} onChange={setLevel} />
        <Segmented
          label="Work mode"
          value={mode}
          onChange={setMode}
          options={[
            { value: "any", label: "Any" },
            { value: "remote", label: "Remote" },
            { value: "hybrid", label: "Hybrid" },
            { value: "onsite", label: "On-site" },
          ]}
        />
        <Field icon={MapPin} value={country} onChange={setCountry} placeholder="Country" className="w-32 sm:w-36" />
        <Field icon={Search} value={focus} onChange={setFocus} placeholder="Focus, e.g. backend" className="min-w-0 flex-1 sm:min-w-52" />
      </div>

      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 px-1">
        <p className={cx("text-sm text-ink-3 transition-opacity", matches.isFetching && "opacity-50")}>
          {matches.data
            ? `${matches.data.items.length} best of ${matches.data.jobs_scored.toLocaleString()} roles scored`
            : " "}
        </p>
        <Legend />
      </div>

      {matches.error && <ErrorNote error={matches.error} />}
      <section className={cx("overflow-hidden rounded-2xl border border-rule bg-surface transition-opacity", matches.isFetching && matches.data && "opacity-60")}>
        {matches.isPending && <MatchListSkeleton rows={8} />}
        {matches.data && matches.data.items.length > 0 && (
          <ul className="divide-y divide-rule">
            {matches.data.items.map((m, i) => (
              <MatchRow key={m.job.id} match={m} rank={i + 1} onOpen={() => setOpen(m)} />
            ))}
          </ul>
        )}
      </section>
      {matches.data && matches.data.items.length === 0 && (
        <Empty title="Nothing fits these filters.">Try a broader country, another level, or clear the focus.</Empty>
      )}

      {open && <JobDrawer jobId={open.job.id} match={open} onClose={() => setOpen(null)} />}
    </div>
  );
}

function Field({
  icon: Icon,
  value,
  onChange,
  placeholder,
  className,
}: {
  icon: typeof Search;
  value: string;
  onChange: (v: string) => void;
  placeholder: string;
  className?: string;
}) {
  return (
    <label className={cx("flex h-9 items-center gap-2 rounded-lg border border-rule bg-surface px-3 focus-within:border-ink-3", className)}>
      <Icon className="size-3.5 shrink-0 text-ink-3" aria-hidden />
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-label={placeholder}
        className="h-full min-w-0 flex-1 bg-transparent text-sm text-ink outline-none placeholder:text-ink-3"
      />
      {value && (
        <button onClick={() => onChange("")} aria-label="Clear" className="text-ink-3 hover:text-ink">
          <X className="size-3.5" />
        </button>
      )}
    </label>
  );
}
