import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowRight, FileText, Send, Sparkles } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { Avatar, ThemeToggle, Wordmark } from "../components/Brand";
import { Button, ErrorNote, StatusDot } from "../components/ui";
import { CommandMenu } from "../components/CommandMenu";
import { COMPANIES } from "../lib/companies";
import { api } from "../lib/api";
import { setLogin, useLogin } from "../lib/session";

const GITHUB_LOGIN = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$/;

export function Landing() {
  const navigate = useNavigate();
  const saved = useLogin();
  const [value, setValue] = useState("");
  const [touched, setTouched] = useState(false);
  const jobs = useQuery({ queryKey: ["job-count"], queryFn: api.jobCount, staleTime: 5 * 60_000 });

  const username = value.trim().replace(/^@/, "").replace(/^https?:\/\/(www\.)?github\.com\//i, "").split("/")[0];
  const valid = GITHUB_LOGIN.test(username);

  const start = useMutation({
    mutationFn: async (login: string) => {
      // Already analysed? Go straight in; otherwise read the repositories first.
      try {
        await api.profile(login);
        return { login, runId: null };
      } catch {
        const run = await api.analyse(login);
        return { login, runId: run.id };
      }
    },
    onSuccess: ({ login, runId }) => {
      setLogin(login);
      navigate(runId ? `/analyze/${runId}` : "/app");
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (valid) start.mutate(username.toLowerCase());
  };

  return (
    <div className="relative min-h-dvh overflow-hidden">
      <CommandMenu />
      <div
        aria-hidden
        className="dotgrid pointer-events-none absolute inset-x-0 top-0 h-[720px] opacity-60 [mask-image:radial-gradient(ellipse_at_top,black_20%,transparent_70%)]"
      />
      <div
        aria-hidden
        className="pointer-events-none absolute top-[-280px] left-1/2 h-[560px] w-[900px] -translate-x-1/2 rounded-full bg-coral/15 blur-[120px]"
      />

      <header className="relative border-b border-rule/60">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between px-6">
          <Wordmark />
          <nav className="flex items-center gap-1 text-[13px]">
            <a href="#how" className="rounded-md px-3 py-1.5 text-ink-2 hover:text-ink">
              How it works
            </a>
            <Link to="/app/search" className="hidden rounded-md px-3 py-1.5 text-ink-2 hover:text-ink sm:block">
              Browse jobs
            </Link>
            <a
              href="https://github.com/janhaviib/skillproof-ai"
              target="_blank"
              rel="noreferrer"
              className="hidden rounded-md px-3 py-1.5 text-ink-2 hover:text-ink sm:block"
            >
              GitHub
            </a>
            <ThemeToggle />
          </nav>
        </div>
      </header>

      <main className="relative mx-auto max-w-6xl px-6">
        <section className="rise mx-auto max-w-3xl pt-20 pb-14 text-center sm:pt-28">
          <span className="inline-flex items-center gap-2 rounded-full border border-rule-strong bg-surface/80 px-3 py-1 text-xs text-ink-2">
            <span className="size-1.5 rounded-full bg-accent" />
            {jobs.data !== undefined ? `${jobs.data.toLocaleString()} live roles indexed` : "Free for students · no sign-up"}
          </span>
          <h1 className="mt-6 font-display text-[2.75rem] leading-[1.05] text-ink sm:text-[4.25rem]">
            Don't list it.
            <br />
            <span className="highlight">Prove it.</span>
          </h1>
          <p className="mx-auto mt-6 max-w-xl text-base leading-relaxed text-ink-2 sm:text-lg">
            SkillProof reads your GitHub and resume, pins every skill to the line that shows it, ranks live jobs by real fit, and
            helps you write to the right person with your proof in the email.
          </p>

          <form onSubmit={submit} className="mx-auto mt-9 max-w-md text-left" noValidate>
            <label htmlFor="login" className="sr-only">
              Start with your GitHub
            </label>
            <div className="flex h-11 items-center rounded-lg border border-rule-strong bg-surface p-1 pl-3 transition-colors focus-within:border-coral">
              <span className="font-mono text-[13px] text-ink-3 select-none">github.com/</span>
              <input
                id="login"
                value={value}
                onChange={(e) => setValue(e.target.value)}
                onBlur={() => setTouched(true)}
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                placeholder="your-username"
                aria-invalid={touched && !!value && !valid}
                className="h-full min-w-0 flex-1 bg-transparent pr-2 font-mono text-[13px] text-ink outline-none placeholder:text-ink-3/60"
              />
              <Button type="submit" busy={start.isPending} className="h-full">
                Read my code
                {!start.isPending && <ArrowRight className="size-3.5" />}
              </Button>
            </div>
            <p className="mt-3 text-center text-[13px] text-ink-3">
              {touched && value && !valid ? (
                "That doesn't look like a GitHub username."
              ) : (
                <>
                  Public repositories only. No GitHub?{" "}
                  <Link to="/app/resume" className="text-ink underline decoration-rule-strong underline-offset-4 hover:decoration-ink">
                    Start with your resume
                  </Link>
                </>
              )}
            </p>
            {start.error && (
              <div className="mt-4">
                <ErrorNote error={start.error} />
              </div>
            )}
          </form>

          {saved && (
            <button
              onClick={() => navigate("/app")}
              className="mt-6 inline-flex items-center gap-2 rounded-md px-2 py-1 text-[13px] text-ink-2 hover:bg-sunken hover:text-ink"
            >
              <Avatar login={saved} size={20} />
              Continue as <span className="font-medium text-ink">{saved}</span>
              <ArrowRight className="size-3.5" />
            </button>
          )}
          <p className="mt-6 hidden text-xs text-ink-3 sm:block">
            Press <kbd>⌘</kbd> <kbd>K</kbd> anywhere to jump around.
          </p>
        </section>

        <section className="rise relative mx-auto max-w-4xl [animation-delay:120ms]" aria-label="Example result">
          <Specimen />
        </section>

        <section className="mt-20 border-y border-rule">
          <dl className="grid grid-cols-2 divide-rule sm:grid-cols-4 sm:divide-x">
            {[
              [jobs.data !== undefined ? jobs.data.toLocaleString() : "5,000+", "live roles, refreshed daily"],
              [String(COMPANIES.length), "company job boards"],
              ["2–80 ms", "hybrid search latency"],
              ["0", "emails sent for you, ever"],
            ].map(([value, label]) => (
              <div key={label} className="px-6 py-6">
                <dt className="font-display text-2xl text-ink tabular">{value}</dt>
                <dd className="mt-1 text-xs text-ink-3">{label}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section id="how" className="py-20">
          <p className="eyebrow">How it works</p>
          <h2 className="mt-3 max-w-xl font-display text-3xl leading-tight text-ink sm:text-4xl">
            Three steps, <span className="highlight">each one checkable</span>.
          </h2>
          <ol className="mt-10 grid gap-px overflow-hidden rounded-xl border border-rule bg-rule md:grid-cols-3">
            {STEPS.map((s, i) => (
              <li key={s.title} className="bg-paper p-6">
                <div className="flex items-center gap-3">
                  <span className="grid size-8 place-items-center rounded-md border border-rule-strong bg-surface text-ink-2">
                    <s.icon className="size-4" strokeWidth={1.8} />
                  </span>
                  <span className="font-mono text-xs text-ink-3">0{i + 1}</span>
                </div>
                <h3 className="mt-5 text-base font-semibold text-ink">{s.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-ink-2">{s.body}</p>
              </li>
            ))}
          </ol>
        </section>
      </main>

      <footer className="relative border-t border-rule">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-6 py-6 text-xs text-ink-3">
          <span>SkillProof · open source, free to run, measured in public.</span>
          <span className="font-mono">Greenhouse · Lever · GitHub</span>
        </div>
      </footer>
    </div>
  );
}

const STEPS = [
  {
    title: "Proof",
    icon: Sparkles,
    body: "Your code is read at a fixed commit and your resume in memory. A skill counts as proven only when we can point at the lines that use it.",
  },
  {
    title: "Fit",
    icon: FileText,
    body: "Thousands of live postings, scored on skills, meaning, level and freshness. Every score comes apart into parts you can check, with the fixes that raise it.",
  },
  {
    title: "Reach",
    icon: Send,
    body: "Find who to write to from public sources, get a short draft that cites your proof, and send it yourself. Capped daily, one follow-up, never spam.",
  },
];

/** An illustrative result, drawn like the app itself: a window with a match list and detail. */
function Specimen() {
  const rows = [
    { title: "Backend Engineer Intern", company: "Remote · 3d ago", score: 87, w: [48, 17, 15, 7] },
    { title: "Platform Engineer, New Grad", company: "Bengaluru · 1w ago", score: 74, w: [38, 16, 14, 6] },
    { title: "Software Engineer Intern, APIs", company: "Hybrid · 2w ago", score: 69, w: [33, 17, 13, 6] },
  ];
  const colors = ["bg-chart-1", "bg-chart-2", "bg-chart-3", "bg-chart-4"];
  return (
    <div className="overflow-hidden rounded-xl border border-rule-strong bg-surface shadow-2xl shadow-black/30">
      <div className="flex items-center gap-2 border-b border-rule px-4 py-2.5">
        <span className="size-2.5 rounded-full bg-rule-strong" />
        <span className="size-2.5 rounded-full bg-rule-strong" />
        <span className="size-2.5 rounded-full bg-rule-strong" />
        <span className="ml-3 font-mono text-[11px] text-ink-3">skillproof / matches</span>
      </div>
      <div className="grid md:grid-cols-[1.1fr_0.9fr]">
        <ul className="divide-y divide-rule border-rule md:border-r">
          {rows.map((r, i) => (
            <li key={r.title} className={`flex items-center gap-4 px-4 py-3 ${i === 0 ? "bg-sunken" : ""}`}>
              <span className="w-4 font-mono text-xs text-ink-3">{i + 1}</span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] font-medium text-ink">{r.title}</span>
                <span className="block truncate text-xs text-ink-3">{r.company}</span>
              </span>
              <span className="w-20">
                <span className="flex h-1 gap-px overflow-hidden rounded-full bg-sunken">
                  {r.w.map((w, k) => (
                    <span key={k} className={colors[k]} style={{ width: `${w}%` }} />
                  ))}
                </span>
              </span>
              <span className="w-7 text-right font-mono text-sm text-ink tabular">{r.score}</span>
            </li>
          ))}
        </ul>
        <div className="hidden p-4 md:block">
          <div className="flex items-center justify-between">
            <span className="eyebrow">Why 87</span>
            <span className="font-mono text-[11px] text-ink-3">commit 4f2a9c1</span>
          </div>
          <ul className="mt-3 space-y-2 text-[13px]">
            {[
              { skill: "FastAPI", state: "demonstrated" as const, proof: "api/v1/jobs.py L53–95" },
              { skill: "PostgreSQL", state: "demonstrated" as const, proof: "db/session.py L12–30" },
              { skill: "Docker", state: "described" as const, proof: "resume line" },
              { skill: "Kubernetes", state: "missing" as const, proof: "+6.1 if learned" },
            ].map((row) => (
              <li key={row.skill} className="flex items-center justify-between gap-3">
                <span className="flex items-center gap-2 text-ink">
                  <StatusDot state={row.state} />
                  {row.skill}
                </span>
                <span className={`truncate font-mono text-[11px] ${row.state === "missing" ? "text-brass" : "text-ink-3"}`}>{row.proof}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
