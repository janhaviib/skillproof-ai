import {
  BookOpenCheck,
  Compass,
  CornerDownLeft,
  FileCode2,
  FileText,
  LayoutGrid,
  MessageSquareText,
  Moon,
  Search,
  Send,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router";
import { toggleTheme } from "../lib/session";
import { cx } from "./ui";

type Command = { id: string; label: string; hint?: string; icon: LucideIcon; run: () => void };

const OPEN_EVENT = "sp-command-menu";

/** Open the menu from anywhere (a button, a hint). */
export function openCommandMenu() {
  window.dispatchEvent(new Event(OPEN_EVENT));
}

/** ⌘K / Ctrl+K: jump to any page, search jobs, or switch theme without the mouse. */
export function CommandMenu() {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((o) => !o);
      }
    };
    const onOpen = () => setOpen(true);
    window.addEventListener("keydown", onKey);
    window.addEventListener(OPEN_EVENT, onOpen);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener(OPEN_EVENT, onOpen);
    };
  }, []);

  useEffect(() => {
    if (open) {
      returnFocus.current = document.activeElement as HTMLElement | null;
      setQuery("");
      setActive(0);
      requestAnimationFrame(() => input.current?.focus());
    } else {
      returnFocus.current?.focus?.();
    }
  }, [open]);

  const go = (to: string) => () => navigate(to);
  const commands = useMemo<Command[]>(() => {
    const base: Command[] = [
      { id: "overview", label: "Overview", icon: LayoutGrid, run: go("/app") },
      { id: "matches", label: "Matches", hint: "Jobs ranked for your GitHub", icon: Compass, run: go("/app/matches") },
      { id: "resume", label: "Resume", hint: "Upload and match a resume", icon: FileText, run: go("/app/resume") },
      { id: "outreach", label: "Outreach", hint: "Tracker, follow-ups, do-not-contact", icon: Send, run: go("/app/outreach") },
      { id: "learn", label: "Learn next", icon: BookOpenCheck, run: go("/app/learn") },
      { id: "proof", label: "Your proof", icon: FileCode2, run: go("/app/proof") },
      { id: "search", label: "Search jobs", icon: Search, run: go("/app/search") },
      { id: "ask", label: "Ask the career agent", icon: MessageSquareText, run: go("/app/ask") },
      { id: "theme", label: "Switch theme", hint: "Light / dark", icon: Moon, run: () => toggleTheme() },
    ];
    const q = query.trim().toLowerCase();
    const found = q ? base.filter((c) => `${c.label} ${c.hint ?? ""}`.toLowerCase().includes(q)) : base;
    if (q) {
      found.push({
        id: "search-q",
        label: `Search jobs for “${query.trim()}”`,
        icon: Search,
        run: go(`/app/search?q=${encodeURIComponent(query.trim())}`),
      });
    }
    return found;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query]);

  if (!open) return null;

  const run = (c: Command | undefined) => {
    if (!c) return;
    setOpen(false);
    c.run();
  };
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === "Escape") setOpen(false);
    else if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => Math.min(a + 1, commands.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => Math.max(a - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      run(commands[active]);
    }
  };

  return (
    <div className="fade-in fixed inset-0 z-50 bg-black/50 px-4 pt-[12vh] backdrop-blur-[2px]" onMouseDown={() => setOpen(false)}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Command menu"
        onMouseDown={(e) => e.stopPropagation()}
        className="mx-auto max-w-lg overflow-hidden rounded-xl border border-rule-strong bg-surface shadow-2xl shadow-black/40"
      >
        <div className="flex items-center gap-3 border-b border-rule px-4">
          <Search className="size-4 text-ink-3" aria-hidden />
          <input
            ref={input}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActive(0);
            }}
            onKeyDown={onKeyDown}
            placeholder="Go to a page, or type a job search…"
            aria-label="Command"
            aria-controls="command-list"
            aria-activedescendant={commands[active] ? `cmd-${commands[active].id}` : undefined}
            className="h-12 min-w-0 flex-1 bg-transparent text-sm text-ink outline-none placeholder:text-ink-3"
          />
          <kbd>esc</kbd>
        </div>
        <ul id="command-list" role="listbox" className="max-h-80 overflow-y-auto p-1.5">
          {commands.map((c, i) => (
            <li
              key={c.id}
              id={`cmd-${c.id}`}
              role="option"
              aria-selected={i === active}
              onMouseEnter={() => setActive(i)}
              onClick={() => run(c)}
              className={cx(
                "flex h-9 cursor-pointer items-center gap-3 rounded-md px-2.5 text-[13px]",
                i === active ? "bg-sunken text-ink" : "text-ink-2",
              )}
            >
              <c.icon className="size-4 shrink-0 text-ink-3" aria-hidden />
              <span className="truncate">{c.label}</span>
              {c.hint && <span className="truncate text-ink-3">{c.hint}</span>}
              {i === active && <CornerDownLeft className="ml-auto size-3.5 text-ink-3" aria-hidden />}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
