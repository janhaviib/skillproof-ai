import { Moon, Sun } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { toggleTheme } from "../lib/session";

export function Wordmark({ to = "/" }: { to?: string }) {
  return (
    <Link to={to} className="group inline-flex items-center gap-2.5" aria-label="SkillProof home">
      <span className="sticker-sm relative grid size-8 -rotate-6 place-items-center rounded-[10px] bg-mint text-[#17121f] transition-transform group-hover:rotate-0">
        <svg viewBox="0 0 32 32" className="size-5" aria-hidden>
          <path d="M9 17.5l4.5 4.5L23 11" fill="none" stroke="currentColor" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <span className="absolute -top-1 -right-1 size-2.5 rounded-full border-[1.5px] border-[#17121f] bg-coral" />
      </span>
      <span className="font-display text-[1.5rem] leading-none text-ink">skillproof</span>
    </Link>
  );
}

export function ThemeToggle({ className = "" }: { className?: string }) {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  return (
    <button
      onClick={() => setDark(toggleTheme())}
      className={`grid size-9 place-items-center rounded-full text-ink-2 transition-colors hover:bg-sunken hover:text-ink ${className}`}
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
      className="grid shrink-0 place-items-center rounded-full border-2 border-rule-strong bg-lilac font-display text-[#17121f]"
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
      className="shrink-0 rounded-full border-2 border-rule-strong bg-sunken"
    />
  );
}
