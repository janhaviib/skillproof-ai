import { useCallback, useState } from "react";

/** A small preference kept in localStorage, e.g. the target level across pages. */
export function usePref<T extends string>(key: string, fallback: T, allowed?: readonly T[]) {
  const [value, setValue] = useState<T>(() => {
    const saved = localStorage.getItem(`sp-${key}`) as T | null;
    return saved && (!allowed || allowed.includes(saved)) ? saved : fallback;
  });
  const update = useCallback(
    (next: T) => {
      localStorage.setItem(`sp-${key}`, next);
      setValue(next);
    },
    [key],
  );
  return [value, update] as const;
}

export const LEVELS = ["intern", "entry", "mid", "senior"] as const;
export const LEVEL_OPTIONS = [
  { value: "intern", label: "Intern" },
  { value: "entry", label: "Entry" },
  { value: "mid", label: "Mid" },
  { value: "senior", label: "Senior" },
] as const satisfies readonly { value: (typeof LEVELS)[number]; label: string }[];
