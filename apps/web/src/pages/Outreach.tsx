import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, Check, Copy, ExternalLink, Mail, ShieldCheck, Trash2, UserRound } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { Button, Card, cx, Empty, ErrorNote, PageHeader, Pill, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { ago } from "../lib/format";
import { updateKit, useKit } from "../lib/kit";
import {
  DAILY_CAP,
  followUpsDue,
  gmailComposeUrl,
  mailtoUrl,
  newId,
  outreachStore,
  sendBlocker,
  sentToday,
  useDoNotContact,
  useOutreach,
  type OutreachItem,
} from "../lib/outreach";
import { resumeApi, type Contact, type Draft, type Review, type SenderIn } from "../lib/resume";
import { useLogin } from "../lib/session";
import { useDebounced } from "../lib/useDebounced";

const SOURCE: Record<string, { label: string; tone: "mint" | "lilac" | "sun" }> = {
  posting: { label: "Published in the job post", tone: "mint" },
  github: { label: "Work address on GitHub", tone: "lilac" },
  pattern: { label: "Guess · unverified", tone: "sun" },
  manual: { label: "Added by you", tone: "lilac" },
};

// ---------- tracker ----------

export function Outreach() {
  const items = useOutreach();
  const dnc = useDoNotContact();
  const now = new Date();
  const due = followUpsDue(items, now);
  const replies = items.filter((i) => i.status === "replied").length;
  const today = sentToday(items, now);

  return (
    <div className="mx-auto max-w-5xl px-5 py-10 sm:px-8">
      <PageHeader eyebrow="Outreach" title={<>Fewer emails. <span className="highlight">Better</span> ones.</>}>
        Write to the right person about a role you fit, show your proof, and send it yourself from your own inbox. Everything here
        stays in this browser.
      </PageHeader>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat label="Sent today" value={`${today}/${DAILY_CAP}`} tone={today >= DAILY_CAP ? "coral" : "plain"} />
        <Stat label="Follow-ups due" value={String(due.length)} tone={due.length ? "sun" : "plain"} />
        <Stat label="Replies" value={String(replies)} tone={replies ? "mint" : "plain"} />
        <Stat label="In your tracker" value={String(items.length)} tone="lilac" />
      </div>

      <section className="mt-10">
        {items.length === 0 ? (
          <Empty title="Nothing here yet">
            Open a job from{" "}
            <Link to="/app/matches" className="font-semibold text-ink underline underline-offset-4">
              Matches
            </Link>{" "}
            or{" "}
            <Link to="/app/resume" className="font-semibold text-ink underline underline-offset-4">
              Resume
            </Link>{" "}
            and press <b>Reach out</b>.
          </Empty>
        ) : (
          <ul className="space-y-4">
            {items.map((item) => (
              <TrackerRow key={item.id} item={item} all={items} dnc={dnc} followUpDue={due.some((d) => d.id === item.id)} />
            ))}
          </ul>
        )}
      </section>

      <div className="mt-12 grid gap-5 md:grid-cols-2">
        <Rules />
        <DoNotContact list={dnc} />
      </div>
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone: "plain" | "mint" | "sun" | "lilac" | "coral" }) {
  return (
    <Card tone={tone} className="p-4">
      <p className="eyebrow">{label}</p>
      <p className="mt-1 font-display text-4xl leading-none text-ink tabular">{value}</p>
    </Card>
  );
}

const STATUS_TONE = { draft: "plain", sent: "lilac", replied: "mint", closed: "plain" } as const;

function followUpBody(item: OutreachItem): string {
  const first = item.contact.name?.split(" ")[0] ?? "there";
  return `Hi ${first},\n\nFollowing up once on my note about the ${item.jobTitle} role at ${item.company}. If someone else is better to ask, a name would help a lot.\n\nThanks,\n${item.body.trim().split("\n").at(-1) ?? ""}`;
}

function TrackerRow({ item, all, dnc, followUpDue }: { item: OutreachItem; all: OutreachItem[]; dnc: string[]; followUpDue: boolean }) {
  const blocker = item.status === "draft" ? sendBlocker(item, all, dnc, new Date()) : null;
  const subject = followUpDue ? `Re: ${item.subject}` : item.subject;
  const body = followUpDue ? followUpBody(item) : item.body;
  return (
    <li className="sticker rounded-3xl bg-surface p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Pill tone={STATUS_TONE[item.status]}>{item.status}</Pill>
            {followUpDue && <Pill tone="sun">follow-up due</Pill>}
            <span className="text-xs text-ink-3">
              {item.sentAt ? `sent ${ago(item.sentAt)}` : `drafted ${ago(item.createdAt)}`}
            </span>
          </div>
          <p className="mt-2 truncate font-semibold text-ink">
            {item.jobTitle} <span className="font-normal text-ink-3">at {item.company}</span>
          </p>
          <p className="mt-0.5 truncate text-sm text-ink-2">
            To {item.contact.name ? `${item.contact.name} · ` : ""}
            <span className="font-mono text-[13px]">{item.contact.email}</span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {(item.status === "draft" || followUpDue) &&
            (blocker ? (
              <span className="max-w-xs text-xs text-danger">{blocker}</span>
            ) : (
              <a
                href={gmailComposeUrl(item.contact.email, subject, body)}
                target="_blank"
                rel="noreferrer"
                className="sticker-sm pressable inline-flex h-9 items-center gap-1.5 rounded-full bg-coral px-4 text-sm font-semibold text-[#17121f]"
              >
                <Mail className="size-4" /> {followUpDue ? "Follow up in Gmail" : "Open in Gmail"}
              </a>
            ))}
          {item.status === "draft" && !blocker && (
            <Button variant="secondary" className="h-9 px-4" onClick={() => outreachStore.update(item.id, { status: "sent", sentAt: new Date().toISOString() })}>
              <Check className="size-4" /> Mark sent
            </Button>
          )}
          {followUpDue && (
            <Button variant="secondary" className="h-9 px-4" onClick={() => outreachStore.update(item.id, { followedUpAt: new Date().toISOString() })}>
              Followed up
            </Button>
          )}
          {item.status === "sent" && (
            <Button variant="secondary" className="h-9 px-4" onClick={() => outreachStore.update(item.id, { status: "replied" })}>
              Got a reply
            </Button>
          )}
          {item.status !== "closed" && item.status !== "draft" && (
            <Button variant="ghost" className="h-9 px-3" onClick={() => outreachStore.update(item.id, { status: "closed" })}>
              Close
            </Button>
          )}
          <button
            onClick={() => outreachStore.remove(item.id)}
            className="grid size-9 place-items-center rounded-full text-ink-3 hover:bg-sunken hover:text-danger"
            aria-label="Delete"
          >
            <Trash2 className="size-4" />
          </button>
        </div>
      </div>
      <details className="mt-3">
        <summary className="cursor-pointer text-xs font-semibold text-ink-3 hover:text-ink">Show email</summary>
        <div className="mt-2 rounded-2xl bg-sunken p-4 text-sm whitespace-pre-line text-ink-2">
          <p className="font-semibold text-ink">{item.subject}</p>
          <p className="mt-2">{item.body}</p>
        </div>
      </details>
    </li>
  );
}

function Rules() {
  return (
    <Card tone="mint" className="p-6">
      <p className="flex items-center gap-2 font-display text-2xl text-ink">
        <ShieldCheck className="size-6" /> The rules
      </p>
      <ul className="mt-3 space-y-2 text-sm text-ink-2">
        <li>• At most {DAILY_CAP} emails a day. Volume gets you filtered as spam; fit gets replies.</li>
        <li>• One person per company per role, and one follow-up after 5 working days. Then stop.</li>
        <li>• Only roles you match, with proof in the email. The draft cites your code or resume, never invented links.</li>
        <li>• You send from your own inbox, so every email is yours. Nothing is sent by SkillProof.</li>
      </ul>
    </Card>
  );
}

function DoNotContact({ list }: { list: string[] }) {
  const [text, setText] = useState(list.join("\n"));
  useEffect(() => setText(list.join("\n")), [list]);
  return (
    <Card className="p-6">
      <p className="font-display text-2xl text-ink">Do not contact</p>
      <p className="mt-1 text-sm text-ink-2">Addresses or whole domains, one per line. Anyone who asks not to be contacted goes here.</p>
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={4}
        aria-label="Do-not-contact list"
        placeholder={"someone@company.com\ncompany.com"}
        className="mt-3 w-full rounded-2xl border-2 border-rule-strong bg-paper p-3 font-mono text-[13px] text-ink outline-none"
      />
      <Button variant="secondary" className="mt-3 h-9" onClick={() => outreachStore.setDoNotContact(text.split(/\s+/))}>
        Save list
      </Button>
    </Card>
  );
}

// ---------- composer ----------

export function OutreachNew() {
  const [params] = useSearchParams();
  const jobId = params.get("job") ?? "";
  const job = useQuery({ queryKey: ["job", jobId], queryFn: () => api.job(jobId), enabled: !!jobId });
  const [contact, setContact] = useState<Contact | null>(null);

  if (!jobId) return <Navigate404 />;
  return (
    <div className="mx-auto max-w-5xl px-5 py-10 sm:px-8">
      <Link to="/app/outreach" className="inline-flex items-center gap-1.5 text-sm font-semibold text-ink-2 hover:text-ink">
        <ArrowLeft className="size-4" /> Outreach
      </Link>
      <div className="mt-4">
        {job.isPending && <Skeleton className="h-16 w-2/3" />}
        {job.error && <ErrorNote error={job.error} />}
        {job.data && (
          <PageHeader eyebrow={`Reach out · ${job.data.company_name}`} title={job.data.title}>
            Pick who to write to, then edit the draft until every check is green.
          </PageHeader>
        )}
      </div>
      <div className="grid gap-6 lg:grid-cols-[1fr_1.25fr]">
        <ContactPicker jobId={jobId} selected={contact} onSelect={setContact} />
        {job.data && (
          <Composer jobId={jobId} jobTitle={job.data.title} company={job.data.company_name} contact={contact} />
        )}
      </div>
    </div>
  );
}

function Navigate404() {
  return (
    <div className="mx-auto max-w-xl px-6 py-24">
      <Empty title="Pick a job first">
        Open any job and press <b>Reach out</b>.
      </Empty>
    </div>
  );
}

function ContactPicker({ jobId, selected, onSelect }: { jobId: string; selected: Contact | null; onSelect: (c: Contact) => void }) {
  const [first, setFirst] = useState("");
  const [last, setLast] = useState("");
  const [domain, setDomain] = useState("");
  const [manual, setManual] = useState("");
  const [person, setPerson] = useState<{ first_name: string; last_name: string } | null>(null);
  const contacts = useQuery({
    queryKey: ["contacts", jobId, person, domain && person ? domain : ""],
    queryFn: () => resumeApi.contacts(jobId, person, person ? domain : undefined),
  });
  const list = contacts.data?.contacts ?? [];

  return (
    <Card className="p-6">
      <p className="flex items-center gap-2 font-display text-2xl text-ink">
        <UserRound className="size-6" /> Who to write to
      </p>
      {contacts.isPending && <Skeleton className="mt-4 h-24" />}
      {contacts.error && (
        <div className="mt-4">
          <ErrorNote error={contacts.error} />
        </div>
      )}
      {contacts.data && (
        <>
          <p className="mt-2 text-xs leading-relaxed text-ink-3">{contacts.data.notice}</p>
          {list.length === 0 ? (
            <p className="mt-4 rounded-2xl bg-sunken px-4 py-3 text-sm text-ink-2">
              No public address for {contacts.data.company} yet. Add a name below (we'll suggest address formats) or type one you
              found yourself.
            </p>
          ) : (
            <ul className="mt-4 space-y-2" role="radiogroup" aria-label="Contacts">
              {list.map((c) => {
                const active = selected?.email === c.email;
                return (
                  <li key={c.email}>
                    <button
                      role="radio"
                      aria-checked={active}
                      onClick={() => onSelect(c)}
                      className={cx(
                        "w-full rounded-2xl border-2 p-3 text-left transition-all",
                        active ? "sticker-sm border-rule-strong bg-lilac-soft" : "border-rule hover:border-rule-strong",
                      )}
                    >
                      <span className="flex flex-wrap items-center gap-2">
                        {c.source === "github" && !c.verified ? (
                          <Pill tone="sun">GitHub member · address guessed</Pill>
                        ) : (
                          <Pill tone={SOURCE[c.source]?.tone ?? "plain"}>{SOURCE[c.source]?.label ?? c.source}</Pill>
                        )}
                        {c.role !== "unknown" && <span className="text-xs text-ink-3">{c.role}</span>}
                      </span>
                      <span className="mt-1.5 block text-sm font-semibold text-ink">{c.name ?? c.email}</span>
                      <span className="block font-mono text-[12px] text-ink-2">{c.email}</span>
                      {c.source_url && (
                        <a href={c.source_url} target="_blank" rel="noreferrer" className="mt-1 inline-flex items-center gap-1 text-xs text-ink-3 underline">
                          source <ExternalLink className="size-3" />
                        </a>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}

      <form
        className="mt-5 space-y-2 border-t-2 border-rule pt-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (first.trim()) setPerson({ first_name: first.trim(), last_name: last.trim() });
        }}
      >
        <p className="text-sm font-semibold text-ink">Know a name? (from the company's team page or a talk)</p>
        <div className="grid grid-cols-2 gap-2">
          <Input label="First name" value={first} onChange={setFirst} />
          <Input label="Last name" value={last} onChange={setLast} />
        </div>
        <Input label={`Domain${contacts.data?.domains[0] ? ` (default ${contacts.data.domains[0]})` : ""}`} value={domain} onChange={setDomain} />
        <Button type="submit" variant="secondary" className="h-9" disabled={!first.trim()}>
          Suggest addresses
        </Button>
      </form>
      <form
        className="mt-4 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (/^\S+@\S+\.\S+$/.test(manual))
            onSelect({ name: null, email: manual.trim(), role: "unknown", source: "manual", source_url: null, verified: false, note: "" });
        }}
      >
        <Input label="Or an address you found" value={manual} onChange={setManual} />
        <Button type="submit" variant="secondary" className="h-9 self-end">
          Use
        </Button>
      </form>
    </Card>
  );
}

function Input({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <label className="block flex-1">
      <span className="text-xs font-semibold text-ink-3">{label}</span>
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1 h-10 w-full rounded-full border-2 border-rule-strong bg-paper px-4 text-sm text-ink outline-none"
      />
    </label>
  );
}

function Composer({ jobId, jobTitle, company, contact }: { jobId: string; jobTitle: string; company: string; contact: Contact | null }) {
  const login = useLogin();
  const kit = useKit();
  const navigate = useNavigate();
  const items = useOutreach();
  const dnc = useDoNotContact();
  const [name, setName] = useState(kit.name);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [copied, setCopied] = useState(false);

  const sender: SenderIn | null = useMemo(() => {
    if (!name.trim() || (!login && !kit.resume)) return null;
    return { name: name.trim(), github_login: login, resume: kit.resume };
  }, [name, login, kit.resume]);
  const contactIn = { name: contact?.name ?? null, role: contact?.role ?? "unknown" };

  const write = useMutation({
    mutationFn: () => resumeApi.draft(jobId, contactIn, sender!),
    onSuccess: (d) => {
      setDraft(d);
      setSubject(d.subject);
      setBody(d.body);
      updateKit({ name: name.trim() });
    },
  });

  const s = useDebounced(subject, 500);
  const b = useDebounced(body, 500);
  const edited = !!draft && (s !== draft.subject || b !== draft.body);
  const review = useQuery({
    queryKey: ["review", jobId, s, b, contactIn.role, !!sender],
    queryFn: () => resumeApi.review(jobId, s, b, contactIn, sender),
    enabled: edited,
  });
  const current: Review | null = edited ? (review.data ?? null) : draft;

  const item: OutreachItem | null = contact
    ? {
        id: newId(),
        jobId,
        jobTitle,
        company,
        contact: { name: contact.name, email: contact.email, role: contact.role, source: contact.source },
        subject,
        body,
        status: "draft",
        createdAt: new Date().toISOString(),
      }
    : null;
  const blocker = item ? sendBlocker(item, items, dnc, new Date()) : "Pick who to write to first.";
  const ready = current?.decision.choice === "send" && !blocker;
  const save = () => {
    if (item) outreachStore.upsert(item);
  };

  return (
    <Card tone="plain" className="p-6">
      <p className="font-display text-2xl text-ink">Your email</p>
      {!login && !kit.resume && (
        <p className="mt-3 rounded-2xl bg-brass-soft px-4 py-3 text-sm text-ink">
          A good email shows proof. <Link to="/app/resume" className="font-semibold underline">Upload a resume</Link> or{" "}
          <Link to="/app" className="font-semibold underline">link GitHub</Link> first.
        </p>
      )}
      <div className="mt-4 flex flex-wrap items-end gap-2">
        <Input label="Your name (as you sign emails)" value={name} onChange={setName} />
        <Button busy={write.isPending} disabled={!sender} onClick={() => write.mutate()}>
          {draft ? "Write again" : "Write a draft"}
        </Button>
      </div>
      <p className="mt-2 text-xs text-ink-3">
        Proof from {[login && `GitHub (${login})`, kit.resume && "your resume"].filter(Boolean).join(" and ") || "nothing yet"}.
      </p>
      {write.error && (
        <div className="mt-4">
          <ErrorNote error={write.error} />
        </div>
      )}

      {draft && (
        <div className="mt-6 space-y-3">
          <label className="block">
            <span className="text-xs font-semibold text-ink-3">Subject</span>
            <input
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              className="mt-1 h-11 w-full rounded-2xl border-2 border-rule-strong bg-paper px-4 text-sm font-semibold text-ink outline-none"
            />
          </label>
          <label className="block">
            <span className="text-xs font-semibold text-ink-3">
              Body · {body.split(/\s+/).filter(Boolean).length} words · {draft.source === "llm" ? "written by the model, checked by code" : "template"}
            </span>
            <textarea
              value={body}
              onChange={(e) => setBody(e.target.value)}
              rows={12}
              className="mt-1 w-full rounded-2xl border-2 border-rule-strong bg-paper p-4 text-[14px] leading-relaxed text-ink outline-none"
            />
          </label>

          {current && <Verdict review={current} pending={edited && review.isFetching} />}

          <div className="flex flex-wrap items-center gap-2 pt-2">
            {contact && !blocker ? (
              <a
                href={ready ? gmailComposeUrl(contact.email, subject, body) : undefined}
                role="link"
                target="_blank"
                rel="noreferrer"
                aria-disabled={!ready}
                onClick={(e) => (ready ? save() : e.preventDefault())}
                className={cx(
                  "sticker-sm inline-flex h-11 items-center gap-2 rounded-full px-5 text-sm font-semibold text-[#17121f]",
                  ready ? "pressable bg-coral" : "cursor-not-allowed bg-sunken text-ink-3",
                )}
              >
                <Mail className="size-4" /> Open in Gmail
              </a>
            ) : null}
            {contact && !blocker && ready && (
              <a href={mailtoUrl(contact.email, subject, body)} onClick={save} className="text-sm font-semibold text-ink underline underline-offset-4">
                other mail app
              </a>
            )}
            <Button
              variant="secondary"
              onClick={async () => {
                await navigator.clipboard?.writeText(`${subject}\n\n${body}`);
                setCopied(true);
                setTimeout(() => setCopied(false), 1500);
              }}
            >
              <Copy className="size-4" /> {copied ? "Copied" : "Copy"}
            </Button>
            <Button
              variant="ghost"
              disabled={!item}
              onClick={() => {
                save();
                navigate("/app/outreach");
              }}
            >
              Save to tracker
            </Button>
          </div>
          {blocker && <p className="text-sm text-danger">{blocker}</p>}
          {!ready && !blocker && current && (
            <p className="text-sm text-ink-3">Fix the red checks and the send button unlocks.</p>
          )}
        </div>
      )}
    </Card>
  );
}

const CHOICE_LABEL: Record<string, string> = { send: "Send", revise: "Revise", dont_send: "Don't send" };
const CHOICE_COLOR: Record<string, string> = { send: "bg-mint", revise: "bg-sun", dont_send: "bg-coral" };

function Verdict({ review, pending }: { review: Review; pending: boolean }) {
  const { decision, checks } = review;
  return (
    <div className={cx("rounded-2xl border-2 border-rule-strong bg-sunken p-4 transition-opacity", pending && "opacity-60")}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-semibold text-ink">
          Verdict: <span className="font-display text-lg">{CHOICE_LABEL[decision.choice] ?? decision.choice}</span>
        </p>
        <span className="text-[11px] text-ink-3">
          judge: {decision.source} · sends only above {Math.round(decision.threshold * 100)}% and with every check passing
        </span>
      </div>
      <div className="mt-3 space-y-1.5" aria-label="Decision probabilities">
        {Object.entries(decision.probabilities).map(([choice, p]) => (
          <div key={choice} className="grid grid-cols-[6rem_1fr_3rem] items-center gap-2 text-xs">
            <span className="font-semibold text-ink-2">{CHOICE_LABEL[choice] ?? choice}</span>
            <span className="h-2.5 overflow-hidden rounded-full border-[1.5px] border-rule-strong bg-surface">
              <span className={cx("block h-full", CHOICE_COLOR[choice])} style={{ width: `${Math.round(p * 100)}%` }} />
            </span>
            <span className="text-right font-mono text-ink-2 tabular">{Math.round(p * 100)}%</span>
          </div>
        ))}
      </div>
      <ul className="mt-4 grid gap-1.5 sm:grid-cols-2">
        {checks.map((c) => (
          <li key={c.id} className="flex items-start gap-2 text-xs" title={c.detail}>
            <span className={cx("mt-0.5 size-3 shrink-0 rounded-full border-[1.5px] border-rule-strong", c.ok ? "bg-mint" : "bg-coral")} />
            <span>
              <span className="font-semibold text-ink">{c.label}</span>
              {!c.ok && <span className="text-ink-2"> · {c.detail}</span>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
