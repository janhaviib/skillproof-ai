import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUp, Brain, FileCode2, Plus, RotateCcw, Wrench } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import Markdown from "react-markdown";
import { useSearchParams } from "react-router";
import remarkGfm from "remark-gfm";
import { JobDrawer } from "../components/JobDrawer";
import { cx, ErrorNote, Skeleton } from "../components/ui";
import { api, ApiError, type AgentReply, type Evidence } from "../lib/api";
import { footnotes, type Footnote } from "../lib/citations";
import { lines } from "../lib/format";
import { useLogin } from "../lib/session";
import { useProfile } from "./AppLayout";

interface Turn {
  question: string;
  reply?: AgentReply;
  error?: string;
  seconds?: number;
}

interface Thread {
  conversationId: string | null;
  turns: Turn[];
}

const SUGGESTIONS = [
  "Which internships fit me best right now?",
  "What should I learn first to get more interviews?",
  "Find remote backend roles and tell me what they require.",
  "What does my code show I'm strongest at?",
];

const TOOL_LABEL: Record<string, string> = {
  get_profile: "read your profile",
  search_jobs: "searched jobs",
  match_jobs: "ranked matches",
  get_job: "opened a posting",
  skill_gaps: "found skill gaps",
  remember: "saved a note",
};

const storageKey = (login: string) => `sp-thread-${login}`;

function loadThread(login: string): Thread {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey(login)) ?? "null") as Thread | null;
    if (saved?.turns) return { ...saved, turns: saved.turns.filter((t) => t.reply || t.error) };
  } catch {
    /* ignore a corrupt entry */
  }
  return { conversationId: null, turns: [] };
}

export function Ask() {
  const login = useLogin()!;
  const client = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [thread, setThread] = useState<Thread>(() => loadThread(login));
  const [draft, setDraft] = useState("");
  const [openJob, setOpenJob] = useState<string | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const profile = useProfile(login);
  const memories = useQuery({ queryKey: ["memories", login], queryFn: () => api.memories(login) });

  const evidence = useMemo(() => {
    const map = new Map<string, Evidence>();
    for (const s of [...(profile.data?.demonstrated ?? []), ...(profile.data?.detected ?? [])])
      for (const e of s.evidence) map.set(e.id, e);
    return map;
  }, [profile.data]);

  useEffect(() => {
    localStorage.setItem(storageKey(login), JSON.stringify(thread));
  }, [login, thread]);

  const ask = useMutation({
    mutationFn: async (question: string) => {
      const started = performance.now();
      let id = thread.conversationId;
      if (!id) {
        id = (await api.startConversation(login)).conversation_id;
        setThread((t) => ({ ...t, conversationId: id }));
      }
      try {
        const reply = await api.send(id, question);
        return { reply, seconds: (performance.now() - started) / 1000 };
      } catch (error) {
        // An expired or deleted conversation: start fresh next time.
        if (error instanceof ApiError && error.status === 404) setThread((t) => ({ ...t, conversationId: null }));
        throw error;
      }
    },
    onMutate: (question) => setThread((t) => ({ ...t, turns: [...t.turns, { question }] })),
    onSuccess: ({ reply, seconds }) => {
      setThread((t) => ({ ...t, turns: t.turns.map((turn, i) => (i === t.turns.length - 1 ? { ...turn, reply, seconds } : turn)) }));
      if (reply.tool_calls.some((c) => c.name === "remember")) client.invalidateQueries({ queryKey: ["memories", login] });
    },
    onError: (error) =>
      setThread((t) => ({
        ...t,
        turns: t.turns.map((turn, i) => (i === t.turns.length - 1 ? { ...turn, error: (error as Error).message } : turn)),
      })),
  });

  // One question at a time per conversation. A ref, not ask.isPending: two calls in the same
  // tick (React StrictMode runs effects twice in development) would both see isPending false.
  const inFlight = useRef(false);
  const send = (text: string) => {
    const question = text.trim();
    if (!question || inFlight.current) return;
    inFlight.current = true;
    setDraft("");
    ask.mutate(question, { onSettled: () => (inFlight.current = false) });
  };

  // Arriving from a suggested prompt elsewhere (?q=...): ask it once.
  const fromLink = params.get("q");
  const askedFromLink = useRef<string | null>(null);
  useEffect(() => {
    if (fromLink && askedFromLink.current !== fromLink) {
      askedFromLink.current = fromLink;
      setParams({}, { replace: true });
      send(fromLink);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fromLink]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [thread.turns.length, ask.isPending]);

  const forget = useMutation({
    mutationFn: () => api.forget(login),
    onSuccess: () => client.invalidateQueries({ queryKey: ["memories", login] }),
  });

  const empty = thread.turns.length === 0;

  return (
    <div className="mx-auto grid max-w-6xl gap-10 px-6 lg:px-10 xl:grid-cols-[1fr_16rem]">
      <div className="flex min-h-[calc(100dvh-7rem)] flex-col lg:min-h-dvh">
        <div className="flex-1 pt-10 lg:pt-14">
          {empty ? (
            <EmptyState onPick={send} />
          ) : (
            <div className="space-y-14 pb-10">
              {thread.turns.map((turn, i) => (
                <TurnView
                  key={i}
                  turn={turn}
                  pending={ask.isPending && i === thread.turns.length - 1}
                  evidence={evidence}
                  onJob={setOpenJob}
                  onRetry={i === thread.turns.length - 1 && turn.error ? () => {
                    setThread((t) => ({ ...t, turns: t.turns.slice(0, -1) }));
                    send(turn.question);
                  } : undefined}
                />
              ))}
            </div>
          )}
          <div ref={bottom} />
        </div>
        <Composer value={draft} onChange={setDraft} onSend={() => send(draft)} busy={ask.isPending} />
      </div>

      <aside className="hidden pt-14 xl:block">
        <div className="sticky top-14 space-y-8">
          <button
            onClick={() => setThread({ conversationId: null, turns: [] })}
            disabled={ask.isPending || empty}
            className="flex w-full items-center gap-2 rounded-lg border border-rule px-3 py-2 text-sm text-ink-2 hover:border-ink-3 hover:text-ink disabled:opacity-40"
          >
            <Plus className="size-4" /> New conversation
          </button>
          <div>
            <p className="eyebrow flex items-center gap-1.5">
              <Brain className="size-3" /> Remembers about you
            </p>
            {memories.data && memories.data.length > 0 ? (
              <>
                <ul className="mt-3 space-y-2 text-sm text-ink-2">
                  {memories.data.map((m) => (
                    <li key={m} className="border-l-2 border-rule pl-3">
                      {m}
                    </li>
                  ))}
                </ul>
                <button onClick={() => forget.mutate()} className="mt-3 text-xs text-ink-3 underline-offset-4 hover:text-danger hover:underline">
                  Forget all
                </button>
              </>
            ) : (
              <p className="mt-3 text-sm text-ink-3">Nothing yet. Say “remember I only want remote roles” and it will.</p>
            )}
          </div>
          <p className="text-xs leading-relaxed text-ink-3">
            Answers come from tools over your profile and the live job index. Numbered sources are checked against what the
            tools returned; anything unverified is marked.
          </p>
        </div>
      </aside>

      {openJob && <JobDrawer jobId={openJob} onClose={() => setOpenJob(null)} />}
    </div>
  );
}

function EmptyState({ onPick }: { onPick: (q: string) => void }) {
  return (
    <div className="rise pt-8 lg:pt-16">
      <p className="eyebrow">Career agent</p>
      <h1 className="mt-3 max-w-xl font-display text-[3.2rem] leading-[1.02] tracking-[-0.01em] text-ink">What do you want to know?</h1>
      <p className="mt-4 max-w-lg text-[15px] text-ink-2">
        It reads your profile, searches and ranks live jobs, and cites every job and line of code it relies on.
      </p>
      <ul className="mt-10 grid gap-2 sm:grid-cols-2">
        {SUGGESTIONS.map((s) => (
          <li key={s}>
            <button
              onClick={() => onPick(s)}
              className="h-full w-full rounded-xl border border-rule bg-surface px-4 py-3.5 text-left text-[15px] text-ink-2 transition-colors hover:border-ink-3 hover:text-ink"
            >
              {s}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function TurnView({
  turn,
  pending,
  evidence,
  onJob,
  onRetry,
}: {
  turn: Turn;
  pending: boolean;
  evidence: Map<string, Evidence>;
  onJob: (id: string) => void;
  onRetry?: () => void;
}) {
  const { markdown, notes } = useMemo(() => footnotes(turn.reply?.reply ?? ""), [turn.reply]);
  const verified = useMemo(
    () => new Set(turn.reply?.citations.filter((c) => c.verified).map((c) => `${c.kind}:${c.id.toLowerCase()}`)),
    [turn.reply],
  );
  const openNote = (note: Footnote) => {
    if (note.kind === "job") onJob(note.id);
    else {
      const e = evidence.get(note.id);
      if (e) window.open(e.permalink, "_blank", "noreferrer");
    }
  };

  return (
    <article className="rise">
      <h2 className="font-display text-[1.85rem] leading-[1.15] text-ink">{turn.question}</h2>

      {pending && <Working />}

      {turn.error && (
        <div className="mt-5">
          <ErrorNote
            error={new Error(turn.error)}
            action={
              onRetry && (
                <button onClick={onRetry} className="inline-flex items-center gap-1.5 text-sm font-medium text-ink underline-offset-4 hover:underline">
                  <RotateCcw className="size-3.5" /> Try again
                </button>
              )
            }
          />
        </div>
      )}

      {turn.reply && (
        <>
          <Activity reply={turn.reply} seconds={turn.seconds} />
          <div className="prose-answer mt-5 max-w-[68ch]">
            <Markdown
              remarkPlugins={[remarkGfm]}
              components={{
                a: ({ href, children }) => {
                  const key = href?.startsWith("#cite-") ? href.slice(6) : null;
                  const note = key ? notes.find((n) => `${n.kind}:${n.id}` === key) : null;
                  if (note) {
                    const ok = verified.has(key!);
                    return (
                      <button
                        onClick={() => openNote(note)}
                        title={ok ? "Open source" : "Not returned by any tool — treat with care"}
                        className={cx(
                          "mx-0.5 inline-grid h-[1.15rem] min-w-[1.15rem] -translate-y-[0.35em] place-items-center rounded px-1 align-baseline font-mono text-[10.5px] leading-none transition-colors",
                          ok ? "bg-accent-soft text-accent hover:bg-accent hover:text-accent-ink" : "bg-danger-soft text-danger line-through",
                        )}
                      >
                        {children}
                      </button>
                    );
                  }
                  return (
                    <a href={href} target="_blank" rel="noreferrer" className="underline decoration-rule-strong underline-offset-4 hover:decoration-ink">
                      {children}
                    </a>
                  );
                },
              }}
            >
              {markdown}
            </Markdown>
          </div>
          <Notice reply={turn.reply} />
          {notes.length > 0 && <Sources notes={notes} verified={verified} evidence={evidence} onOpen={openNote} />}
        </>
      )}
    </article>
  );
}

function Working() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="mt-5" aria-live="polite">
      <p className="flex items-center gap-2 font-mono text-xs text-ink-3">
        <span className="breathe size-1.5 rounded-full bg-accent" />
        {seconds < 4 ? "Reading your profile" : seconds < 10 ? "Checking live jobs" : "Putting the answer together"}
        <span className="tabular">· {seconds}s</span>
      </p>
      <div className="mt-5 max-w-[68ch] space-y-2.5">
        <Skeleton className="h-4" />
        <Skeleton className="h-4 w-11/12" />
        <Skeleton className="h-4 w-4/5" />
      </div>
      {seconds >= 15 && (
        <p className="fade-in mt-4 text-sm text-ink-3">Free AI models pause when they're busy — this can take up to a minute.</p>
      )}
    </div>
  );
}

function Activity({ reply, seconds }: { reply: AgentReply; seconds?: number }) {
  const used = [...new Set(reply.tool_calls.map((c) => TOOL_LABEL[c.name] ?? c.name))];
  return (
    <p className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[11.5px] text-ink-3">
      <Wrench className="size-3" aria-hidden />
      {used.length ? used.join(" · ") : "answered directly"}
      <span className="text-rule-strong">/</span>
      {reply.steps} step{reply.steps === 1 ? "" : "s"}
      {seconds !== undefined && <span className="tabular">· {seconds.toFixed(1)}s</span>}
    </p>
  );
}

function Notice({ reply }: { reply: AgentReply }) {
  const text =
    reply.stop === "step_limit"
      ? "This answer used the most steps allowed for one message, so it may be incomplete. Ask a narrower follow-up."
      : reply.stop === "max_tokens"
        ? "The answer was cut short. Ask for the rest."
        : reply.unverified_citations > 0
          ? `${reply.unverified_citations} cited source${reply.unverified_citations > 1 ? " was" : "s were"} not returned by any tool and ${reply.unverified_citations > 1 ? "are" : "is"} struck through.`
          : null;
  return text ? <p className="mt-2 max-w-[68ch] rounded-lg bg-sunken px-3 py-2 text-sm text-ink-2">{text}</p> : null;
}

function Sources({
  notes,
  verified,
  evidence,
  onOpen,
}: {
  notes: Footnote[];
  verified: Set<string>;
  evidence: Map<string, Evidence>;
  onOpen: (n: Footnote) => void;
}) {
  return (
    <section className="mt-6 max-w-[68ch] border-t border-rule pt-4">
      <p className="eyebrow mb-2">Sources</p>
      <ol className="space-y-1">
        {notes.map((n) => (
          <li key={n.n}>
            <button onClick={() => onOpen(n)} className="group flex w-full items-baseline gap-3 rounded-md px-1 py-1 text-left text-sm hover:bg-sunken/60">
              <span className="w-5 shrink-0 font-mono text-xs text-ink-3">{n.n}.</span>
              {n.kind === "job" ? <JobSource id={n.id} /> : <EvidenceSource evidence={evidence.get(n.id)} />}
              {!verified.has(`${n.kind}:${n.id}`) && <span className="ml-auto shrink-0 font-mono text-[11px] text-danger">unverified</span>}
            </button>
          </li>
        ))}
      </ol>
    </section>
  );
}

function JobSource({ id }: { id: string }) {
  const job = useQuery({ queryKey: ["job", id], queryFn: () => api.job(id), retry: false });
  if (job.isPending) return <Skeleton className="h-4 w-64" />;
  if (!job.data) return <span className="text-ink-3">A job that's no longer listed</span>;
  return (
    <span className="min-w-0 truncate text-ink-2 group-hover:text-ink">
      <span className="text-ink">{job.data.title}</span> · {job.data.company_name}
    </span>
  );
}

function EvidenceSource({ evidence }: { evidence?: Evidence }) {
  if (!evidence) return <span className="text-ink-3">Code evidence</span>;
  return (
    <span className="flex min-w-0 items-center gap-1.5 truncate font-mono text-xs text-accent">
      <FileCode2 className="size-3.5 shrink-0" />
      {evidence.repository}/{evidence.path} {lines(evidence.line_start, evidence.line_end)}
    </span>
  );
}

function Composer({ value, onChange, onSend, busy }: { value: string; onChange: (v: string) => void; onSend: () => void; busy: boolean }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [value]);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSend();
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      onSend();
    }
  };
  return (
    <div className="sticky bottom-0 bg-gradient-to-t from-paper via-paper to-paper/0 pt-6 pb-6">
      <form
        onSubmit={submit}
        className="flex items-end gap-2 rounded-2xl border border-rule-strong bg-surface p-2 pl-4 shadow-[0_8px_30px_-12px_rgb(0_0_0/0.15)] transition-colors focus-within:border-ink"
      >
        <textarea
          ref={ref}
          rows={1}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={onKey}
          maxLength={4000}
          placeholder="Ask about jobs, your skills, or what to learn…"
          aria-label="Message"
          className="max-h-[200px] min-h-10 flex-1 resize-none bg-transparent py-2.5 text-[15px] leading-relaxed text-ink outline-none placeholder:text-ink-3"
        />
        <button
          type="submit"
          disabled={busy || !value.trim()}
          aria-label="Send"
          className="grid size-10 shrink-0 place-items-center rounded-xl bg-ink text-paper transition-opacity hover:bg-ink/88 disabled:opacity-30"
        >
          <ArrowUp className="size-4" />
        </button>
      </form>
      <p className="mt-2 text-center text-[11px] text-ink-3">Enter to send · Shift + Enter for a new line</p>
    </div>
  );
}
