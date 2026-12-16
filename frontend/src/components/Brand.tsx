import { Moon, Sun } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { toggleTheme } from "../lib/session";

export function Wordmark({ to = "/" }: { to?: string }) {
  return (
    <Link to={to} className="group inline-flex items-center gap-2.5" aria-label="SkillProof home">
      <span className="relative grid size-7 place-items-center rounded-[7px] bg-ink text-paper">
        <svg viewBox="0 0 32 32" className="size-5" aria-hidden>
          <path d="M9 17.5l4.5 4.5L23 11" fill="none" stroke="currentColor" strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <span className="absolute -right-0.5 -bottom-0.5 size-2 rounded-full bg-accent ring-2 ring-paper" />
      </span>
      <span className="font-display text-[1.45rem] leading-none tracking-[-0.01em] text-ink">SkillProof</span>
    </Link>
  );
}

export function ThemeToggle({ className = "" }: { className?: string }) {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  return (
    <button
      onClick={() => setDark(toggleTheme())}
      className={`grid size-9 place-items-center rounded-lg text-ink-3 transition-colors hover:bg-sunken hover:text-ink ${className}`}
      aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
      title={dark ? "Light theme" : "Dark theme"}
    >
      {dark ? <Sun className="size-4" /> : <Moon className="size-4" />}
    </button>
  );
}

export function Avatar({ login, size = 32 }: { login: string; size?: number }) {
  const [failed, setFailed] = useState(false);
  return failed ? (
    <span
      style={{ width: size, height: size }}
      className="grid shrink-0 place-items-center rounded-full bg-accent-soft font-display text-accent"
    >
      {login[0]?.toUpperCase()}
    </span>
  ) : (
    <img
      src={`https://github.com/${login}.png?size=${size * 2}`}
      alt=""
      width={size}
      height={size}
      onError={() => setFailed(true)}
      className="shrink-0 rounded-full bg-sunken ring-1 ring-rule"
    />
  );
}
