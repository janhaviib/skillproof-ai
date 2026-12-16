// "Your kit": the name you sign emails with and your last resume analysis, kept in this
// browser only. The server is stateless for resumes; pages send the analysis back when needed.
import { useSyncExternalStore } from "react";
import type { ResumeAnalysis } from "./resume";

export interface Kit {
  name: string;
  resume: ResumeAnalysis | null;
  resumeFile: string | null;
}

const KEY = "sp-kit";
const EMPTY: Kit = { name: "", resume: null, resumeFile: null };
const listeners = new Set<() => void>();
let cache: { raw: string | null; kit: Kit } = { raw: null, kit: EMPTY };

function read(): Kit {
  const raw = localStorage.getItem(KEY);
  if (raw !== cache.raw) {
    try {
      cache = { raw, kit: raw ? { ...EMPTY, ...(JSON.parse(raw) as Partial<Kit>) } : EMPTY };
    } catch {
      cache = { raw, kit: EMPTY };
    }
  }
  return cache.kit;
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

export function updateKit(patch: Partial<Kit>) {
  localStorage.setItem(KEY, JSON.stringify({ ...read(), ...patch }));
  listeners.forEach((l) => l());
}

export function useKit(): Kit {
  return useSyncExternalStore(subscribe, read, () => EMPTY);
}
