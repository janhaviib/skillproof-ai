// The outreach tracker lives in this browser (localStorage): who you wrote to, about which
// job, and when. Nothing about your contacts is stored on the server. The rules below are
// the product's guard rails: a daily limit, a do-not-contact list, one email per person per
// job, and at most one follow-up.
import { useSyncExternalStore } from "react";

export const DAILY_CAP = 15;
export const FOLLOW_UP_AFTER_BUSINESS_DAYS = 5;

export type OutreachStatus = "draft" | "sent" | "replied" | "closed";

export interface OutreachContact {
  name: string | null;
  email: string;
  role: string;
  source: string;
}

export interface OutreachItem {
  id: string;
  jobId: string;
  jobTitle: string;
  company: string;
  contact: OutreachContact;
  subject: string;
  body: string;
  status: OutreachStatus;
  createdAt: string;
  sentAt?: string;
  followedUpAt?: string;
}

// ---------- pure rules (unit tested) ----------

export function gmailComposeUrl(to: string, subject: string, body: string): string {
  const params = new URLSearchParams({ view: "cm", fs: "1", to, su: subject, body });
  return `https://mail.google.com/mail/?${params.toString()}`;
}

export function mailtoUrl(to: string, subject: string, body: string): string {
  return `mailto:${to}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}

const sameDay = (a: Date, b: Date) =>
  a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

export function sentToday(items: OutreachItem[], now: Date): number {
  return items.filter((i) => i.sentAt && sameDay(new Date(i.sentAt), now)).length;
}

export function blocked(email: string, doNotContact: string[]): boolean {
  const address = email.trim().toLowerCase();
  const domain = address.split("@")[1] ?? "";
  return doNotContact.some((entry) => {
    const e = entry.trim().toLowerCase();
    return e.includes("@") ? e === address : e === domain;
  });
}

/** Why this email can't be sent now, or null if it can. */
export function sendBlocker(item: OutreachItem, all: OutreachItem[], doNotContact: string[], now: Date): string | null {
  if (blocked(item.contact.email, doNotContact)) return "This address is on your do-not-contact list.";
  const twice = all.some(
    (o) => o.id !== item.id && o.sentAt && o.jobId === item.jobId && o.contact.email.toLowerCase() === item.contact.email.toLowerCase(),
  );
  if (twice) return "You already wrote to this person about this job. Wait for a reply, or follow up once.";
  if (sentToday(all, now) >= DAILY_CAP)
    return `You've reached your daily limit of ${DAILY_CAP} emails. Fewer, better emails get more replies; continue tomorrow.`;
  return null;
}

export function addBusinessDays(from: Date, days: number): Date {
  const d = new Date(from);
  let left = days;
  while (left > 0) {
    d.setDate(d.getDate() + 1);
    const day = d.getDay();
    if (day !== 0 && day !== 6) left -= 1;
  }
  return d;
}

export function followUpsDue(items: OutreachItem[], now: Date): OutreachItem[] {
  return items.filter(
    (i) =>
      i.status === "sent" &&
      i.sentAt &&
      !i.followedUpAt &&
      addBusinessDays(new Date(i.sentAt), FOLLOW_UP_AFTER_BUSINESS_DAYS) <= now,
  );
}

// ---------- storage ----------

const ITEMS = "sp-outreach";
const DNC = "sp-do-not-contact";
const listeners = new Set<() => void>();
let cache: { raw: string | null; items: OutreachItem[] } = { raw: null, items: [] };
let dncCache: { raw: string | null; list: string[] } = { raw: null, list: [] };

function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

function readItems(): OutreachItem[] {
  const raw = localStorage.getItem(ITEMS);
  if (raw !== cache.raw) {
    try {
      cache = { raw, items: raw ? (JSON.parse(raw) as OutreachItem[]) : [] };
    } catch {
      cache = { raw, items: [] };
    }
  }
  return cache.items;
}

function readDnc(): string[] {
  const raw = localStorage.getItem(DNC);
  if (raw !== dncCache.raw) {
    try {
      dncCache = { raw, list: raw ? (JSON.parse(raw) as string[]) : [] };
    } catch {
      dncCache = { raw, list: [] };
    }
  }
  return dncCache.list;
}

function writeItems(items: OutreachItem[]) {
  localStorage.setItem(ITEMS, JSON.stringify(items));
  listeners.forEach((l) => l());
}

export const outreachStore = {
  all: readItems,
  doNotContact: readDnc,
  upsert(item: OutreachItem) {
    const items = readItems().filter((i) => i.id !== item.id);
    writeItems([item, ...items]);
  },
  update(id: string, patch: Partial<OutreachItem>) {
    writeItems(readItems().map((i) => (i.id === id ? { ...i, ...patch } : i)));
  },
  remove(id: string) {
    writeItems(readItems().filter((i) => i.id !== id));
  },
  setDoNotContact(list: string[]) {
    localStorage.setItem(DNC, JSON.stringify([...new Set(list.map((e) => e.trim().toLowerCase()).filter(Boolean))]));
    listeners.forEach((l) => l());
  },
};

export function useOutreach(): OutreachItem[] {
  return useSyncExternalStore(subscribe, readItems, () => []);
}

export function useDoNotContact(): string[] {
  return useSyncExternalStore(subscribe, readDnc, () => []);
}

export function newId(): string {
  return crypto.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}
