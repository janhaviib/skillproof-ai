import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { Avatar, ThemeToggle, Wordmark } from "../components/Brand";
import { Button, ErrorNote, StatusDot } from "../components/ui";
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
      <Backdrop />
      <header className="relative mx-auto flex max-w-6xl items-center justify-between px-6 py-6">
        <Wordmark />
        <nav className="flex items-center gap-1 text-sm">
          <a href="#how" className="rounded-lg px-3 py-2 text-ink-2 hover:text-ink">
            How it works
          </a>
          <a
            href="https://github.com/janhaviib/skillproof-ai"
            target="_blank"
            rel="noreferrer"
            className="hidden rounded-lg px-3 py-2 text-ink-2 hover:text-ink sm:block"
          >
            Source
          </a>
          <ThemeToggle />
        </nav>
      </header>

      <main className="relative mx-auto grid max-w-6xl gap-14 px-6 pt-10 pb-24 lg:grid-cols-[1.15fr_0.85fr] lg:items-center lg:pt-20">
        <section className="rise">
          <p className="eyebrow">For students and early-career engineers</p>
          <h1 className="mt-5 font-display text-[3.4rem] leading-[0.98] tracking-[-0.02em] text-ink sm:text-[4.6rem]">
            Your code is
            <br />
            the résumé.
          </h1>
          <p className="mt-6 max-w-xl text-lg leading-relaxed text-ink-2">
            SkillProof reads your public GitHub, proves each skill with a line of your own code, and ranks live jobs by how
            well you actually fit — then tells you what to learn next.
          </p>

          <form onSubmit={submit} className="mt-10 max-w-xl" noValidate>
            <label htmlFor="login" className="eyebrow">
              Your GitHub username
            </label>
            <div className="mt-2 flex flex-col gap-2 sm:flex-row">
              <div className="flex h-12 shrink-0 items-center rounded-xl border border-rule-strong sm:flex-1 bg-surface pl-4 transition-colors focus-within:border-ink">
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
                  className="h-full min-w-0 flex-1 bg-transparent pr-3 font-mono text-[15px] text-ink outline-none placeholder:text-ink-3/60"
                />
              </div>
              <Button type="submit" busy={start.isPending} className="h-12 px-6 text-[15px]">
                Read my GitHub
                {!start.isPending && <ArrowRight className="size-4" />}
              </Button>
            </div>
            <p className="mt-3 text-[13px] text-ink-3">
              {touched && value && !valid
                ? "That doesn't look like a GitHub username."
                : "Public repositories only. No sign-up, no cost."}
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
              className="mt-8 inline-flex items-center gap-3 rounded-full border border-rule bg-surface py-1.5 pr-4 pl-1.5 text-sm text-ink-2 transition-colors hover:border-ink-3 hover:text-ink"
            >
              <Avatar login={saved} size={26} />
              Continue as <span className="font-medium text-ink">{saved}</span>
              <ArrowRight className="size-3.5" />
            </button>
          )}
        </section>

        <section className="rise [animation-delay:120ms]" aria-label="Example result">
          <Specimen />
        </section>
      </main>

      <section id="how" className="relative border-t border-rule bg-surface/60">
        <div className="mx-auto max-w-6xl px-6 py-20">
          <div className="flex flex-wrap items-end justify-between gap-6">
            <h2 className="max-w-lg font-display text-[2.6rem] leading-[1.05] text-ink">Evidence first. Then the ranking.</h2>
            <p className="font-mono text-sm text-ink-3">
              {jobs.data ? `${jobs.data.toLocaleString()} live roles indexed` : " "}
            </p>
          </div>
          <ol className="mt-14 grid gap-10 md:grid-cols-3">
            {STEPS.map((s, i) => (
              <li key={s.title} className="border-t border-ink pt-5">
                <span className="font-mono text-xs text-ink-3">0{i + 1}</span>
                <h3 className="mt-3 font-display text-2xl text-ink">{s.title}</h3>
                <p className="mt-2 text-[15px] leading-relaxed text-ink-2">{s.body}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <footer className="relative mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-6 py-8 text-xs text-ink-3">
        <span>SkillProof — built in a week, measured in public.</span>
        <span className="font-mono">Greenhouse · Lever · GitHub</span>
      </footer>
    </div>
  );
}

const STEPS = [
  {
    title: "Read",
    body: "Your repositories are read at a fixed commit: manifests, configs and source. A skill only counts as demonstrated when we can point at the lines.",
  },
  {
    title: "Match",
    body: "Thousands of live postings are scored against what you've shown — skills, role fit, level and freshness — and every score can be taken apart.",
  },
  {
    title: "Grow",
    body: "See which missing skills would lift your matches most, quoted straight from the job posts that ask for them. Then ask the agent anything.",
  },
];

/** An illustrative result card, drawn with the real components' visual language. */
function Specimen() {
  return (
    <div className="relative mx-auto max-w-md">
      <div className="absolute -inset-3 -z-10 rotate-[-2deg] rounded-[22px] border border-rule bg-surface/50" />
      <div className="rounded-2xl border border-rule bg-surface shadow-float">
        <div className="flex items-center justify-between border-b border-rule px-5 py-3">
          <span className="eyebrow">Example</span>
          <span className="font-mono text-[11px] text-ink-3">commit 4f2a9c1</span>
        </div>
        <div className="px-5 pt-5 pb-4">
          <div className="flex items-start justify-between gap-4">
            <div>
              <p className="text-[15px] font-medium text-ink">Backend Engineer Intern</p>
              <p className="mt-0.5 text-sm text-ink-3">Remote · posted 3d ago</p>
            </div>
            <span className="font-display text-5xl leading-none text-ink tabular">
              87<span className="ml-0.5 align-top font-sans text-[0.28em] text-ink-3">/100</span>
            </span>
          </div>
          <div className="mt-4 flex h-1.5 overflow-hidden rounded-full bg-sunken">
            <div className="w-[48%] bg-accent" />
            <div className="w-[17%] bg-accent/55" />
            <div className="w-[15%] bg-brass/70" />
            <div className="w-[7%] bg-ink-3/60" />
          </div>
        </div>
        <ul className="divide-y divide-rule border-t border-rule text-sm">
          {[
            { skill: "FastAPI", state: "demonstrated" as const, proof: "api/v1/jobs.py L53–95" },
            { skill: "PostgreSQL", state: "demonstrated" as const, proof: "db/session.py L12–30" },
            { skill: "Docker", state: "detected" as const, proof: "docker-compose.yml" },
          ].map((row) => (
            <li key={row.skill} className="flex items-center justify-between gap-3 px-5 py-2.5">
              <span className="flex items-center gap-2 text-ink">
                <StatusDot state={row.state} />
                {row.skill}
              </span>
              <span className="truncate font-mono text-xs text-accent">{row.proof}</span>
            </li>
          ))}
          <li className="flex items-center justify-between gap-3 px-5 py-2.5">
            <span className="flex items-center gap-2 text-ink">
              <StatusDot state="missing" />
              Kubernetes
            </span>
            <span className="font-mono text-xs text-brass">+6.1 if learned</span>
          </li>
        </ul>
      </div>
    </div>
  );
}

function Backdrop() {
  // A faint ruled-paper grid, fading out: texture without decoration.
  return (
    <div
      aria-hidden
      className="pointer-events-none absolute inset-x-0 top-0 h-[720px] opacity-60 [mask-image:linear-gradient(to_bottom,black,transparent)]"
      style={{
        backgroundImage:
          "linear-gradient(to right, var(--rule) 1px, transparent 1px), linear-gradient(to bottom, var(--rule) 1px, transparent 1px)",
        backgroundSize: "56px 56px",
      }}
    />
  );
}
