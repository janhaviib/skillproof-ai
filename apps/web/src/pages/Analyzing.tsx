import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Loader2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { Avatar, Wordmark } from "../components/Brand";
import { ScanAnimation } from "../components/ScanAnimation";
import { Button, cx, ErrorNote } from "../components/ui";
import { api } from "../lib/api";

const DONE = new Set(["succeeded", "partial", "failed", "enriching"]);
// "enriching": the rule results are stored and the AI keeps reading in the background.
const READY = new Set(["succeeded", "partial", "enriching"]);

const STAGES = [
  { after: 0, text: "Finding your public repositories" },
  { after: 4, text: "Reading manifests and configs" },
  { after: 10, text: "Reading source files" },
  { after: 20, text: "Linking each skill to the lines that prove it" },
  { after: 45, text: "Still reading — free AI models can pause when busy" },
];

export function Analyzing() {
  const { runId = "" } = useParams();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [seconds, setSeconds] = useState(0);

  const run = useQuery({
    queryKey: ["analysis", runId],
    queryFn: () => api.analysis(runId),
    refetchInterval: (q) => (q.state.data && DONE.has(q.state.data.status) ? false : 1500),
  });

  const status = run.data?.status;
  const finished = !!status && READY.has(status);

  useEffect(() => {
    if (status && DONE.has(status)) return;
    const t = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [status]);

  useEffect(() => {
    if (!finished || !run.data) return;
    client.invalidateQueries();
    const t = setTimeout(() => navigate("/app"), status === "enriching" ? 1800 : 900);
    return () => clearTimeout(t);
  }, [finished, run.data, client, navigate, status]);

  const stage = [...STAGES].reverse().find((s) => seconds >= s.after)!;
  const repos = run.data?.stats.repositories ?? [];

  return (
    <div className="min-h-dvh">
      <header className="mx-auto flex max-w-3xl items-center justify-between px-6 py-6">
        <Wordmark />
      </header>
      <main className="mx-auto max-w-3xl px-6 pt-16 pb-24">
        {run.error ? (
          <ErrorNote error={run.error} action={<Link to="/" className="text-sm font-medium underline">Start over</Link>} />
        ) : (
          <div className="rise">
            {run.data && (
              <div className="flex items-center gap-3">
                <Avatar login={run.data.github_login} size={36} />
                <span className="font-mono text-sm text-ink-2">github.com/{run.data.github_login}</span>
              </div>
            )}
            <h1 className="mt-8 font-display text-[2rem] leading-[1.1] tracking-[-0.02em] text-ink">
              {status === "failed" ? "We couldn't read this profile." : finished ? "Done. Opening your matches…" : "Reading your code."}
            </h1>

            {status === "failed" ? (
              <div className="mt-6 space-y-4">
                <ErrorNote error={new Error(run.data?.error_message ?? "The analysis failed.")} />
                <Button variant="secondary" onClick={() => navigate("/")}>
                  Try another username
                </Button>
              </div>
            ) : (
              <>
                <p className="mt-4 text-lg text-ink-2" aria-live="polite">
                  {status === "enriching"
                    ? "Your skills are in. The AI keeps reading in the background and upgrades them as it goes."
                    : finished
                      ? "Every skill below is tied to a file and line range."
                      : `${stage.text}…`}
                </p>
                <div className="mt-10 h-px w-full overflow-hidden bg-rule">
                  <div
                    className={cx("h-px bg-ink transition-[width] duration-1000 ease-out", !finished && "breathe")}
                    style={{ width: finished ? "100%" : `${Math.min(92, 8 + seconds * 2.2)}%` }}
                  />
                </div>
                <div className="mt-3 flex justify-between font-mono text-xs text-ink-3">
                  <span>{run.data?.use_llm ? "rules + AI reading" : "rules"}</span>
                  <span className="tabular">{seconds}s</span>
                </div>
                <div className="mt-8">
                  <ScanAnimation done={finished} />
                </div>
              </>
            )}

            {repos.length > 0 && (
              <ul className="mt-12 divide-y divide-rule border-y border-rule">
                {repos.map((r) => (
                  <li key={r.full_name} className="flex items-center justify-between py-3 text-sm">
                    <span className="font-mono text-ink">{r.full_name}</span>
                    <span className="flex items-center gap-1.5 text-ink-3">
                      {r.status === "failed" ? <X className="size-4 text-danger" /> : r.status === "running" ? <Loader2 className="size-4 animate-spin" /> : <Check className="size-4 text-accent" />}
                      {r.error ?? r.status}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </main>
    </div>
  );
}
