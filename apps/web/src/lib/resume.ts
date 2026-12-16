// Resume and outreach endpoints. Types are generated from the API's OpenAPI schema.
import type { Schema } from "@skillproof/api-types";
import { ApiError, type Level, type MatchResponse, type WorkMode } from "./api";

export type ResumeAnalysis = Schema<"ResumeAnalysis">;
export type ResumeSkill = Schema<"ResumeSkillOut">;
export type ResumeCheck = Schema<"CheckOut">;
export type ResumeFit = Schema<"ResumeFitResponse">;
export type Suggestion = Schema<"SuggestionOut">;
export type ContactsResponse = Schema<"ContactsResponse">;
export type Contact = Schema<"ContactOut">;
export type Draft = Schema<"DraftResponse">;
export type Review = Schema<"ReviewResponse">;
export type SenderIn = Schema<"SenderIn">;
export type ContactIn = Schema<"ContactIn">;

const BASE = `${import.meta.env.VITE_API_URL ?? ""}/api/v1`;

async function send<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, init);
  } catch {
    throw new ApiError(0, "Can't reach the server. Is the API running?");
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = body?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail) && detail[0]?.msg
          ? String(detail[0].msg).replace(/^Value error, /, "")
          : `Request failed (${response.status})`;
    throw new ApiError(response.status, message);
  }
  return body as T;
}

const json = <T>(path: string, payload: unknown) =>
  send<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });

export const resumeApi = {
  analyze(file: File) {
    const form = new FormData();
    form.append("file", file);
    return send<ResumeAnalysis>("/resume/analyze", { method: "POST", body: form });
  },
  matches: (resume: ResumeAnalysis, f: { level: Level; work_mode?: WorkMode; query?: string; github_login?: string | null }) =>
    json<MatchResponse>("/resume/matches", {
      resume,
      level: f.level,
      work_mode: f.work_mode ? [f.work_mode] : undefined,
      query: f.query || undefined,
      github_login: f.github_login || undefined,
      limit: 20,
    }),
  fit: (resume: ResumeAnalysis, jobId: string) => json<ResumeFit>("/resume/fit", { resume, job_id: jobId }),

  contacts: (jobId: string, person?: { first_name: string; last_name: string } | null, domain?: string) =>
    json<ContactsResponse>("/outreach/contacts", {
      job_id: jobId,
      person: person?.first_name ? person : undefined,
      domain: domain || undefined,
    }),
  draft: (jobId: string, contact: ContactIn, sender: SenderIn) =>
    json<Draft>("/outreach/draft", { job_id: jobId, contact, sender }),
  review: (jobId: string, subject: string, body: string, contact: ContactIn, sender: SenderIn | null) =>
    json<Review>("/outreach/review", { job_id: jobId, subject, body, contact, sender: sender ?? undefined }),
};
