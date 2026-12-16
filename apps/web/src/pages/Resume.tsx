import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, FileUp, Github, Lock, Send, X } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import { Link } from "react-router";
import { JobDrawer } from "../components/JobDrawer";
import { MatchListSkeleton, MatchRow } from "../components/MatchRow";
import { Button, Card, cx, Empty, ErrorNote, PageHeader, Pill, Segmented, Skeleton, SkillChip } from "../components/ui";
import type { JobMatch, Level } from "../lib/api";
import { updateKit, useKit } from "../lib/kit";
import { LEVEL_OPTIONS, LEVELS, usePref } from "../lib/prefs";
import { resumeApi, type ResumeAnalysis, type ResumeFit } from "../lib/resume";
import { useLogin } from "../lib/session";

const ACCEPT = ".pdf,.docx,.txt,.md";

export function Resume() {
  const kit = useKit();
  const upload = useMutation({
    mutationFn: (file: File) => resumeApi.analyze(file),
    onSuccess: (resume, file) => updateKit({ resume, resumeFile: file.name }),
  });

  return (
    <div className="mx-auto max-w-5xl px-5 py-10 sm:px-8">
      <PageHeader eyebrow="Resume" title={<>Your resume, <span className="highlight">checked</span> against real jobs.</>}>
        We read it in memory and keep nothing on the server. Skills you <b>use</b> in a bullet count for more than skills you only
        <b> list</b>, and code on GitHub counts most.
      </PageHeader>

      <Dropzone busy={upload.isPending} fileName={kit.resumeFile} onFile={(f) => upload.mutate(f)} />
      {upload.error && (
        <div className="mt-4">
          <ErrorNote error={upload.error} />
        </div>
      )}

      {kit.resume && <Analysis resume={kit.resume} />}
    </div>
  );
}

function Dropzone({ busy, fileName, onFile }: { busy: boolean; fileName: string | null; onFile: (f: File) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const drop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    const file = e.dataTransfer.files[0];
    if (file) onFile(file);
  };
  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
      className={cx(
        "sticker relative flex flex-col items-center gap-4 rounded-3xl px-6 py-10 text-center transition-colors sm:flex-row sm:text-left",
        over ? "bg-brass-soft" : "bg-lilac-soft",
      )}
    >
      <span className="sticker-sm grid size-16 shrink-0 -rotate-6 place-items-center rounded-2xl bg-surface">
        <FileUp className="size-7 text-ink" strokeWidth={2} />
      </span>
      <div className="flex-1">
        <p className="font-display text-2xl text-ink">{fileName ? "Upload a newer version" : "Drop your resume here"}</p>
        <p className="mt-1 text-sm text-ink-2">
          PDF, DOCX or plain text, up to 2 MB.{" "}
          <span className="inline-flex items-center gap-1">
            <Lock className="size-3" /> Never stored.
          </span>
          {fileName && <span className="text-ink-3"> Current: {fileName}</span>}
        </p>
      </div>
      <input
        ref={input}
        type="file"
        accept={ACCEPT}
        className="sr-only"
        aria-label="Resume file"
        data-testid="resume-input"
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) onFile(file);
          e.target.value = "";
        }}
      />
      <Button busy={busy} onClick={() => input.current?.click()}>
        {busy ? "Reading…" : "Choose file"}
      </Button>
    </div>
  );
}

function Analysis({ resume }: { resume: ResumeAnalysis }) {
  const checks = resume.checks ?? [];
  const passed = checks.filter((c) => c.ok).length;
  const described = resume.skills.filter((s) => s.status === "described");
  const listed = resume.skills.filter((s) => s.status === "listed");
  return (
    <div className="mt-10 space-y-10">
      <section className="grid gap-5 lg:grid-cols-[1fr_1.3fr]">
        <Card tone={passed === checks.length ? "mint" : "sun"} className="p-6">
          <p className="eyebrow">Checks</p>
          <p className="mt-2 font-display text-6xl leading-none text-ink tabular">
            {passed}
            <span className="text-2xl text-ink-3">/{checks.length}</span>
          </p>
          <ul className="mt-5 space-y-3">
            {checks.map((c) => (
              <li key={c.id} className="flex gap-3">
                <span
                  className={cx(
                    "mt-0.5 grid size-5 shrink-0 place-items-center rounded-full border-[1.5px] border-rule-strong",
                    c.ok ? "bg-mint text-[#17121f]" : "bg-coral text-[#17121f]",
                  )}
                >
                  {c.ok ? <Check className="size-3" strokeWidth={3} /> : <X className="size-3" strokeWidth={3} />}
                </span>
                <span className="text-sm">
                  <span className="font-semibold text-ink">{c.label}.</span> <span className="text-ink-2">{c.detail}</span>
                </span>
              </li>
            ))}
          </ul>
        </Card>
        <Card className="p-6">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <p className="eyebrow">Skills found · {resume.skills.length}</p>
            <span className="text-xs text-ink-3">{resume.word_count} words</span>
          </div>
          <p className="mt-4 text-sm font-semibold text-ink">
            Used in your bullets <Pill tone="lilac">{described.length}</Pill>
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            {described.map((s) => (
              <SkillChip key={s.name} name={s.name} state="described" title={`“${s.quote}”`} />
            ))}
            {described.length === 0 && <p className="text-sm text-ink-3">None yet: describe what you built with each tool.</p>}
          </div>
          {listed.length > 0 && (
            <>
              <p className="mt-5 text-sm font-semibold text-ink">
                Only listed <Pill>{listed.length}</Pill>
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                {listed.map((s) => (
                  <SkillChip key={s.name} name={s.name} state="listed" />
                ))}
              </div>
            </>
          )}
          <GitHubHint detected={resume.github_login} />
        </Card>
      </section>
      <ResumeMatches resume={resume} />
    </div>
  );
}

function GitHubHint({ detected }: { detected: string | null | undefined }) {
  const login = useLogin();
  if (login) {
    return (
      <p className="mt-6 flex items-center gap-2 rounded-2xl bg-accent-soft px-4 py-3 text-sm text-ink">
        <Github className="size-4" /> Matches below combine this resume with your GitHub proof ({login}).
      </p>
    );
  }
  return (
    <p className="mt-6 flex flex-wrap items-center gap-2 rounded-2xl bg-sunken px-4 py-3 text-sm text-ink-2">
      <Github className="size-4" />
      {detected ? `Your resume links github.com/${detected}.` : "No GitHub linked."} Link it and skills you show in code get full credit.
      <Link to="/app" className="font-semibold text-ink underline underline-offset-4">
        Link GitHub
      </Link>
    </p>
  );
}

function ResumeMatches({ resume }: { resume: ResumeAnalysis }) {
  const login = useLogin();
  const [level, setLevel] = usePref<Level>("level", "intern", LEVELS);
  const [open, setOpen] = useState<JobMatch | null>(null);
  const key = resume.skills.map((s) => s.name + s.status).join(",");
  const matches = useQuery({
    queryKey: ["resume-matches", key, level, login],
    queryFn: () => resumeApi.matches(resume, { level, github_login: login }),
  });

  return (
    <section>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="eyebrow">Best matches</p>
          <h2 className="mt-1 font-display text-3xl text-ink">Jobs this resume fits</h2>
        </div>
        <Segmented label="Level" value={level} options={[...LEVEL_OPTIONS]} onChange={setLevel} size="sm" />
      </div>
      <Card className="overflow-hidden p-0">
        {matches.isPending && <MatchListSkeleton />}
        {matches.error && (
          <div className="p-5">
            <ErrorNote error={matches.error} />
          </div>
        )}
        {matches.data && matches.data.items.length === 0 && (
          <div className="p-5">
            <Empty title="No matches at this level">Try another level, or add the skills you use to your bullets.</Empty>
          </div>
        )}
        {matches.data && matches.data.items.length > 0 && (
          <ul className="divide-y-2 divide-rule">
            {matches.data.items.map((m, i) => (
              <MatchRow key={m.job.id} match={m} rank={i + 1} onOpen={() => setOpen(m)} />
            ))}
          </ul>
        )}
      </Card>
      {open && (
        <JobDrawer jobId={open.job.id} match={open} onClose={() => setOpen(null)} extra={<FitPanel resume={resume} jobId={open.job.id} />} />
      )}
    </section>
  );
}

const KIND_LABEL = { missing: "Missing", show: "Show it", name_it: "Name it" } as const;
const KIND_TONE = { missing: "coral", show: "sun", name_it: "lilac" } as const;

export function FitPanel({ resume, jobId }: { resume: ResumeAnalysis; jobId: string }) {
  const fit = useQuery({ queryKey: ["fit", jobId, resume.skills.length], queryFn: () => resumeApi.fit(resume, jobId) });
  return (
    <section className="border-t-2 border-rule-strong/10 px-6 py-6">
      <p className="eyebrow">Resume fit for this job</p>
      {fit.isPending && <Skeleton className="mt-3 h-24" />}
      {fit.error && <ErrorNote error={fit.error} />}
      {fit.data && <FitBody fit={fit.data} jobId={jobId} />}
    </section>
  );
}

function FitBody({ fit, jobId }: { fit: ResumeFit; jobId: string }) {
  return (
    <>
      <div className="mt-3 flex items-end gap-4">
        <span className="font-display text-6xl leading-none text-ink tabular">{Math.round(fit.coverage)}%</span>
        <span className="pb-1 text-sm text-ink-2">
          coverage · {fit.required_covered} of {fit.required_total} required skills on your resume
        </span>
      </div>
      <p className="mt-2 text-xs text-ink-3">100% means every skill the job asks for, shown in your work. A keyword list alone can't get there.</p>
      {fit.suggestions.length > 0 ? (
        <ol className="mt-5 space-y-3">
          {fit.suggestions.map((s) => (
            <li key={s.kind + s.skill} className="sticker-sm rounded-2xl bg-surface p-4">
              <div className="flex flex-wrap items-center gap-2">
                <Pill tone={KIND_TONE[s.kind]}>{KIND_LABEL[s.kind]}</Pill>
                <span className="font-semibold text-ink">{s.skill}</span>
                {s.importance === "preferred" && <span className="text-xs text-ink-3">nice to have</span>}
              </div>
              <p className="mt-2 text-sm text-ink-2">{s.advice}</p>
              <p className="mt-2 text-xs text-ink-3">
                The job says: <q>{s.job_says}</q>
              </p>
            </li>
          ))}
        </ol>
      ) : (
        <p className="mt-4 rounded-2xl bg-accent-soft px-4 py-3 text-sm text-ink">Every skill this job lists is shown in your bullets.</p>
      )}
      <Link
        to={`/app/outreach/new?job=${jobId}`}
        className="sticker-sm pressable mt-5 inline-flex h-11 items-center gap-2 rounded-full bg-coral px-5 text-sm font-semibold text-[#17121f]"
      >
        <Send className="size-4" /> Draft an email about this role
      </Link>
    </>
  );
}
