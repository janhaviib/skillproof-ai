import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowRight, FileText, Send, Sparkles } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { Avatar, ThemeToggle, Wordmark } from "../components/Brand";
import { Button, ErrorNote, StatusDot } from "../components/ui";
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
      <div aria-hidden className="dotgrid pointer-events-none absolute inset-x-0 top-0 h-[900px] [mask-image:linear-gradient(to_bottom,black,transparent)]" />
      <header className="relative mx-auto flex max-w-6xl items-center justify-between px-6 py-6">
        <Wordmark />
        <nav className="flex items-center gap-1 text-sm font-semibold">
          <a href="#how" className="rounded-full px-3 py-2 text-ink-2 hover:bg-sunken hover:text-ink">
            How it works
          </a>
          <Link to="/app/search" className="hidden rounded-full px-3 py-2 text-ink-2 hover:bg-sunken hover:text-ink sm:block">
            Browse jobs
          </Link>
          <a
            href="https://github.com/janhaviib/skillproof-ai"
            target="_blank"
            rel="noreferrer"
            className="hidden rounded-full px-3 py-2 text-ink-2 hover:bg-sunken hover:text-ink sm:block"
          >
            Source
          </a>
          <ThemeToggle />
        </nav>
      </header>

      <main className="relative mx-auto grid max-w-6xl gap-14 px-6 pt-8 pb-20 lg:grid-cols-[1.2fr_0.8fr] lg:items-center lg:pt-16">
        <section className="rise">
          <span className="sticker-sm inline-flex -rotate-1 items-center gap-2 rounded-full bg-sun px-3 py-1 text-xs font-bold text-[#17121f]">
            <Sparkles className="size-3.5" /> Free for students. No sign-up.
          </span>
          <h1 className="mt-6 font-display text-[3.6rem] leading-[0.92] text-ink sm:text-[5.6rem]">
            Don't list it.
            <br />
            <span className="relative inline-block">
              <span className="relative z-10">Prove it.</span>
              <svg aria-hidden viewBox="0 0 300 24" className="absolute -bottom-1 left-0 z-0 h-5 w-full text-coral" preserveAspectRatio="none">
                <path d="M3 17 C 60 5, 120 5, 170 13 S 260 21, 297 7" fill="none" stroke="currentColor" strokeWidth="8" strokeLinecap="round" />
              </svg>
            </span>
          </h1>
          <p className="mt-7 max-w-xl text-lg leading-relaxed text-ink-2">
            SkillProof reads your GitHub and your resume, pins every skill to the line that shows it, ranks live jobs by real fit,
            and helps you write to the right person, with your proof in the email.
          </p>

          <form onSubmit={submit} className="mt-9 max-w-xl" noValidate>
            <label htmlFor="login" className="eyebrow">
              Start with your GitHub
            </label>
            <div className="mt-2 flex flex-col gap-3 sm:flex-row">
              <div className="flex h-14 shrink-0 items-center rounded-full border-2 border-rule-strong bg-surface pl-5 shadow-[4px_4px_0_var(--sticker)] transition-transform focus-within:-translate-y-0.5 sm:flex-1">
                <span className="font-mono text-sm text-ink-3 select-none">github.com/</span>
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
                  className="h-full min-w-0 flex-1 bg-transparent pr-4 font-mono text-[15px] text-ink outline-none placeholder:text-ink-3/60"
                />
              </div>
              <Button type="submit" busy={start.isPending} className="h-14 px-7 text-[15px]">
                Read my code
                {!start.isPending && <ArrowRight className="size-4" />}
              </Button>
            </div>
            <p className="mt-3 text-[13px] text-ink-3">
              {touched && value && !valid ? (
                "That doesn't look like a GitHub username."
              ) : (
                <>
                  Public repositories only. No GitHub?{" "}
                  <Link to="/app/resume" className="font-semibold text-ink underline underline-offset-4">
                    Start with your resume
                  </Link>
                  .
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
              className="sticker-sm pressable mt-8 inline-flex items-center gap-3 rounded-full bg-surface py-1.5 pr-4 pl-1.5 text-sm text-ink-2"
            >
              <Avatar login={saved} size={28} />
              Continue as <span className="font-semibold text-ink">{saved}</span>
              <ArrowRight className="size-3.5" />
            </button>
          )}
        </section>

        <section className="rise [animation-delay:120ms]" aria-label="Example result">
          <Specimen />
        </section>
      </main>

      <Marquee count={jobs.data} />

      <section id="how" className="relative">
        <div className="mx-auto max-w-6xl px-6 py-20">
          <h2 className="max-w-2xl font-display text-[2.6rem] leading-[1] text-ink sm:text-[3.4rem]">
            Three things, done <span className="highlight">honestly</span>.
          </h2>
          <ol className="mt-12 grid gap-6 md:grid-cols-3">
            {STEPS.map((s, i) => (
              <li
                key={s.title}
                className={`sticker rounded-3xl p-6 transition-transform hover:-rotate-1 ${s.tone}`}
                style={{ transform: `rotate(${[-1, 0.6, -0.4][i]}deg)` }}
              >
                <span className="sticker-sm grid size-11 place-items-center rounded-2xl bg-surface text-ink">
                  <s.icon className="size-5" strokeWidth={2.2} />
                </span>
                <h3 className="mt-5 font-display text-3xl text-ink">{s.title}</h3>
                <p className="mt-2 text-[15px] leading-relaxed text-ink-2">{s.body}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <footer className="relative border-t-2 border-rule-strong">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-6 py-8 text-xs text-ink-3">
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
    tone: "bg-accent-soft",
    body: "We read your code at a fixed commit and your resume in memory. A skill counts as proven only when we can point at the lines that use it.",
  },
  {
    title: "Fit",
    icon: FileText,
    tone: "bg-lilac-soft",
    body: "Thousands of live postings, scored on skills, meaning, level and freshness. Every score comes apart into parts you can check, with the fixes that would raise it.",
  },
  {
    title: "Reach",
    icon: Send,
    tone: "bg-coral-soft",
    body: "Find who to write to from public sources, get a short draft that cites your proof, and send it yourself. Capped daily, one follow-up, never spam.",
  },
];

function Marquee({ count }: { count: number | undefined }) {
  const row = [...COMPANIES, ...COMPANIES];
  return (
    <div className="relative border-y-2 border-rule-strong bg-ink py-4 text-paper" aria-label="Companies in the index">
      <div className="flex w-max gap-10 marquee">
        {row.map((c, i) => (
          <span key={i} className="flex items-center gap-10 font-display text-2xl whitespace-nowrap">
            {c}
            <span aria-hidden className="text-coral">✦</span>
          </span>
        ))}
      </div>
      {count !== undefined && (
        <span className="sticker-sm absolute top-1/2 right-6 hidden -translate-y-1/2 rotate-2 rounded-full bg-sun px-3 py-1 text-xs font-bold text-[#17121f] md:block">
          {count.toLocaleString()} live roles
        </span>
      )}
    </div>
  );
}

/** An illustrative result card, drawn with the real components' visual language. */
function Specimen() {
  return (
    <div className="relative mx-auto max-w-md">
      <span
        className="sticker-sm wobble absolute -top-6 -left-6 z-10 rounded-full bg-mint px-3 py-1.5 text-xs font-bold text-[#17121f]"
        style={{ ["--tilt" as string]: "-8deg" }}
      >
        proven in code ✓
      </span>
      <span
        className="sticker-sm wobble absolute -right-4 -bottom-5 z-10 rounded-full bg-sun px-3 py-1.5 text-xs font-bold text-[#17121f] [animation-delay:1.2s]"
        style={{ ["--tilt" as string]: "6deg" }}
      >
        +6.1 if you learn Kubernetes
      </span>
      <div className="sticker rotate-1 rounded-3xl bg-surface">
        <div className="flex items-center justify-between border-b-2 border-rule-strong px-5 py-3">
          <span className="eyebrow">Example match</span>
          <span className="font-mono text-[11px] text-ink-3">commit 4f2a9c1</span>
        </div>
        <div className="px-5 pt-5 pb-4">
          <div className="flex items-start justify-between gap-4">
            <div>
              <p className="text-[15px] font-semibold text-ink">Backend Engineer Intern</p>
              <p className="mt-0.5 text-sm text-ink-3">Remote · posted 3d ago</p>
            </div>
            <span className="font-display text-6xl leading-none text-ink tabular">87</span>
          </div>
          <div className="mt-4 flex h-3 overflow-hidden rounded-full border-[1.5px] border-rule-strong bg-sunken">
            <div className="w-[48%] border-r-[1.5px] border-rule-strong bg-mint" />
            <div className="w-[17%] border-r-[1.5px] border-rule-strong bg-lilac" />
            <div className="w-[15%] border-r-[1.5px] border-rule-strong bg-sun" />
            <div className="w-[7%] bg-sky" />
          </div>
        </div>
        <ul className="divide-y-2 divide-rule border-t-2 border-rule-strong text-sm">
          {[
            { skill: "FastAPI", state: "demonstrated" as const, proof: "api/v1/jobs.py L53–95" },
            { skill: "PostgreSQL", state: "demonstrated" as const, proof: "db/session.py L12–30" },
            { skill: "Docker", state: "described" as const, proof: "resume: “deployed on Render”" },
          ].map((row) => (
            <li key={row.skill} className="flex items-center justify-between gap-3 px-5 py-2.5">
              <span className="flex items-center gap-2 font-medium text-ink">
                <StatusDot state={row.state} />
                {row.skill}
              </span>
              <span className="truncate font-mono text-xs font-semibold text-accent">{row.proof}</span>
            </li>
          ))}
          <li className="flex items-center justify-between gap-3 px-5 py-2.5">
            <span className="flex items-center gap-2 font-medium text-ink">
              <StatusDot state="missing" />
              Kubernetes
            </span>
            <span className="font-mono text-xs font-semibold text-brass">worth learning</span>
          </li>
        </ul>
      </div>
    </div>
  );
}
