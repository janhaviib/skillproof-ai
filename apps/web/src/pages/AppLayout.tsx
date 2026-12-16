import { useMutation, useQuery } from "@tanstack/react-query";
import { BookOpenCheck, Compass, FileCode2, LayoutGrid, LogOut, MessageSquareText, RefreshCw, Search } from "lucide-react";
import { Navigate, NavLink, Outlet, useNavigate } from "react-router";
import { Avatar, ThemeToggle, Wordmark } from "../components/Brand";
import { Button, cx, ErrorNote } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { setLogin, useLogin } from "../lib/session";

const NAV = [
  { to: "/app", label: "Overview", icon: LayoutGrid, end: true },
  { to: "/app/matches", label: "Matches", icon: Compass },
  { to: "/app/learn", label: "Learn next", icon: BookOpenCheck },
  { to: "/app/proof", label: "Your proof", icon: FileCode2 },
  { to: "/app/search", label: "Search jobs", icon: Search },
  { to: "/app/ask", label: "Ask", icon: MessageSquareText },
];

export function useProfile(login: string) {
  return useQuery({ queryKey: ["profile", login], queryFn: () => api.profile(login), staleTime: 60_000 });
}

export function AppLayout() {
  const login = useLogin();
  if (!login) return <Navigate to="/" replace />;
  return <Shell login={login} />;
}

function Shell({ login }: { login: string }) {
  const navigate = useNavigate();
  const profile = useProfile(login);
  const reread = useMutation({
    mutationFn: () => api.analyse(login),
    onSuccess: (run) => navigate(`/analyze/${run.id}`),
  });
  const signOut = () => {
    setLogin(null);
    navigate("/");
  };

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[248px_1fr]">
      {/* Desktop sidebar */}
      <aside className="sticky top-0 hidden h-dvh flex-col border-r border-rule bg-surface/50 px-4 py-6 lg:flex">
        <div className="px-2">
          <Wordmark to="/app" />
        </div>
        <nav className="mt-10 flex flex-col gap-0.5" aria-label="Main">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                cx(
                  "group flex h-9 items-center gap-3 rounded-lg px-2.5 text-sm transition-colors",
                  isActive ? "bg-ink text-paper" : "text-ink-2 hover:bg-sunken hover:text-ink",
                )
              }
            >
              <Icon className="size-4 opacity-80" strokeWidth={1.75} />
              {label}
            </NavLink>
          ))}
        </nav>

        <div className="mt-auto space-y-1">
          <div className="flex items-center gap-3 rounded-xl border border-rule bg-surface p-2.5">
            <Avatar login={login} size={32} />
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-ink">{login}</p>
              <p className="truncate font-mono text-[11px] text-ink-3">
                {profile.data ? `${profile.data.repositories.length} repos read` : " "}
              </p>
            </div>
            <ThemeToggle className="size-8" />
          </div>
          <div className="flex gap-1">
            <button
              onClick={() => reread.mutate()}
              disabled={reread.isPending}
              className="flex h-8 flex-1 items-center justify-center gap-1.5 rounded-lg text-xs text-ink-3 hover:bg-sunken hover:text-ink"
              title="Read your GitHub again, e.g. after pushing new code"
            >
              <RefreshCw className={cx("size-3.5", reread.isPending && "animate-spin")} /> Re-read GitHub
            </button>
            <button
              onClick={signOut}
              className="flex h-8 flex-1 items-center justify-center gap-1.5 rounded-lg text-xs text-ink-3 hover:bg-sunken hover:text-ink"
            >
              <LogOut className="size-3.5" /> Switch user
            </button>
          </div>
        </div>
      </aside>

      {/* Mobile header */}
      <header className="sticky top-0 z-30 border-b border-rule bg-paper/90 backdrop-blur lg:hidden">
        <div className="flex items-center justify-between px-4 py-3">
          <Wordmark to="/app" />
          <div className="flex items-center gap-1">
            <ThemeToggle />
            <button onClick={signOut} aria-label="Switch user" className="rounded-full">
              <Avatar login={login} size={30} />
            </button>
          </div>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-3 pb-2" aria-label="Main">
          {NAV.map(({ to, label, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                cx(
                  "h-8 shrink-0 rounded-full px-3 text-[13px] leading-8 whitespace-nowrap",
                  isActive ? "bg-ink text-paper" : "text-ink-2",
                )
              }
            >
              {label}
            </NavLink>
          ))}
        </nav>
      </header>

      <main className="min-w-0">
        {profile.error instanceof ApiError && profile.error.status === 404 ? (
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
        ) : (
          <Outlet />
        )}
      </main>
    </div>
  );
}
