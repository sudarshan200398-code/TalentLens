export type Role = "recruiter" | "hiring_manager" | "viewer" | "hr_admin";

export const ROLES: { value: Role; label: string; hint: string }[] = [
  { value: "recruiter", label: "Recruiter", hint: "Full candidate access" },
  { value: "hiring_manager", label: "Hiring manager", hint: "Matching, masked contacts" },
  { value: "viewer", label: "Viewer", hint: "Read-only" },
  { value: "hr_admin", label: "HR admin", hint: "Approvals and audit" },
];

let currentRole: Role = (localStorageGet("hr.role") as Role) || "recruiter";

function localStorageGet(k: string): string | null {
  try { return window.localStorage.getItem(k); } catch { return null; }
}
export function setApiRole(role: Role) {
  currentRole = role;
  try { window.localStorage.setItem("hr.role", role); } catch { /* storage unavailable */ }
}
export function getApiRole(): Role { return currentRole; }

function headers(extra?: Record<string, string>) {
  return { "X-User-Id": `demo-${currentRole}`, "X-User-Role": currentRole, ...extra };
}

export class ApiError extends Error {}

async function handle<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { const j = await r.json(); msg = j.detail?.[0]?.msg || j.detail || msg; } catch { /* not json */ }
    throw new ApiError(String(msg));
  }
  return r.json();
}

export const api = {
  get: <T,>(path: string) => fetch(path, { headers: headers() }).then((r) => handle<T>(r)),
  send: <T,>(path: string, method: string, body?: unknown) =>
    fetch(path, { method, headers: headers({ "Content-Type": "application/json" }), body: body ? JSON.stringify(body) : undefined }).then((r) => handle<T>(r)),
  upload: <T,>(path: string, files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    return fetch(path, { method: "POST", headers: headers(), body: fd }).then((r) => handle<T>(r));
  },
};

export interface CandidateSummary {
  candidate_id: string; full_name: string; email?: string | null; phone?: string | null; location?: string | null;
  current_title?: string | null; total_experience_years: number; skills: string[]; certifications: string[];
  status: string; risk_flags: string[]; extraction_confidence: number; updated_at?: string;
}
export interface CandidateDetail extends CandidateSummary {
  education: { degree: string; field?: string; institution?: string; year?: number }[];
  experience: { title: string; company?: string; start_year?: number; end_year?: number | null; description?: string }[];
  summary?: string; linkedin?: string; source_files: string[]; version: number;
}
export interface SearchHit { candidate_id: string; full_name: string; score: number; current_title?: string; location?: string; total_experience_years: number; matched_skills: string[]; reason: string }
export interface MatchResult {
  candidate_id: string; full_name: string; score: number; matched_skills: string[]; missing_skills: string[]; explanation: string; risk_flags: string[];
  breakdown: Record<"skills" | "experience" | "education" | "location" | "certifications" | "semantic", number>;
}
export interface Job { jd_id: string; title: string; location?: string; min_experience_years: number; required_skills: string[] }
export interface IngestResult { file_name: string; outcome?: string; status: string; candidate_id?: string; full_name?: string; duplicate_of?: string; match_reason?: string; warnings?: string[]; error?: string }
export interface Approval { approval_id: string; tool_name: string; arguments: Record<string, unknown>; requested_by: string; requested_role: string; reason: string; status: string; created_at: string }
export interface EventItem { event_type: string; title: string; facts: Record<string, string>; severity: string; ts: string }
export interface Dashboard {
  total_candidates: number; by_status: Record<string, number>; top_skills: Record<string, number>; flagged_for_review: number;
  experience_bands: Record<string, number>; locations: Record<string, number>; jobs: number; pending_approvals: number;
  recent_candidates: CandidateSummary[]; recent_events: { type: string; title: string; severity: string; ts: string }[];
}

export const STATUSES = ["New", "Screening", "Shortlisted", "Interview", "Offer", "Hired", "Rejected", "On Hold"];
