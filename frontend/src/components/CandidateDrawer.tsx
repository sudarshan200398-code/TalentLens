import { useEffect, useState } from "react";
import { Award, Briefcase, FileText, GraduationCap, Loader2, Lock, Mail, MapPin, Phone, Trash2, X } from "lucide-react";
import { api, CandidateDetail, STATUSES } from "../lib/api";
import { can, useRole } from "../lib/role";
import { useAsync } from "../lib/useAsync";
import { Avatar, Bar, Chip, ErrorNote, RiskFlags, Spinner, StatusBadge } from "./ui";
import { useToast } from "./Toast";

export default function CandidateDrawer({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const { role } = useRole();
  const toast = useToast();
  const { data, loading, error, reload } = useAsync(() => api.get<{ status: string; candidate: CandidateDetail; error?: string }>(`/api/candidates/${id}`), [id, role]);
  const [saving, setSaving] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [reason, setReason] = useState("");

  useEffect(() => { const k = (e: KeyboardEvent) => e.key === "Escape" && onClose(); window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);

  const c = data?.candidate;
  const changeStatus = async (status: string) => {
    setSaving(true);
    try {
      const r = await api.send<{ status: string; error?: string }>(`/api/candidates/${id}/status`, "PATCH", { status });
      if (r.status === "ok") { toast(`Moved to ${status}`); reload(); onChanged(); } else toast(r.error || "Not permitted", "error");
    } finally { setSaving(false); }
  };
  const requestDelete = async () => {
    const r = await api.send<{ status: string; approval_id?: string; error?: string }>(`/api/candidates/${id}/delete-request`, "POST", { reason });
    if (r.status === "pending_approval") toast(`Deletion sent for HR admin approval (${r.approval_id})`, "info");
    else toast(r.error || "Request failed", "error");
    setConfirmDelete(false); setReason("");
  };

  return (
    <div className="fixed inset-0 z-40">
      <div className="absolute inset-0 bg-slate-900/30 backdrop-blur-[2px]" onClick={onClose} />
      <aside className="absolute inset-y-0 right-0 flex w-full max-w-xl flex-col bg-white shadow-2xl dark:bg-slate-900">
        <div className="flex items-center justify-between border-b border-slate-100 px-6 py-4 dark:border-slate-800">
          <span className="text-sm font-medium text-slate-500">Candidate profile</span>
          <button className="btn-ghost !p-2" onClick={onClose} aria-label="Close"><X className="h-5 w-5" /></button>
        </div>
        <div className="flex-1 overflow-y-auto px-6 py-6">
          {loading && !c ? <Spinner /> : error ? <ErrorNote message={error} /> : data?.status !== "ok" || !c ? <ErrorNote message={data?.error || "Candidate not found"} /> : (
            <>
              <div className="flex items-start gap-4">
                <Avatar name={c.full_name} size="lg" />
                <div className="min-w-0 flex-1">
                  <h2 className="text-xl font-semibold">{c.full_name}</h2>
                  <div className="text-sm text-slate-500">{c.current_title}</div>
                  <div className="mt-2 flex flex-wrap items-center gap-2"><StatusBadge status={c.status} /><span className="text-xs text-slate-400">{c.candidate_id} · v{c.version}</span></div>
                </div>
              </div>
              {c.risk_flags.length > 0 && <div className="mt-4 rounded-xl bg-amber-50 p-3 text-sm text-amber-800 dark:bg-amber-500/10 dark:text-amber-200"><RiskFlags flags={c.risk_flags} /><p className="mt-2 text-xs">Review this resume manually before progressing the candidate.</p></div>}

              <div className="mt-5 grid gap-2 text-sm sm:grid-cols-2">
                <div className="flex items-center gap-2 text-slate-600 dark:text-slate-300"><Mail className="h-4 w-4 text-slate-400" />{c.email || "-"}</div>
                <div className="flex items-center gap-2 text-slate-600 dark:text-slate-300"><Phone className="h-4 w-4 text-slate-400" />{c.phone || "-"}</div>
                <div className="flex items-center gap-2 text-slate-600 dark:text-slate-300"><MapPin className="h-4 w-4 text-slate-400" />{c.location || "-"}</div>
                <div className="flex items-center gap-2 text-slate-600 dark:text-slate-300"><Briefcase className="h-4 w-4 text-slate-400" />{c.total_experience_years} years experience</div>
              </div>
              {c.email?.includes("***") && <p className="mt-2 flex items-center gap-1 text-xs text-slate-500"><Lock className="h-3 w-3" />Contact details are masked for your role.</p>}

              {can.write(role) && (
                <div className="mt-6"><div className="label mb-2">Pipeline stage</div>
                  <div className="flex flex-wrap gap-1.5">
                    {STATUSES.map((s) => <button key={s} disabled={saving || s === c.status} onClick={() => changeStatus(s)}
                      className={s === c.status ? "rounded-lg bg-brand-600 px-2.5 py-1 text-xs font-medium text-white" : "rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-600 hover:border-brand-300 hover:text-brand-700 disabled:opacity-50 dark:border-slate-700 dark:text-slate-300"}>{s}</button>)}
                    {saving && <Loader2 className="h-4 w-4 animate-spin text-brand-500" />}
                  </div>
                </div>
              )}

              <section className="mt-6"><div className="label mb-2">Skills</div><div className="flex flex-wrap gap-1.5">{c.skills.map((s) => <Chip key={s} tone="brand">{s}</Chip>)}</div></section>
              {c.certifications.length > 0 && <section className="mt-5"><div className="label mb-2">Certifications</div><div className="flex flex-wrap gap-1.5">{c.certifications.map((s) => <Chip key={s} tone="green"><Award className="h-3 w-3" />{s}</Chip>)}</div></section>}

              <section className="mt-6"><div className="label mb-3">Experience</div>
                <ol className="relative space-y-4 border-l border-slate-200 pl-5 dark:border-slate-700">
                  {c.experience.map((e, i) => (
                    <li key={i}><span className="absolute -left-[5px] mt-1.5 h-2.5 w-2.5 rounded-full bg-brand-500 ring-4 ring-white dark:ring-slate-900" />
                      <div className="text-sm font-medium">{e.title}</div><div className="text-xs text-slate-500">{e.company} · {e.start_year} – {e.end_year ?? "Present"}</div>
                      {e.description && <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">{e.description}</p>}</li>
                  ))}
                </ol>
              </section>

              <section className="mt-6"><div className="label mb-2">Education</div>
                {c.education.map((e, i) => <div key={i} className="flex gap-3 py-1.5 text-sm"><GraduationCap className="mt-0.5 h-4 w-4 text-slate-400" /><div><div className="font-medium">{e.degree}{e.field ? ` in ${e.field}` : ""}</div><div className="text-xs text-slate-500">{e.institution}{e.year ? ` · ${e.year}` : ""}</div></div></div>)}
              </section>

              <section className="mt-6 rounded-xl bg-slate-50 p-4 dark:bg-slate-800/50">
                <div className="flex items-center justify-between text-xs text-slate-500"><span>Extraction confidence</span><span className="font-semibold">{Math.round(c.extraction_confidence * 100)}%</span></div>
                <div className="mt-2"><Bar value={c.extraction_confidence} color="bg-emerald-500" /></div>
                <div className="mt-3 flex flex-wrap gap-2 text-xs text-slate-500">{c.source_files.map((f) => <span key={f} className="flex items-center gap-1"><FileText className="h-3 w-3" />{f}</span>)}</div>
              </section>

              {can.write(role) && (
                <div className="mt-6 border-t border-slate-100 pt-5 dark:border-slate-800">
                  {!confirmDelete ? <button className="btn-ghost !px-0 text-rose-600 hover:!bg-transparent hover:underline" onClick={() => setConfirmDelete(true)}><Trash2 className="h-4 w-4" />Request deletion</button> : (
                    <div className="space-y-2"><div className="text-sm font-medium">Why should this record be deleted?</div>
                      <input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Candidate withdrew consent" />
                      <div className="flex gap-2"><button className="btn bg-rose-600 text-white hover:bg-rose-700" disabled={reason.trim().length < 5} onClick={requestDelete}>Send for approval</button><button className="btn-outline" onClick={() => setConfirmDelete(false)}>Cancel</button></div>
                      <p className="text-xs text-slate-500">An HR admin must approve before the record is removed.</p></div>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      </aside>
    </div>
  );
}
