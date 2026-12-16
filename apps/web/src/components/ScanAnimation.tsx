import { Check } from "lucide-react";
import { useEffect, useState } from "react";
import { cx } from "./ui";

// Placeholder "code" lines: indent and width of each bar, in characters. Decorative only.
const LINES: [number, number][] = [
  [0, 18], [2, 30], [2, 24], [4, 36], [4, 14], [2, 0],
  [0, 22], [2, 34], [4, 28], [4, 20], [2, 12], [0, 26],
];
// Lines that "prove" a skill when the scan passes them.
const PROVEN = new Set([1, 3, 7, 8, 11]);
const STEP_MS = 520;

/** A scan line reads placeholder code; proven lines flash a check that then dissolves. */
export function ScanAnimation({ done = false }: { done?: boolean }) {
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (done) return;
    const t = setInterval(() => setTick((n) => n + 1), STEP_MS);
    return () => clearInterval(t);
  }, [done]);

  const active = tick % LINES.length;
  const pass = Math.floor(tick / LINES.length);

  return (
    <div aria-hidden className="overflow-hidden rounded-lg border border-rule bg-surface">
      <div className="flex items-center gap-1.5 border-b border-rule px-3 py-2">
        <span className="size-2 rounded-full bg-rule-strong" />
        <span className="size-2 rounded-full bg-rule-strong" />
        <span className="size-2 rounded-full bg-rule-strong" />
      </div>
      <ol className="py-2 font-mono text-[11px]">
        {LINES.map(([indent, width], i) => {
          const scanning = !done && i === active;
          const flash = !done && PROVEN.has(i) && (pass > 0 || i <= active);
          return (
            <li
              key={i}
              className={cx(
                "relative grid grid-cols-[2.25rem_1fr] items-center py-[3px] transition-colors duration-300",
                scanning && "bg-coral/10",
              )}
            >
              {scanning && <span className="absolute inset-y-0 left-0 w-0.5 bg-coral" />}
              <span className="pr-3 text-right text-ink-3 tabular">{i + 1}</span>
              <span className="flex h-4 items-center gap-2" style={{ paddingLeft: `${indent * 0.5}rem` }}>
                {width > 0 && (
                  <span
                    className={cx(
                      "h-1.5 rounded-full transition-colors duration-500",
                      (done && PROVEN.has(i)) || (flash && i === active) ? "bg-chart-1/60" : "bg-rule-strong",
                    )}
                    style={{ width: `${width * 0.42}rem` }}
                  />
                )}
                {done && PROVEN.has(i) ? (
                  <Check className="size-4 text-chart-1" />
                ) : (
                  flash && (
                    // The key restarts the animation on every pass.
                    <Check key={`${i}-${i <= active ? pass : pass - 1}`} className="check-dissolve size-4 text-chart-1" />
                  )
                )}
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
