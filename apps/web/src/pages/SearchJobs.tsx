import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Search } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";
import { JobDrawer } from "../components/JobDrawer";
import { cx, Empty, ErrorNote, PageHeader, Segmented, Skeleton } from "../components/ui";
import { api, type SearchMode } from "../lib/api";
import { ago, where } from "../lib/format";
import { usePref } from "../lib/prefs";

const MODES: { value: SearchMode; label: string; help: string }[] = [
  { value: "hybrid", label: "Hybrid", help: "Words and meaning, merged with reciprocal rank fusion." },
  { value: "semantic", label: "Meaning", help: "Embeddings: finds “K8s” for “Kubernetes” and similar roles with different words." },
  { value: "keyword", label: "Words", help: "Postgres full-text search: exact terms, ranked by where they appear." },
];

const EXAMPLES = ["python backend internship", "kubernetes", "frontend react developer", "someone who builds APIs and data pipelines"];

export function SearchJobs() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const [draft, setDraft] = useState(q);
  useEffect(() => setDraft(q), [q]); // a search started from the command menu
  const [mode, setMode] = usePref<SearchMode>("search-mode", "hybrid", ["hybrid", "semantic", "keyword"]);
  const [open, setOpen] = useState<string | null>(null);

  const results = useQuery({ queryKey: ["search", q, mode], queryFn: () => api.search(q, mode), enabled: q.length > 0 });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (draft.trim()) setParams({ q: draft.trim() });
  };

  return (
    <div className="mx-auto max-w-4xl px-6 py-10 lg:px-10 lg:py-14">
      <PageHeader eyebrow="Search" title="Search every live role.">
        Plain language works. Switch how results are found to see the difference between matching words and matching meaning.
      </PageHeader>

      <form onSubmit={submit} className="flex h-14 items-center gap-3 sticker rounded-xl bg-surface pr-2 pl-5 transition-colors focus-within:border-ink">
        <Search className="size-5 text-ink-3" aria-hidden />
        <input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="e.g. remote data engineering with Spark"
          aria-label="Search jobs"
          className="h-full min-w-0 flex-1 bg-transparent text-[16px] text-ink outline-none placeholder:text-ink-3"
        />
        <button type="submit" className="grid size-9 place-items-center rounded-md bg-coral text-white hover:brightness-110" aria-label="Search">
          <ArrowRight className="size-4" />
        </button>
      </form>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <Segmented label="How results are found" value={mode} onChange={setMode} options={MODES} size="sm" />
        <p className="text-xs text-ink-3">{MODES.find((m) => m.value === mode)?.help}</p>
      </div>

      <div className="mt-10">
        {!q && (
          <div>
            <p className="eyebrow mb-3">Try</p>
            <div className="flex flex-wrap gap-2">
              {EXAMPLES.map((e) => (
                <button
                  key={e}
                  onClick={() => {
                    setDraft(e);
                    setParams({ q: e });
                  }}
                  className="rounded-md border border-rule bg-surface px-3.5 py-1.5 text-sm text-ink-2 hover:border-ink-3 hover:text-ink"
                >
                  {e}
                </button>
              ))}
            </div>
          </div>
        )}
        {results.error && <ErrorNote error={results.error} />}
        {results.isLoading && (
          <div className="space-y-3">
            {Array.from({ length: 6 }, (_, i) => (
              <Skeleton key={i} className="h-16" />
            ))}
          </div>
        )}
        {results.data && results.data.items.length === 0 && <Empty title="No roles found.">Try fewer or different words.</Empty>}
        {results.data && results.data.items.length > 0 && (
          <>
            <p className="mb-3 text-sm text-ink-3">
              {results.data.items.length} results for <span className="text-ink">“{results.data.query}”</span>
            </p>
            <ol className="overflow-hidden sticker rounded-xl bg-surface">
              {results.data.items.map((hit, i) => {
                const meta = [...where(hit.job), ago(hit.job.posted_at)].filter(Boolean);
                return (
                  <li key={hit.job.id} className={cx(i > 0 && "border-t border-rule")}>
                    <button onClick={() => setOpen(hit.job.id)} className="grid w-full grid-cols-[2rem_1fr_auto] items-center gap-4 px-5 py-4 text-left hover:bg-sunken/50">
                      <span className="font-display text-xl text-ink-3 tabular">{i + 1}</span>
                      <span className="min-w-0">
                        <span className="block truncate text-[15px] font-medium text-ink">{hit.job.title}</span>
                        <span className="mt-0.5 block truncate text-sm text-ink-3">
                          {hit.job.company_name}
                          {meta.length > 0 && ` · ${meta.join(" · ")}`}
                        </span>
                      </span>
                      <span className="flex flex-col items-end gap-1 font-mono text-[11px] text-ink-3">
                        <span className="flex gap-1">
                          {hit.scores.matched_by.map((m) => (
                            <span key={m} className={cx("rounded px-1.5 py-0.5", m === "semantic" ? "bg-accent-soft text-accent" : "bg-sunken text-ink-2")}>
                              {m === "semantic" ? "meaning" : "words"}
                            </span>
                          ))}
                        </span>
                        {hit.scores.semantic_similarity !== null && <span>sim {hit.scores.semantic_similarity.toFixed(2)}</span>}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ol>
          </>
        )}
      </div>

      {open && <JobDrawer jobId={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
