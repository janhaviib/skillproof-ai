import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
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
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router";
import { Avatar, ThemeToggle, Wordmark } from "../components/Brand";
import { CommandMenu, openCommandMenu } from "../components/CommandMenu";
import { Button, Card, cx, ErrorNote } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { followUpsDue, useOutreach } from "../lib/outreach";
import { setLogin, useLogin } from "../lib/session";

const NAV = [
  { to: "/app", label: "Overview", icon: LayoutGrid, end: true },
  { to: "/app/matches", label: "Matches", icon: Compass },
  { to: "/app/resume", label: "Resume", icon: FileText },
  { to: "/app/outreach", label: "Outreach", icon: Send },
  { to: "/app/learn", label: "Learn next", icon: BookOpenCheck },
  { to: "/app/proof", label: "Your proof", icon: FileCode2 },
  { to: "/app/search", label: "Search jobs", icon: Search },
  { to: "/app/ask", label: "Ask", icon: MessageSquareText },
];

export function useProfile(login: string) {
  return useQuery({
    queryKey: ["profile", login],
    queryFn: () => api.profile(login),
    staleTime: 60_000,
    // While the AI is still reading repositories, check back for upgraded skills.
    refetchInterval: (q) => (q.state.data?.ai_reading ? 12_000 : false),
  });
}

/** Each time the profile refreshes while (or just after) the AI reads, rescore everything. */
function AiReadingWatcher({ login }: { login: string }) {
  const client = useQueryClient();
  const profile = useProfile(login);
  const [wasReading, setWasReading] = useState(false);
  const reading = profile.data?.ai_reading ?? false;
  const updated = profile.dataUpdatedAt;
  useEffect(() => {
    if (reading || wasReading) client.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "profile" });
    setWasReading(reading);
  }, [updated]); // runs once per refresh of the profile
  return null;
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
    NAV.map(({ to, label, icon: Icon, end }) => (
      <NavLink
        key={to}
        to={to}
        end={end}
        className={({ isActive }) =>
          mobile
            ? cx(
                "h-8 shrink-0 rounded-md px-3 text-[13px] leading-8 font-medium whitespace-nowrap",
                isActive ? "bg-sunken text-ink" : "text-ink-3",
              )
            : cx(
                "flex h-8 items-center gap-2.5 rounded-md px-2.5 text-[13px] font-medium transition-colors",
                isActive ? "bg-sunken text-ink" : "text-ink-2 hover:bg-sunken/60 hover:text-ink",
              )
        }
      >
        {({ isActive }) => (
          <>
            {!mobile && <Icon className={cx("size-4", isActive ? "text-ink" : "text-ink-3")} strokeWidth={1.8} />}
            {label}
            {label === "Outreach" && due > 0 && (
              <span className="ml-auto rounded bg-coral px-1.5 text-[11px] font-medium text-white tabular" title="Follow-ups due">
                {due}
              </span>
            )}
          </>
        )}
      </NavLink>
    ));

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[232px_1fr]">
      <CommandMenu />
      {login && <AiReadingWatcher login={login} />}
      <aside className="sticky top-0 hidden h-dvh flex-col border-r border-rule bg-paper px-3 py-4 lg:flex">
        <div className="flex items-center justify-between px-2">
          <Wordmark to="/app" />
          <ThemeToggle />
        </div>
        <button
          onClick={openCommandMenu}
          className="mt-4 flex h-8 items-center gap-2 rounded-md border border-rule bg-surface px-2.5 text-[13px] text-ink-3 transition-colors hover:border-rule-strong hover:text-ink-2"
        >
          <Search className="size-3.5" />
          Search or jump to…
          <kbd className="ml-auto">⌘K</kbd>
        </button>
        <nav className="mt-4 flex flex-col gap-0.5" aria-label="Main">
          {navItems(false)}
        </nav>
        <div className="mt-auto">{login ? <AccountCard login={login} onSignOut={signOut} /> : <ConnectCard />}</div>
      </aside>

      <header className="sticky top-0 z-30 border-b border-rule bg-paper/90 backdrop-blur lg:hidden">
        <div className="flex items-center justify-between px-4 py-2.5">
          <Wordmark to="/app" />
          <div className="flex items-center gap-1">
            <button onClick={openCommandMenu} aria-label="Open command menu" className="grid size-8 place-items-center rounded-md text-ink-3 hover:bg-sunken">
              <Search className="size-4" />
            </button>
            <ThemeToggle />
            {login && (
              <button onClick={signOut} aria-label="Switch user" className="rounded-full">
                <Avatar login={login} size={26} />
              </button>
            )}
          </div>
        </div>
        <nav className="flex gap-0.5 overflow-x-auto px-3 pb-2" aria-label="Main">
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
    <div className="border-t border-rule pt-3">
      <div className="flex items-center gap-2.5 px-1">
        <Avatar login={login} size={28} />
        <div className="min-w-0 flex-1">
          <p className="truncate text-[13px] font-medium text-ink">{login}</p>
          <p className="truncate text-[11px] text-ink-3">{profile.data ? `${profile.data.repositories.length} repos read` : " "}</p>
        </div>
      </div>
      <div className="mt-2 flex gap-1">
        <button
          onClick={() => reread.mutate()}
          disabled={reread.isPending}
          className="flex h-7 flex-1 items-center justify-center gap-1.5 rounded-md text-xs text-ink-3 hover:bg-sunken hover:text-ink"
          title="Read your GitHub again, e.g. after pushing new code"
        >
          <RefreshCw className={cx("size-3.5", reread.isPending && "animate-spin")} /> Re-read
        </button>
        <button onClick={onSignOut} className="flex h-7 flex-1 items-center justify-center gap-1.5 rounded-md text-xs text-ink-3 hover:bg-sunken hover:text-ink">
          <LogOut className="size-3.5" /> Switch user
        </button>
      </div>
    </div>
  );
}

function ConnectCard() {
  return (
    <div className="rounded-lg border border-rule bg-surface p-3">
      <p className="text-[13px] font-medium text-ink">No GitHub linked</p>
      <p className="mt-1 text-xs leading-relaxed text-ink-3">Link it to turn your code into proof. Your resume works without it.</p>
      <Link to="/" className="mt-2.5 inline-block text-xs font-medium text-coral hover:underline">
        Link GitHub →
      </Link>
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
        <h1 className="font-display text-2xl text-ink">We haven't read {login}'s GitHub yet.</h1>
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
        <h2 className="mt-2 font-display text-xl text-ink">Link your GitHub</h2>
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
            className="h-9 rounded-md border border-rule-strong bg-paper px-3 font-mono text-[13px] text-ink outline-none placeholder:text-ink-3 focus:border-coral"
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
        <h2 className="mt-2 font-display text-xl text-ink">Or upload a resume</h2>
        <p className="mt-2 text-sm leading-relaxed text-ink-2">
          PDF, DOCX or text. Read in memory and never stored. You get matches, a fit check per job and specific fixes.
        </p>
        <Link
          to="/app/resume"
          className="border border-rule-strong hover:bg-sunken mt-5 inline-flex h-9 items-center rounded-md bg-surface px-3.5 text-sm font-medium text-ink"
        >
          Upload a resume
        </Link>
      </Card>
    </div>
  );
}
