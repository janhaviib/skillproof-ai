import { AlertTriangle, ArrowUpRight, Loader2 } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { ApiError, type ScoreBreakdown } from "../lib/api";

export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

// ---------- buttons ----------

type Variant = "primary" | "secondary" | "ghost";

const VARIANTS: Record<Variant, string> = {
  primary: "sticker-sm pressable bg-coral text-[#17121f] font-semibold",
  secondary: "sticker-sm pressable bg-surface text-ink font-semibold",
  ghost: "text-ink-2 hover:bg-sunken hover:text-ink rounded-full",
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
        "inline-flex h-11 items-center justify-center gap-2 rounded-full px-5 text-sm font-medium transition-colors duration-150 disabled:opacity-50",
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
      <ArrowUpRight className="size-3.5 opacity-60 transition-transform group-hover:-translate-y-px group-hover:translate-x-px" aria-hidden />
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
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-full border-2 border-rule-strong bg-surface p-0.5">
      {options.map((o) => {
        const active = o.value === value;
        return (
          <button
            key={o.value}
            role="radio"
            aria-checked={active}
            onClick={() => onChange(o.value)}
            className={cx(
              "rounded-full font-semibold transition-all duration-150",
              size === "sm" ? "h-7 px-3 text-xs" : "h-8 px-3.5 text-[13px]",
              active ? "bg-ink text-paper" : "text-ink-2 hover:bg-sunken hover:text-ink",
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
  demonstrated: "bg-accent ring-2 ring-accent/25",
  detected: "border-[1.5px] border-accent bg-[linear-gradient(90deg,var(--accent)_50%,transparent_50%)]",
  described: "bg-[#6b55d9] dark:bg-lilac",
  implied: "border-[1.5px] border-accent",
  listed: "border-[1.5px] border-ink-3",
  missing: "border-[1.5px] border-dashed border-brass",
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
  demonstrated: "border-ink/80 bg-accent-soft text-ink",
  detected: "border-ink/30 bg-surface text-ink",
  described: "border-ink/30 bg-lilac-soft text-ink",
  implied: "border-dashed border-ink/30 bg-surface text-ink-2",
  listed: "border-ink/20 bg-surface text-ink-2",
  missing: "border-dashed border-brass/60 bg-brass-soft/70 text-ink",
  plain: "border-ink/20 bg-surface text-ink-2",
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
    "inline-flex h-7 items-center gap-1.5 rounded-full border-[1.5px] px-2.5 text-[13px] font-medium whitespace-nowrap",
    CHIP[state],
    href && "transition-transform hover:-translate-y-0.5 hover:border-ink",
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
  const sizes = { sm: "text-3xl", md: "text-[2.6rem]", lg: "text-8xl" };
  return (
    <span className={cx("font-display leading-none tabular text-ink", sizes[size])}>
      {Math.round(value)}
      <span className="ml-0.5 align-top font-sans text-[0.28em] font-medium tracking-wide text-ink-3">/100</span>
    </span>
  );
}

export const PARTS = [
  { key: "skills", label: "Skills", color: "bg-mint" },
  { key: "semantic", label: "Role fit", color: "bg-lilac" },
  { key: "level", label: "Level", color: "bg-sun" },
  { key: "freshness", label: "Freshness", color: "bg-sky" },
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
      <div
        className="flex h-3 w-full overflow-hidden rounded-full border-[1.5px] border-rule-strong bg-sunken"
        role="img"
        aria-label="Score breakdown"
      >
        {parts.map((p) => (
          <div key={p.key} className={cx("h-full border-r-[1.5px] border-rule-strong last:border-r-0", p.color)} style={{ width: `${p.points}%` }} />
        ))}
      </div>
      {showLegend && (
        <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
          {parts.map((p) => (
            <div key={p.key}>
              <dt className="flex items-center gap-1.5 text-xs text-ink-3">
                <span className={cx("size-2.5 rounded-full border border-rule-strong", p.color)} />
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
    <div role="alert" className="sticker-sm flex items-start gap-3 rounded-2xl bg-coral-soft p-4 text-sm">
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
    <div className="rounded-3xl border-2 border-dashed border-ink/25 px-6 py-14 text-center">
      <p className="font-display text-2xl text-ink">{title}</p>
      {children && <div className="mx-auto mt-2 max-w-md text-sm text-ink-3">{children}</div>}
    </div>
  );
}

export function PageHeader({ eyebrow, title, children }: { eyebrow: string; title: ReactNode; children?: ReactNode }) {
  return (
    <header className="rise mb-8">
      <p className="eyebrow">{eyebrow}</p>
      <h1 className="mt-2 font-display text-[2.6rem] leading-[1] text-ink sm:text-[3.4rem]">{title}</h1>
      {children && <div className="mt-3 max-w-2xl text-[15px] leading-relaxed text-ink-2">{children}</div>}
    </header>
  );
}

// ---------- surfaces ----------

const TONES = {
  plain: "bg-surface",
  mint: "bg-accent-soft",
  sun: "bg-brass-soft",
  lilac: "bg-lilac-soft",
  coral: "bg-coral-soft",
} as const;

/** A sticker card. `tone` tints it with one of the four meaning colors. */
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
  return <As className={cx("sticker rounded-3xl", TONES[tone], className)}>{children}</As>;
}

/** Small rounded label: counts, sources, statuses. */
export function Pill({ children, tone = "plain", className }: { children: ReactNode; tone?: keyof typeof TONES; className?: string }) {
  return (
    <span
      className={cx(
        "inline-flex h-6 items-center gap-1 rounded-full border-[1.5px] border-ink/70 px-2 text-[11px] font-semibold tracking-wide text-ink",
        TONES[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}
