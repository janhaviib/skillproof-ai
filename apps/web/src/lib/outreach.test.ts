import { describe, expect, it } from "vitest";
import {
  addBusinessDays,
  blocked,
  DAILY_CAP,
  followUpsDue,
  gmailComposeUrl,
  mailtoUrl,
  sentToday,
  sendBlocker,
  type OutreachItem,
} from "./outreach";

const base: OutreachItem = {
  id: "1",
  jobId: "j1",
  jobTitle: "Backend Engineer Intern",
  company: "Acme",
  contact: { name: "Ada", email: "ada@acme.com", role: "leadership", source: "github" },
  subject: "Hi",
  body: "Body",
  status: "draft",
  createdAt: "2026-12-14T10:00:00.000Z",
};

const at = (iso: string) => new Date(iso);

describe("compose links", () => {
  it("encodes recipient, subject and body for Gmail and mailto", () => {
    const g = new URL(gmailComposeUrl("ada@acme.com", "Intern & you?", "Line 1\nLine 2"));
    expect(g.hostname).toBe("mail.google.com");
    expect(g.searchParams.get("to")).toBe("ada@acme.com");
    expect(g.searchParams.get("su")).toBe("Intern & you?");
    expect(g.searchParams.get("body")).toBe("Line 1\nLine 2");
    expect(mailtoUrl("ada@acme.com", "A b", "c\nd")).toBe("mailto:ada@acme.com?subject=A%20b&body=c%0Ad");
  });
});

describe("daily cap", () => {
  it("counts only emails marked sent today (local day)", () => {
    const now = at("2026-12-16T15:00:00");
    const items: OutreachItem[] = [
      { ...base, id: "a", status: "sent", sentAt: at("2026-12-16T09:00:00").toISOString() },
      { ...base, id: "b", status: "replied", sentAt: at("2026-12-16T10:00:00").toISOString() },
      { ...base, id: "c", status: "sent", sentAt: at("2026-12-15T23:00:00").toISOString() },
      { ...base, id: "d", status: "draft" },
    ];
    expect(sentToday(items, now)).toBe(2);
  });

  it("blocks sending past the cap, to a do-not-contact address, or twice to one person for one job", () => {
    const now = at("2026-12-16T15:00:00");
    const sent = Array.from({ length: DAILY_CAP }, (_, i) => ({
      ...base,
      id: `s${i}`,
      contact: { ...base.contact, email: `p${i}@x.com` },
      status: "sent" as const,
      sentAt: now.toISOString(),
    }));
    expect(sendBlocker(base, sent, [], now)).toMatch(/daily limit/i);
    expect(sendBlocker(base, [], ["acme.com"], now)).toMatch(/do-not-contact/i);
    const already = [{ ...base, id: "x", status: "sent" as const, sentAt: now.toISOString() }];
    expect(sendBlocker(base, already, [], now)).toMatch(/already/i);
    expect(sendBlocker(base, [], [], now)).toBeNull();
  });

  it("matches do-not-contact entries by full address or domain", () => {
    expect(blocked("ada@acme.com", ["ada@acme.com"])).toBe(true);
    expect(blocked("ada@acme.com", ["ACME.com"])).toBe(true);
    expect(blocked("ada@acme.com", ["notacme.com", "bob@acme.com"])).toBe(false);
  });
});

describe("follow-ups", () => {
  it("adds business days, skipping weekends", () => {
    // Friday + 1 business day = Monday
    expect(addBusinessDays(at("2026-12-18T10:00:00"), 1).getDay()).toBe(1);
    expect(addBusinessDays(at("2026-12-14T10:00:00"), 5).getDate()).toBe(21);
  });

  it("suggests one follow-up after 5 business days without a reply, never a second", () => {
    const sent = { ...base, status: "sent" as const, sentAt: at("2026-12-07T10:00:00").toISOString() };
    const now = at("2026-12-16T10:00:00");
    expect(followUpsDue([sent], now).map((i) => i.id)).toEqual(["1"]);
    expect(followUpsDue([{ ...sent, followedUpAt: now.toISOString() }], now)).toEqual([]);
    expect(followUpsDue([{ ...sent, status: "replied" }], now)).toEqual([]);
    const recent = { ...sent, sentAt: at("2026-12-15T10:00:00").toISOString() };
    expect(followUpsDue([recent], now)).toEqual([]);
  });
});
