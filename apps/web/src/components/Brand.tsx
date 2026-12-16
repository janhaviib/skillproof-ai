import { Moon, Sun } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { toggleTheme } from "../lib/session";

export function Wordmark({ to = "/" }: { to?: string }) {
  return (
    <Link to={to} className="inline-flex items-center gap-2" aria-label="SkillProof home">
      <span className="grid size-6 place-items-center rounded-md bg-ink text-paper">
        <svg viewBox="0 0 32 32" className="size-4" aria-hidden>
          <path d="M9 17.5l4.5 4.5L23 11" fill="none" stroke="currentColor" strokeWidth="3.6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </span>
      <span className="text-[15px] font-medium tracking-tight text-ink">SkillProof</span>
    </Link>
  );
}

export function ThemeToggle({ className = "" }: { className?: string }) {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  return (
    <button
      onClick={() => setDark(toggleTheme())}
      className={`grid size-8 place-items-center rounded-md text-ink-3 transition-colors hover:bg-sunken hover:text-ink ${className}`}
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
      className="grid shrink-0 place-items-center rounded-full bg-sunken text-xs font-medium text-ink-2"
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
      className="shrink-0 rounded-full bg-sunken"
    />
  );
}
