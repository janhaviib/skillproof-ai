import { useMutation, useQuery } from "@tanstack/react-query";
import {
  BookOpenCheck,
  Compass,
  FileCode2,
  FileText,
  LayoutGrid,
  LogOut,
  MessageSquareText,
  RefreshCw,
  Search,
  Send,
} from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router";
import { Avatar, ThemeToggle, Wordmark } from "../components/Brand";
import { Button, Card, cx, ErrorNote } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { followUpsDue, useOutreach } from "../lib/outreach";
import { setLogin, useLogin } from "../lib/session";

const NAV = [
  { to: "/app", label: "Overview", icon: LayoutGrid, end: true, dot: "bg-sun" },
  { to: "/app/matches", label: "Matches", icon: Compass, dot: "bg-mint" },
  { to: "/app/resume", label: "Resume", icon: FileText, dot: "bg-lilac" },
  { to: "/app/outreach", label: "Outreach", icon: Send, dot: "bg-coral" },
  { to: "/app/learn", label: "Learn next", icon: BookOpenCheck, dot: "bg-sun" },
  { to: "/app/proof", label: "Your proof", icon: FileCode2, dot: "bg-mint" },
  { to: "/app/search", label: "Search jobs", icon: Search, dot: "bg-sky" },
  { to: "/app/ask", label: "Ask", icon: MessageSquareText, dot: "bg-lilac" },
];

export function useProfile(login: string) {
  return useQuery({ queryKey: ["profile", login], queryFn: () => api.profile(login), staleTime: 60_000 });
}

export function AppLayout() {
  const login = useLogin();
  return <Shell login={login} />;
}

function Shell({ login }: { login: string | null }) {
  const navigate = useNavigate();
  const outreach = useOutreach();
  const due = followUpsDue(outreach, new Date()).length;
  const signOut = () => {
    setLogin(null);
    navigate("/");
  };

  const navItems = (mobile: boolean) =>
    NAV.map(({ to, label, icon: Icon, end, dot }) => (
      <NavLink
        key={to}
        to={to}
        end={end}
        className={({ isActive }) =>
          mobile
            ? cx(
                "h-9 shrink-0 rounded-full border-2 px-3.5 text-[13px] leading-[2rem] font-semibold whitespace-nowrap",
                isActive ? "border-rule-strong bg-ink text-paper" : "border-transparent text-ink-2",
              )
            : cx(
                "group flex h-10 items-center gap-3 rounded-full border-2 px-3 text-sm font-semibold transition-all",
                isActive
                  ? "sticker-sm border-rule-strong bg-surface text-ink"
                  : "border-transparent text-ink-2 hover:translate-x-0.5 hover:text-ink",
              )
        }
      >
        {({ isActive }) => (
          <>
            {!mobile && (
              <span
                className={cx(
                  "grid size-6 place-items-center rounded-full border-[1.5px] border-rule-strong text-[#17121f] transition-transform group-hover:-rotate-6",
                  isActive ? dot : "bg-sunken",
                )}
              >
                <Icon className="size-3.5" strokeWidth={2.2} />
              </span>
            )}
            {label}
            {label === "Outreach" && due > 0 && (
              <span className="ml-auto grid size-5 place-items-center rounded-full bg-coral text-[11px] font-bold text-[#17121f]" title="Follow-ups due">
                {due}
              </span>
            )}
          </>
        )}
      </NavLink>
    ));

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[256px_1fr]">
      <aside className="sticky top-0 hidden h-dvh flex-col border-r-2 border-rule-strong bg-sunken/50 px-4 py-6 lg:flex">
        <div className="px-2">
          <Wordmark to="/app" />
        </div>
        <nav className="mt-9 flex flex-col gap-1" aria-label="Main">
          {navItems(false)}
        </nav>
        <div className="mt-auto space-y-1">
          {login ? <AccountCard login={login} onSignOut={signOut} /> : <ConnectCard />}
        </div>
      </aside>

      <header className="sticky top-0 z-30 border-b-2 border-rule-strong bg-paper/95 backdrop-blur lg:hidden">
        <div className="flex items-center justify-between px-4 py-3">
          <Wordmark to="/app" />
          <div className="flex items-center gap-1">
            <ThemeToggle />
            {login && (
              <button onClick={signOut} aria-label="Switch user" className="rounded-full">
                <Avatar login={login} size={30} />
              </button>
            )}
          </div>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-3 pb-2" aria-label="Main">
          {navItems(true)}
        </nav>
      </header>

      <main className="min-w-0">
        <Outlet />
      </main>
    </div>
  );
}

function AccountCard({ login, onSignOut }: { login: string; onSignOut: () => void }) {
  const navigate = useNavigate();
  const profile = useProfile(login);
  const reread = useMutation({ mutationFn: () => api.analyse(login), onSuccess: (run) => navigate(`/analyze/${run.id}`) });
  return (
    <>
      <div className="sticker-sm flex items-center gap-3 rounded-2xl bg-surface p-2.5">
        <Avatar login={login} size={34} />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold text-ink">{login}</p>
          <p className="truncate font-mono text-[11px] text-ink-3">
            {profile.data ? `${profile.data.repositories.length} repos read` : " "}
          </p>
        </div>
        <ThemeToggle className="size-8" />
      </div>
      <div className="flex gap-1 pt-1">
        <button
          onClick={() => reread.mutate()}
          disabled={reread.isPending}
          className="flex h-8 flex-1 items-center justify-center gap-1.5 rounded-full text-xs font-medium text-ink-3 hover:bg-surface hover:text-ink"
          title="Read your GitHub again, e.g. after pushing new code"
        >
          <RefreshCw className={cx("size-3.5", reread.isPending && "animate-spin")} /> Re-read
        </button>
        <button
          onClick={onSignOut}
          className="flex h-8 flex-1 items-center justify-center gap-1.5 rounded-full text-xs font-medium text-ink-3 hover:bg-surface hover:text-ink"
        >
          <LogOut className="size-3.5" /> Switch user
        </button>
      </div>
    </>
  );
}

function ConnectCard() {
  return (
    <div className="sticker-sm rounded-2xl bg-lilac-soft p-3.5">
      <p className="text-sm font-semibold text-ink">No GitHub linked</p>
      <p className="mt-1 text-xs leading-relaxed text-ink-2">Link it to turn your code into proof. Your resume works without it.</p>
      <div className="mt-3 flex items-center justify-between">
        <Link to="/" className="text-xs font-semibold text-ink underline underline-offset-4">
          Link GitHub
        </Link>
        <ThemeToggle className="size-8" />
      </div>
    </div>
  );
}

const GITHUB_LOGIN = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$/;

/** Pages built on the GitHub profile. Without a login, explain and offer both ways in. */
export function RequireGitHub({ children }: { children: ReactNode }) {
  const login = useLogin();
  if (!login) return <ConnectGitHub />;
  return <ProfileGate login={login}>{children}</ProfileGate>;
}

function ProfileGate({ login, children }: { login: string; children: ReactNode }) {
  const navigate = useNavigate();
  const profile = useProfile(login);
  const reread = useMutation({ mutationFn: () => api.analyse(login), onSuccess: (run) => navigate(`/analyze/${run.id}`) });
  if (profile.error instanceof ApiError && profile.error.status === 404) {
    return (
      <div className="mx-auto max-w-xl px-6 py-24">
        <h1 className="font-display text-4xl text-ink">We haven't read {login}'s GitHub yet.</h1>
        <p className="mt-3 text-ink-2">It takes about a minute. Public repositories only.</p>
        <Button className="mt-6" busy={reread.isPending} onClick={() => reread.mutate()}>
          Read github.com/{login}
        </Button>
        {reread.error && (
          <div className="mt-4">
            <ErrorNote error={reread.error} />
          </div>
        )}
      </div>
    );
  }
  return <>{children}</>;
}

function ConnectGitHub() {
  const navigate = useNavigate();
  const [value, setValue] = useState("");
  const username = value.trim().replace(/^@/, "").replace(/^https?:\/\/(www\.)?github\.com\//i, "").split("/")[0];
  const start = useMutation({
    mutationFn: async (login: string) => {
      try {
        await api.profile(login);
        return { login, runId: null };
      } catch {
        return { login, runId: (await api.analyse(login)).id };
      }
    },
    onSuccess: ({ login, runId }) => {
      setLogin(login);
      if (runId) navigate(`/analyze/${runId}`);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (GITHUB_LOGIN.test(username)) start.mutate(username.toLowerCase());
  };
  return (
    <div className="mx-auto grid max-w-4xl gap-6 px-6 py-16 md:grid-cols-2">
      <Card tone="mint" className="p-7">
        <p className="eyebrow">Strongest proof</p>
        <h2 className="mt-2 font-display text-3xl text-ink">Link your GitHub</h2>
        <p className="mt-2 text-sm leading-relaxed text-ink-2">We read your public repos and pin every skill to the lines that show it.</p>
        <form onSubmit={submit} className="mt-5 flex flex-col gap-3">
          <label htmlFor="gh" className="sr-only">
            GitHub username
          </label>
          <input
            id="gh"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            placeholder="your-github-username"
            className="h-12 rounded-full border-2 border-rule-strong bg-surface px-5 text-[15px] text-ink outline-none placeholder:text-ink-3"
            autoComplete="off"
            spellCheck={false}
          />
          <Button type="submit" busy={start.isPending} disabled={!GITHUB_LOGIN.test(username)}>
            Read my code
          </Button>
        </form>
        {start.error && (
          <div className="mt-3">
            <ErrorNote error={start.error} />
          </div>
        )}
      </Card>
      <Card tone="lilac" className="p-7">
        <p className="eyebrow">Fastest start</p>
        <h2 className="mt-2 font-display text-3xl text-ink">Or upload a resume</h2>
        <p className="mt-2 text-sm leading-relaxed text-ink-2">
          PDF, DOCX or text. Read in memory and never stored. You get matches, a fit check per job and specific fixes.
        </p>
        <Link
          to="/app/resume"
          className="sticker-sm pressable mt-5 inline-flex h-11 items-center rounded-full bg-surface px-5 text-sm font-semibold text-ink"
        >
          Upload a resume
        </Link>
      </Card>
    </div>
  );
}
