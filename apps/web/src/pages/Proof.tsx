import { ChevronDown, GitCommit } from "lucide-react";
import { useState } from "react";
import { cx, Empty, ErrorNote, ExternalLink, Legend, PageHeader, Skeleton, StatusDot } from "../components/ui";
import type { Evidence, Skill } from "../lib/api";
import { lines } from "../lib/format";
import { useLogin } from "../lib/session";
import { useProfile } from "./AppLayout";

export function Proof() {
  const login = useLogin()!;
  const profile = useProfile(login);
  const data = profile.data;

  return (
    <div className="mx-auto max-w-5xl px-6 py-10 lg:px-10 lg:py-14">
      <PageHeader eyebrow="Your proof" title="Every skill, traced to your code.">
        <strong className="font-medium text-ink">Demonstrated</strong> skills were seen working in source files.{" "}
        <strong className="font-medium text-ink">Detected</strong> skills come from dependency files and configs. Links open
        GitHub at the exact commit we read, so the lines never move.
      </PageHeader>

      {profile.error && <ErrorNote error={profile.error} />}
      {profile.isPending && (
        <div className="space-y-3">
          {Array.from({ length: 5 }, (_, i) => (
            <Skeleton key={i} className="h-14" />
          ))}
        </div>
      )}

      {data && (
        <>
          <section className="mb-12">
            <p className="eyebrow mb-3">Repositories read · {data.repositories.length}</p>
            <ul className="grid gap-3 sm:grid-cols-2">
              {data.repositories.map((r) => (
                <li key={r.full_name} className="rounded-xl border border-rule bg-surface p-4">
                  <ExternalLink href={r.html_url} className="font-mono text-sm text-ink">
                    {r.full_name}
                  </ExternalLink>
                  {r.summary && <p className="mt-1.5 line-clamp-2 text-sm text-ink-2">{r.summary}</p>}
                  <p className="mt-3 flex items-center gap-3 font-mono text-[11px] text-ink-3">
                    {r.primary_language && <span>{r.primary_language}</span>}
                    {r.analysed_commit_sha && (
                      <span className="inline-flex items-center gap-1">
                        <GitCommit className="size-3" />
                        {r.analysed_commit_sha.slice(0, 7)}
                      </span>
                    )}
                  </p>
                </li>
              ))}
            </ul>
          </section>

          <div className="mb-4 flex justify-end">
            <Legend />
          </div>
          <SkillGroup title="Demonstrated" skills={data.demonstrated} empty="No skills proven in code yet. Re-read your GitHub with AI to link skills to source files." />
          <SkillGroup title="Detected" skills={data.detected} empty="Nothing detected from dependency files." />
          {data.demonstrated.length + data.detected.length === 0 && (
            <Empty title="No skills found yet.">Push some code to a public repository, then re-read your GitHub.</Empty>
          )}
        </>
      )}
    </div>
  );
}

function SkillGroup({ title, skills, empty }: { title: string; skills: Skill[]; empty: string }) {
  return (
    <section className="mb-12">
      <div className="mb-3 flex items-baseline gap-3">
        <h2 className="font-display text-[1.75rem] text-ink">{title}</h2>
        <span className="font-mono text-sm text-ink-3">{skills.length}</span>
      </div>
      {skills.length === 0 ? (
        <p className="rounded-xl border border-dashed border-rule-strong p-5 text-sm text-ink-3">{empty}</p>
      ) : (
        <ul className="overflow-hidden rounded-2xl border border-rule bg-surface">
          {skills.map((s, i) => (
            <SkillRow key={s.name} skill={s} first={i === 0} />
          ))}
        </ul>
      )}
    </section>
  );
}

function SkillRow({ skill, first }: { skill: Skill; first: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <li className={cx(!first && "border-t border-rule")}>
      <button
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="grid w-full grid-cols-[1fr_auto] items-center gap-4 px-5 py-4 text-left transition-colors hover:bg-sunken/50 sm:grid-cols-[14rem_1fr_8rem_auto]"
      >
        <span className="flex items-center gap-2.5 text-[15px] font-medium text-ink">
          <StatusDot state={skill.status} />
          {skill.name}
        </span>
        <span className="hidden truncate text-sm text-ink-3 sm:block">
          {skill.category} · {skill.repositories.join(", ")}
        </span>
        <span className="hidden items-center gap-2 sm:flex" title={`Confidence ${(skill.confidence * 100).toFixed(0)}%`}>
          <span className="h-1 flex-1 rounded-full bg-sunken">
            <span className="block h-1 rounded-full bg-accent" style={{ width: `${skill.confidence * 100}%` }} />
          </span>
          <span className="font-mono text-xs text-ink-3 tabular">{(skill.confidence * 100).toFixed(0)}</span>
        </span>
        <span className="flex items-center gap-2 font-mono text-xs text-ink-3">
          {skill.evidence.length}
          <ChevronDown className={cx("size-4 transition-transform", open && "rotate-180")} />
        </span>
      </button>
      {open && (
        <ul className="fade-in space-y-3 border-t border-rule bg-paper/60 px-5 py-4">
          {skill.evidence.map((e) => (
            <EvidenceCard key={e.id} evidence={e} />
          ))}
        </ul>
      )}
    </li>
  );
}

function EvidenceCard({ evidence: e }: { evidence: Evidence }) {
  return (
    <li id={`evidence-${e.id}`} className="overflow-hidden rounded-xl border border-rule bg-surface">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule px-4 py-2.5">
        <span className="min-w-0 truncate font-mono text-xs text-ink-2">
          {e.repository}/<span className="text-ink">{e.path}</span> <span className="text-ink-3">{lines(e.line_start, e.line_end)}</span>
        </span>
        <span className="flex items-center gap-3 text-xs text-ink-3">
          <span className="font-mono">{e.extractor === "llm" ? "read by AI" : "rule"}</span>
          <ExternalLink href={e.permalink} className="text-accent">
            GitHub
          </ExternalLink>
        </span>
      </div>
      {e.excerpt && (
        <pre className="max-h-56 overflow-auto bg-sunken/60 px-4 py-3 font-mono text-[12.5px] leading-relaxed text-ink-2">
          <code>{e.excerpt}</code>
        </pre>
      )}
      {e.rationale && <p className="px-4 py-3 text-sm text-ink-2">{e.rationale}</p>}
    </li>
  );
}
