export type Role = "recruiter" | "hiring_manager" | "viewer" | "hr_admin";

export const ROLE_LABELS: Record<Role, string> = {
  hr_admin: "HR admin", recruiter: "Recruiter", hiring_manager: "Hiring manager", viewer: "Viewer",
};

export interface User { user_id: string; employee_id?: string | null; name: string; email?: string | null; designation?: string | null; role: Role; permissions: string[] }
export interface DemoAccount { employee_id: string; role: Role; label: string; name: string; designation: string }
export interface EasyAuthChallenge { challenge_id: string; display_number: number; options: number[]; expires_in: number; name: string }
export interface Employee { employee_id: string; name: string; email: string; designation: string; role: Role | "employee"; is_active: boolean; created_at: string }
type SignedIn = { user: User; expires_in: number };

// The session lives in an HttpOnly cookie set by the sign-in endpoints, so requests only need same-origin credentials.
// A 401 from any call means the session ended: the app listens for this event and shows the sign-in page.
export const AUTH_EXPIRED = "talentlens:auth-expired";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.status = status; }
}

async function handle<T>(r: Response, notifyExpiry = true): Promise<T> {
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { const j = await r.json(); msg = j.detail?.[0]?.msg || j.detail || msg; } catch { /* not json */ }
    if (r.status === 401 && notifyExpiry) window.dispatchEvent(new Event(AUTH_EXPIRED));
    throw new ApiError(String(msg), r.status);
  }
  return r.json();
}

const opts: RequestInit = { credentials: "same-origin" };

export const api = {
  get: <T,>(path: string) => fetch(path, opts).then((r) => handle<T>(r)),
  send: <T,>(path: string, method: string, body?: unknown) =>
    fetch(path, { ...opts, method, headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined }).then((r) => handle<T>(r)),
  upload: <T,>(path: string, files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    return fetch(path, { ...opts, method: "POST", body: fd }).then((r) => handle<T>(r));
  },
  /** Download a file the API streams (e.g. the Excel export) and hand it to the browser. */
  download: async (path: string, fallbackName: string) => {
    const r = await fetch(path, opts);
    if (!r.ok) await handle(r);
    const name = /filename="([^"]+)"/.exec(r.headers.get("content-disposition") || "")?.[1] || fallbackName;
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a");
    a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
    return { name, masked: r.headers.get("x-export-masked") === "true" };
  },
};

const post = <T,>(path: string, body: unknown) =>
  fetch(path, { ...opts, method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then((r) => handle<T>(r, false));

export const authApi = {
  me: () => fetch("/api/auth/me", opts).then((r) => handle<User>(r, false)),
  loginWithCode: (employee_id: string, auth_code: string) => post<SignedIn>("/api/auth/login/auth-code", { employee_id, auth_code }),
  easyAuthInitiate: (employee_id: string) => post<EasyAuthChallenge>("/api/auth/easy-auth/initiate", { employee_id }),
  easyAuthVerify: (challenge_id: string, selected_number: number) => post<SignedIn>("/api/auth/easy-auth/verify", { challenge_id, selected_number }),
  demoLogin: (employee_id: string) => post<SignedIn>("/api/auth/demo-login", { employee_id }),
  logout: () => fetch("/api/auth/logout", { ...opts, method: "POST" }).then(() => undefined),
  demoAccounts: () => fetch("/api/auth/demo-accounts", opts).then((r) => handle<{ accounts: DemoAccount[] }>(r, false)),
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
export interface JobFull extends Job {
  department?: string | null; remote_ok: boolean; max_experience_years?: number | null; preferred_skills: string[];
  certifications: string[]; min_education_level: number; description: string; status: "open" | "archived"; created_by?: string | null; updated_at?: string | null;
}
export interface HistoryEntry { ts: string; candidate_id: string; action: string; version?: number | null; source?: string; operation?: string; actor?: string; role?: string; details: Record<string, unknown>; from_candidate?: string }
export interface Review {
  status: string; error?: string; candidate_id: string; extraction_confidence: number; reasons: string[];
  flags: { flag: string; explanation: string }[];
  duplicates: { flag: string; candidate_id: string; candidate: CandidateDetail | null }[];
}
export interface Suggestion { candidate_id: string; name: string; current_role?: string | null; stage: string; location?: string | null; score: number }
export interface SyncResponse {
  status: string; error?: string; source?: string; source_label?: string;
  summary?: Record<"added" | "updated" | "duplicate_merged" | "possible_duplicate" | "rejected" | "flagged" | "skipped", number>;
  results?: IngestResult[];
}
export interface IngestResult { file_name: string; outcome?: string; status: string; candidate_id?: string; full_name?: string; duplicate_of?: string; match_reason?: string; warnings?: string[]; error?: string; profile?: { risk_flags?: string[] } }
export interface Approval { approval_id: string; tool_name: string; arguments: Record<string, unknown>; requested_by: string; requested_role: string; reason: string; status: string; created_at: string }
export interface EventItem { event_type: string; title: string; facts: Record<string, string>; severity: string; ts: string }
export interface Dashboard {
  total_candidates: number; by_status: Record<string, number>; top_skills: Record<string, number>; flagged_for_review: number;
  experience_bands: Record<string, number>; locations: Record<string, number>; jobs: number; pending_approvals: number;
  recent_candidates: CandidateSummary[]; recent_events: { type: string; title: string; severity: string; ts: string }[];
}

export const STATUSES = ["New", "Screening", "Shortlisted", "Interview", "Offer", "Hired", "Rejected", "On Hold"];
