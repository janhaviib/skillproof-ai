import { AlertTriangle, ArrowUpRight, Loader2 } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { ApiError, type ScoreBreakdown } from "../lib/api";

export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

// ---------- buttons ----------

type Variant = "primary" | "secondary" | "ghost";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-coral text-white hover:brightness-110 active:brightness-95",
  secondary: "border border-rule-strong bg-surface text-ink hover:bg-sunken",
  ghost: "text-ink-2 hover:bg-sunken hover:text-ink",
};

export function Button({
  variant = "primary",
  busy,
  className,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }) {
  return (
    <button
      {...props}
      disabled={props.disabled || busy}
      className={cx(
        "inline-flex h-9 items-center justify-center gap-2 rounded-md px-3.5 text-[13px] font-medium transition-[background-color,filter] duration-150 disabled:opacity-50",
        VARIANTS[variant],
        className,
      )}
    >
      {busy && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function ExternalLink({ href, children, className }: { href: string; children: ReactNode; className?: string }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className={cx("group inline-flex items-center gap-1 underline-offset-4 hover:underline", className)}
    >
      {children}
      <ArrowUpRight className="size-3.5 opacity-60 transition-transform" aria-hidden />
    </a>
  );
}

// ---------- segmented control ----------

export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
  size = "md",
}: {
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
  label: string;
  size?: "sm" | "md";
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-md border border-rule bg-sunken p-0.5">
      {options.map((o) => {
        const active = o.value === value;
        return (
          <button
            key={o.value}
            role="radio"
            aria-checked={active}
            onClick={() => onChange(o.value)}
            className={cx(
              "rounded-[5px] font-medium transition-colors duration-150",
              size === "sm" ? "h-6 px-2.5 text-xs" : "h-7 px-3 text-[13px]",
              active ? "bg-surface text-ink shadow-[0_0_0_1px_var(--rule-strong)]" : "text-ink-3 hover:text-ink",
            )}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

// ---------- skills ----------

export type SkillState = "demonstrated" | "detected" | "described" | "implied" | "listed" | "missing" | "plain";

const DOT: Record<SkillState, string> = {
  demonstrated: "bg-accent",
  detected: "border border-accent bg-[linear-gradient(90deg,var(--accent)_50%,transparent_50%)]",
  described: "bg-chart-2",
  implied: "border border-accent",
  listed: "border border-ink-3",
  missing: "border border-dashed border-brass",
  plain: "bg-ink-3",
};

export const STATE_HELP: Record<SkillState, string> = {
  demonstrated: "Demonstrated: seen working in your code",
  detected: "Detected: listed in your dependencies or config",
  described: "Described: used in a resume experience or project bullet",
  implied: "Implied by a related skill you have",
  listed: "Listed: only in your resume's skills list",
  missing: "You don't show this yet",
  plain: "",
};

const CHIP: Record<SkillState, string> = {
  demonstrated: "border-rule-strong bg-surface text-ink",
  detected: "border-rule bg-surface text-ink",
  described: "border-rule bg-surface text-ink",
  implied: "border-dashed border-rule-strong bg-transparent text-ink-2",
  listed: "border-rule bg-transparent text-ink-2",
  missing: "border-dashed border-brass/50 bg-brass-soft text-ink",
  plain: "border-rule bg-transparent text-ink-2",
};

export function StatusDot({ state, className }: { state: SkillState; className?: string }) {
  return <span aria-hidden className={cx("inline-block size-2 shrink-0 rounded-full", DOT[state], className)} />;
}

export function SkillChip({
  name,
  state = "plain",
  title,
  href,
}: {
  name: string;
  state?: SkillState;
  title?: string;
  href?: string | null;
}) {
  const body = (
    <>
      <StatusDot state={state} />
      {name}
    </>
  );
  const cls = cx(
    "inline-flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-[13px] font-medium whitespace-nowrap",
    CHIP[state],
    href && "transition-transform hover:border-ink",
  );
  const label = title ?? STATE_HELP[state];
  return href ? (
    <a href={href} target="_blank" rel="noreferrer" title={label} className={cls}>
      {body}
    </a>
  ) : (
    <span title={label} className={cls}>
      {body}
    </span>
  );
}

export function Legend({ states = ["demonstrated", "detected", "missing"] }: { states?: SkillState[] }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-3">
      {states.map((s) => (
        <span key={s} className="inline-flex items-center gap-1.5">
          <StatusDot state={s} />
          {s === "missing" ? "Missing" : s[0].toUpperCase() + s.slice(1)}
        </span>
      ))}
    </div>
  );
}

// ---------- scores ----------

export function ScoreNumber({ value, size = "md" }: { value: number; size?: "sm" | "md" | "lg" }) {
  const sizes = { sm: "text-2xl", md: "text-3xl", lg: "text-4xl" };
  return (
    <span className={cx("font-display leading-none tabular text-ink", sizes[size])}>
      {Math.round(value)}
      <span className="ml-0.5 align-top font-sans text-[0.28em] font-medium tracking-wide text-ink-3">/100</span>
    </span>
  );
}

export const PARTS = [
  { key: "skills", label: "Skills", color: "bg-chart-1" },
  { key: "semantic", label: "Role fit", color: "bg-chart-2" },
  { key: "level", label: "Level", color: "bg-chart-3" },
  { key: "freshness", label: "Freshness", color: "bg-chart-4" },
] as const;

/** Stacked bar: each part is its weighted contribution to the 0–100 score. */
export function ScoreBar({
  breakdown,
  showLegend,
  className,
}: {
  breakdown: ScoreBreakdown;
  showLegend?: boolean;
  className?: string;
}) {
  const parts = PARTS.map((p) => ({
    ...p,
    points: 100 * (breakdown.weights[p.key] ?? 0) * breakdown[p.key],
    max: 100 * (breakdown.weights[p.key] ?? 0),
  }));
  return (
    <div className={className}>
      <div className="flex h-1.5 w-full gap-px overflow-hidden rounded-full bg-sunken" role="img" aria-label="Score breakdown">
        {parts.map((p) => (
          <div key={p.key} className={cx("h-full", p.color)} style={{ width: `${p.points}%` }} />
        ))}
      </div>
      {showLegend && (
        <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
          {parts.map((p) => (
            <div key={p.key}>
              <dt className="flex items-center gap-1.5 text-xs text-ink-3">
                <span className={cx("size-2 rounded-full", p.color)} />
                {p.label}
              </dt>
              <dd className="mt-0.5 font-mono text-sm tabular text-ink">
                {p.points.toFixed(1)}
                <span className="text-ink-3"> / {p.max.toFixed(0)}</span>
              </dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}

// ---------- states ----------

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("skeleton", className)} />;
}

export function ErrorNote({ error, action }: { error: unknown; action?: ReactNode }) {
  const message = error instanceof ApiError || error instanceof Error ? error.message : "Something went wrong.";
  return (
    <div role="alert" className="flex items-start gap-3 rounded-lg border border-danger/30 bg-danger-soft p-3.5 text-sm">
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden />
      <div className="flex-1">
        <p className="text-ink">{message}</p>
        {action && <div className="mt-3">{action}</div>}
      </div>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg border border-dashed border-rule-strong px-6 py-12 text-center">
      <p className="text-[15px] font-medium text-ink">{title}</p>
      {children && <div className="mx-auto mt-1.5 max-w-md text-sm text-ink-3">{children}</div>}
    </div>
  );
}

export function PageHeader({ eyebrow, title, children }: { eyebrow: string; title: ReactNode; children?: ReactNode }) {
  return (
    <header className="rise mb-8 border-b border-rule pb-6">
      <p className="eyebrow">{eyebrow}</p>
      <h1 className="mt-2 font-display text-[1.75rem] leading-tight text-ink sm:text-[2rem]">{title}</h1>
      {children && <div className="mt-2 max-w-2xl text-sm leading-relaxed text-ink-2">{children}</div>}
    </header>
  );
}

// ---------- surfaces ----------

const TONES = {
  plain: "bg-surface",
  mint: "bg-surface",
  sun: "bg-surface",
  lilac: "bg-surface",
  coral: "bg-surface",
} as const;

/** Pills keep a hint of their meaning colour; cards stay neutral. */
const PILL_TONES = {
  plain: "border-rule text-ink-2",
  mint: "border-accent/30 bg-accent-soft text-accent",
  sun: "border-brass/30 bg-brass-soft text-brass",
  lilac: "border-coral/30 bg-coral-soft text-ink",
  coral: "border-coral/40 bg-coral-soft text-ink",
} as const;

/** A panel. `tone` is kept for callers; panels stay neutral and pills carry the colour. */
export function Card({
  tone = "plain",
  className,
  children,
  as: As = "div",
}: {
  tone?: keyof typeof TONES;
  className?: string;
  children: ReactNode;
  as?: "div" | "section" | "article" | "li";
}) {
  return <As className={cx("sticker rounded-lg", TONES[tone], className)}>{children}</As>;
}

/** Small label: counts, sources, statuses. */
export function Pill({ children, tone = "plain", className }: { children: ReactNode; tone?: keyof typeof TONES; className?: string }) {
  return (
    <span className={cx("inline-flex h-5 items-center gap-1 rounded border px-1.5 text-[11px] font-medium", PILL_TONES[tone], className)}>
      {children}
    </span>
  );
}
