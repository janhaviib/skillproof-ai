const WORK_MODE: Record<string, string> = { remote: "Remote", hybrid: "Hybrid", onsite: "On-site" };
const LEVEL: Record<string, string> = { intern: "Internship", entry: "Entry level", mid: "Mid level", senior: "Senior" };

export const workMode = (v: string) => WORK_MODE[v] ?? null;
export const level = (v: string) => LEVEL[v] ?? null;

export function ago(iso: string | null): string | null {
  if (!iso) return null;
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
  if (days < 1) return "today";
  if (days === 1) return "yesterday";
  if (days < 30) return `${days}d ago`;
  const months = Math.floor(days / 30);
  return months < 12 ? `${months}mo ago` : `${Math.floor(months / 12)}y ago`;
}

export function place(job: { location: string | null; country: string | null }): string | null {
  return job.location || job.country;
}

/** Location + work mode, without repeating "Remote" when the location already says it. */
export function where(job: { location: string | null; country: string | null; work_mode: string }): string[] {
  const at = place(job);
  const mode = workMode(job.work_mode);
  const out: string[] = [];
  if (at) out.push(at);
  if (mode && !(at && at.toLowerCase().includes(mode.toLowerCase()))) out.push(mode);
  return out;
}

export function lines(start: number, end: number): string {
  return start === end ? `L${start}` : `L${start}–${end}`;
}

export function greeting(now = new Date()): string {
  const h = now.getHours();
  return h < 5 ? "Working late" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

export const plural = (n: number, word: string, many = /[^aeiou]y$/.test(word) ? `${word.slice(0, -1)}ies` : `${word}s`) =>
  `${n.toLocaleString()} ${n === 1 ? word : many}`;
