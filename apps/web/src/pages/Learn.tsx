import { useQuery } from "@tanstack/react-query";
import { ErrorNote, PageHeader, Segmented, Skeleton, StatusDot } from "../components/ui";
import { api, type Level } from "../lib/api";
import { LEVEL_OPTIONS, LEVELS, usePref } from "../lib/prefs";
import { useLogin } from "../lib/session";

export function Learn() {
  const login = useLogin()!;
  const [level, setLevel] = usePref<Level>("level", "intern", LEVELS);
  const gaps = useQuery({ queryKey: ["gaps", login, level, "full"], queryFn: () => api.gaps(login, { level }, 12) });
  const top = gaps.data?.gaps[0]?.avg_score_gain ?? 1;

  return (
    <div className="mx-auto max-w-5xl px-6 py-10 lg:px-10 lg:py-14">
      <PageHeader eyebrow="Learn next" title="What would move your matches most.">
        Each skill is ranked by how much it would raise your score, averaged over your best matches — and quoted from the
        postings that ask for it.
      </PageHeader>
      <div className="mb-8 flex flex-wrap items-center justify-between gap-4">
        <Segmented label="Level" value={level} options={[...LEVEL_OPTIONS]} onChange={setLevel} />
        {gaps.data && (
          <p className="text-sm text-ink-3">Based on your top {gaps.data.jobs_considered} matches</p>
        )}
      </div>

      {gaps.error && <ErrorNote error={gaps.error} />}
      <ol className="space-y-4">
        {gaps.isPending &&
          Array.from({ length: 4 }, (_, i) => (
            <li key={i} className="rounded-2xl border border-rule bg-surface p-6">
              <Skeleton className="h-7 w-40" />
              <Skeleton className="mt-4 h-4 w-2/3" />
            </li>
          ))}
        {gaps.data?.gaps.map((g, i) => (
          <li key={g.skill} className="rise rounded-2xl border border-rule bg-surface" style={{ animationDelay: `${i * 40}ms` }}>
            <div className="grid gap-6 p-6 md:grid-cols-[1fr_15rem]">
              <div>
                <div className="flex flex-wrap items-center gap-3">
                  <span className="font-mono text-xs text-ink-3">{String(i + 1).padStart(2, "0")}</span>
                  <h2 className="font-display text-[1.9rem] leading-none text-ink">{g.skill}</h2>
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-rule px-2.5 py-0.5 text-xs text-ink-2">
                    <StatusDot state={g.kind === "learn" ? "missing" : "detected"} />
                    {g.kind === "learn" ? "New to you" : `Strengthen — now ${g.current_status}`}
                  </span>
                </div>
                <p className="mt-2 text-sm text-ink-3">
                  {g.category} · required in {g.required_in}, nice-to-have in {g.preferred_in} of your top matches
                </p>
                {g.examples.length > 0 && (
                  <ul className="mt-5 space-y-3">
                    {g.examples.slice(0, 3).map((e) => (
                      <li key={`${e.company}-${e.title}`} className="border-l-2 border-rule pl-4">
                        <q className="text-[15px] text-ink-2 italic">{e.job_says}</q>
                        <p className="mt-1 text-xs text-ink-3">
                          {e.title} · {e.company}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="md:border-l md:border-rule md:pl-6">
                <p className="eyebrow">Average lift</p>
                <p className="mt-1 font-display text-5xl leading-none text-brass tabular">+{g.avg_score_gain.toFixed(1)}</p>
                <p className="mt-1 text-xs text-ink-3">points per matching role</p>
                <div className="mt-4 h-1 rounded-full bg-sunken">
                  <div className="h-1 rounded-full bg-brass" style={{ width: `${(100 * g.avg_score_gain) / top}%` }} />
                </div>
              </div>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}
