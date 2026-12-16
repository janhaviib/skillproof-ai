// Typed client for the SkillProof API. Older types below mirror apps/api/app/schemas/*.py by
// hand; newer ones come from @skillproof/api-types, generated from the OpenAPI schema.

const BASE = `${import.meta.env.VITE_API_URL ?? ""}/api/v1`;

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

function messageFrom(body: unknown, status: number): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg).replace(/^Value error, /, "");
  }
  if (status === 0) return "Can't reach the server. Is the API running?";
  return status >= 500 ? "Something went wrong on the server. Try again in a moment." : `Request failed (${status})`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new ApiError(0, messageFrom(null, 0));
  }
  if (response.status === 204) return undefined as T;
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, messageFrom(body, response.status));
  return body as T;
}

function query(params: Record<string, string | number | string[] | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    for (const v of Array.isArray(value) ? value : [value]) search.append(key, String(v));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

// ---------- types ----------

export type Level = "intern" | "entry" | "mid" | "senior";
export type WorkMode = "remote" | "hybrid" | "onsite";
export type SearchMode = "hybrid" | "semantic" | "keyword";

export interface JobSummary {
  id: string;
  title: string;
  company_name: string;
  location: string | null;
  country: string | null;
  work_mode: string;
  employment_type: string;
  experience_level: string;
  experience_min_years: number | null;
  posted_at: string | null;
  source: string;
  source_url: string;
}

export interface JobDetail extends JobSummary {
  description: string;
  apply_url: string | null;
  department: string | null;
  experience_max_years: number | null;
  status: string;
  last_seen_at: string;
}

export interface MatchedSkill {
  skill: string;
  importance: "required" | "preferred";
  your_status: "demonstrated" | "detected" | "described" | "implied" | "listed";
  implied_by: string | null;
  your_evidence: string | null;
  your_quote?: string | null;
  job_says: string;
}

export interface MissingSkill {
  skill: string;
  importance: "required" | "preferred";
  job_says: string;
}

export interface ScoreBreakdown {
  skills: number;
  semantic: number;
  level: number;
  freshness: number;
  weights: Record<string, number>;
  semantic_similarity: number | null;
}

export interface JobMatch {
  job: JobSummary;
  score: number;
  breakdown: ScoreBreakdown;
  reasons: string[];
  matched: MatchedSkill[];
  missing_required: MissingSkill[];
  missing_preferred: MissingSkill[];
  similar_postings: number;
}

export interface MatchResponse {
  github_login: string;
  target_level: Level;
  functions: string[];
  profile_skills: number;
  jobs_scored: number;
  items: JobMatch[];
}

export interface SkillGap {
  skill: string;
  category: string;
  kind: "learn" | "strengthen";
  current_status: string | null;
  avg_score_gain: number;
  required_in: number;
  preferred_in: number;
  examples: { title: string; company: string; job_says: string }[];
}

export interface SkillGapResponse {
  github_login: string;
  target_level: Level;
  jobs_considered: number;
  gaps: SkillGap[];
}

export interface Evidence {
  id: string;
  repository: string;
  path: string;
  line_start: number;
  line_end: number;
  evidence_type: string;
  permalink: string;
  excerpt: string;
  status: "detected" | "demonstrated";
  extractor: "rules" | "llm";
  rationale: string;
  confidence: number;
}

export interface Skill {
  name: string;
  category: string;
  status: "detected" | "demonstrated";
  confidence: number;
  repositories: string[];
  evidence: Evidence[];
}

export interface Repository {
  full_name: string;
  html_url: string;
  summary: string | null;
  primary_language: string | null;
  analysed_commit_sha: string | null;
  analysed_at: string | null;
}

export interface Profile {
  github_login: string;
  repositories: Repository[];
  demonstrated: Skill[];
  detected: Skill[];
  /** The AI is still reading repositories; skills may still improve. */
  ai_reading?: boolean;
}

export interface AnalysisRun {
  id: string;
  github_login: string;
  status: string;
  use_llm: boolean;
  llm_model: string | null;
  stats: { repositories?: { full_name: string; status: string; error: string | null }[] } & Record<string, unknown>;
  error_message: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface SearchHit {
  job: JobSummary;
  scores: {
    rrf_score: number;
    keyword_rank: number | null;
    keyword_score: number | null;
    semantic_rank: number | null;
    semantic_similarity: number | null;
    matched_by: string[];
  };
}

export interface SearchResponse {
  query: string;
  mode: SearchMode;
  embedding_model: string | null;
  items: SearchHit[];
}

export interface Conversation {
  conversation_id: string;
  github_login: string;
  model: string;
  remembered: string[];
}

export interface Citation {
  kind: "job" | "evidence";
  id: string;
  verified: boolean;
}

export interface AgentReply {
  reply: string;
  stop: "answered" | "step_limit" | "refused" | "max_tokens";
  citations: Citation[];
  unverified_citations: number;
  tool_calls: { name: string; input: Record<string, unknown>; is_error: boolean; ms: number }[];
  steps: number;
  models: string[];
  input_tokens: number;
  output_tokens: number;
}

export interface Filters {
  level: Level;
  work_mode?: WorkMode;
  country?: string;
  query?: string;
}

// ---------- endpoints ----------

export const api = {
  jobCount: () => request<{ total: number }>(`/jobs${query({ limit: 1 })}`).then((p) => p.total),
  job: (id: string) => request<JobDetail>(`/jobs/${id}`),
  search: (q: string, mode: SearchMode, workMode?: WorkMode) =>
    request<SearchResponse>("/jobs/search", {
      method: "POST",
      body: JSON.stringify({ query: q, mode, limit: 20, filters: workMode ? { work_mode: [workMode] } : {} }),
    }),

  analyse: (username: string) =>
    request<AnalysisRun>("/profiles/github", {
      method: "POST",
      body: JSON.stringify({ username, use_llm: true }),
    }),
  analysis: (runId: string) => request<AnalysisRun>(`/analysis/${runId}`),
  profile: (login: string) => request<Profile>(`/profiles/${encodeURIComponent(login)}/skills`),

  matches: (login: string, f: Filters, limit = 20) =>
    request<MatchResponse>(
      `/profiles/${encodeURIComponent(login)}/matches${query({ level: f.level, work_mode: f.work_mode, country: f.country, query: f.query, limit })}`,
    ),
  gaps: (login: string, f: Filters, limit = 10) =>
    request<SkillGapResponse>(
      `/profiles/${encodeURIComponent(login)}/skill-gaps${query({ level: f.level, work_mode: f.work_mode, country: f.country, limit })}`,
    ),

  startConversation: (login: string) =>
    request<Conversation>("/agent/conversations", { method: "POST", body: JSON.stringify({ github_login: login }) }),
  send: (conversationId: string, message: string) =>
    request<AgentReply>(`/agent/conversations/${conversationId}/messages`, {
      method: "POST",
      body: JSON.stringify({ message }),
    }),
  memories: (login: string) => request<string[]>(`/agent/memories/${encodeURIComponent(login)}`),
  forget: (login: string) => request<void>(`/agent/memories/${encodeURIComponent(login)}`, { method: "DELETE" }),
};
