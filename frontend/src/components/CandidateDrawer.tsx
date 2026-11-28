import { useEffect, useState } from "react";
import { Award, Briefcase, Download, Eye, FileText, GraduationCap, Loader2, Lock, Mail, MapPin, Pencil, Phone, Plus, Save, Trash2, X } from "lucide-react";
import { api, CandidateDetail, STATUSES } from "../lib/api";
import { can, useRole } from "../lib/role";
import { useAsync } from "../lib/useAsync";
import { Avatar, Bar, Chip, ErrorNote, Modal, Spinner, StatusBadge, cx } from "./ui";
import ReviewPanel from "./ReviewPanel";
import HistoryTimeline from "./HistoryTimeline";
import { useToast } from "./Toast";

type Edu = { degree: string; field?: string; institution?: string; year?: number | string };
interface Draft { name: string; current_title: string; email: string; phone: string; location: string; experience_years: string; skills: string; certifications: string; education: Edu[] }

const toDraft = (c: CandidateDetail): Draft => ({
  name: c.full_name, current_title: c.current_title || "", email: c.email || "", phone: c.phone || "", location: c.location || "",
  experience_years: String(c.total_experience_years), skills: c.skills.join(", "), certifications: c.certifications.join(", "),
  education: c.education.map((e) => ({ degree: e.degree, field: e.field || "", institution: e.institution || "", year: e.year ?? "" })),
});
const splitList = (v: string) => v.split(/[,;\n]/).map((x) => x.trim()).filter(Boolean);

function Field({ label, children, wide }: { label: string; children: React.ReactNode; wide?: boolean }) {
  return <label className={wide ? "block sm:col-span-2" : "block"}><span className="label">{label}</span><div className="mt-1">{children}</div></label>;
}

function EditProfile({ c, onCancel, onSaved }: { c: CandidateDetail; onCancel: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [d, setD] = useState<Draft>(() => toDraft(c));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const set = (k: keyof Draft) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setD({ ...d, [k]: e.target.value });
  const setEdu = (i: number, k: keyof Edu, v: string) => setD({ ...d, education: d.education.map((e, j) => (j === i ? { ...e, [k]: v } : e)) });

  const save = async () => {
    setBusy(true); setErr(null);
    const years = Number(d.experience_years);
    if (Number.isNaN(years) || years < 0 || years > 60) { setErr("Experience must be a number of years between 0 and 60."); setBusy(false); return; }
    const body = {
      name: d.name, current_title: d.current_title || null, email: d.email || null, phone: d.phone || null, location: d.location || null,
      experience_years: years, skills: splitList(d.skills), certifications: splitList(d.certifications),
      education: d.education.filter((e) => e.degree.trim()).map((e) => ({ degree: e.degree, field: e.field || null, institution: e.institution || null, year: e.year === "" ? null : Number(e.year) })),
    };
    try {
      const r = await api.send<{ status: string; error?: string; changed_fields?: string[] }>(`/api/candidates/${c.candidate_id}`, "PATCH", body);
      if (r.status === "ok") {
        toast(r.changed_fields?.length ? `Saved ${r.changed_fields.length} change(s) to the tracker` : "No changes to save", r.changed_fields?.length ? "success" : "info");
        onSaved();
      } else setErr(r.error || "Could not save");
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <div className="mt-6 space-y-4 rounded-2xl border border-brand-200 bg-brand-50/40 p-4 dark:border-brand-500/30 dark:bg-brand-500/5">
      <div className="flex items-center justify-between"><div className="font-semibold">Edit profile</div><span className="text-xs text-slate-500">Fixes are saved to Excel and the audit log</span></div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Full name"><input className="input" value={d.name} onChange={set("name")} required /></Field>
        <Field label="Current title"><input className="input" value={d.current_title} onChange={set("current_title")} /></Field>
        <Field label="Email"><input className="input" type="email" value={d.email} onChange={set("email")} /></Field>
        <Field label="Phone"><input className="input" value={d.phone} onChange={set("phone")} /></Field>
        <Field label="Location"><input className="input" value={d.location} onChange={set("location")} /></Field>
        <Field label="Experience (years)"><input className="input" type="number" min={0} max={60} step={0.5} value={d.experience_years} onChange={set("experience_years")} /></Field>
        <Field label="Skills (comma separated)" wide><textarea className="input min-h-[72px]" value={d.skills} onChange={set("skills")} /></Field>
        <Field label="Certifications (comma separated)" wide><input className="input" value={d.certifications} onChange={set("certifications")} /></Field>
      </div>
      <div>
        <div className="label mb-1.5">Education</div>
        <div className="space-y-2">
          {d.education.map((e, i) => (
            <div key={i} className="grid grid-cols-2 gap-2 rounded-xl bg-white p-2 dark:bg-slate-900">
              <input className="input !py-2" placeholder="Degree" value={e.degree} onChange={(ev) => setEdu(i, "degree", ev.target.value)} aria-label="Degree" />
              <input className="input !py-2" placeholder="Field" value={e.field || ""} onChange={(ev) => setEdu(i, "field", ev.target.value)} aria-label="Field" />
              <input className="input !py-2" placeholder="Institution" value={e.institution || ""} onChange={(ev) => setEdu(i, "institution", ev.target.value)} aria-label="Institution" />
              <div className="flex gap-2">
                <input className="input !py-2" placeholder="Year" inputMode="numeric" value={String(e.year ?? "")} onChange={(ev) => setEdu(i, "year", ev.target.value)} aria-label="Year" />
                <button type="button" className="btn-ghost shrink-0 !p-2 text-rose-600" onClick={() => setD({ ...d, education: d.education.filter((_, j) => j !== i) })} aria-label="Remove education"><Trash2 className="h-4 w-4" /></button>
              </div>
            </div>
          ))}
          <button type="button" className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setD({ ...d, education: [...d.education, { degree: "", field: "", institution: "", year: "" }] })}><Plus className="h-3.5 w-3.5" />Add education</button>
        </div>
      </div>
      {err && <ErrorNote message={err} />}
      <div className="flex gap-2">
        <button className="btn-primary" disabled={busy || !d.name.trim()} onClick={save}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}Save changes</button>
        <button className="btn-outline" onClick={onCancel} disabled={busy}>Cancel</button>
      </div>
    </div>
  );
}

/** Opens the original resume: PDFs in an inline preview, Word files as a download. */
function ResumeButton({ c }: { c: CandidateDetail }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<{ url: string; name: string } | null>(null);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview.url); }, [preview]);
  const files = c.source_files.filter((f) => /\.(pdf|docx)$/i.test(f));
  const latest = files[files.length - 1];
  if (!latest) return null;
  const isPdf = /\.pdf$/i.test(latest);
  const open = async () => {
    setBusy(true);
    try {
      if (!isPdf) { await api.download(`/api/candidates/${c.candidate_id}/resume`, latest); return; }
      const r = await fetch(`/api/candidates/${c.candidate_id}/resume`, { credentials: "same-origin" });
      if (!r.ok) { let m = "The original file is not available."; try { m = (await r.json()).detail || m; } catch { /* not json */ } throw new Error(m); }
      const blob = await r.blob();
      setPreview({ url: URL.createObjectURL(new Blob([blob], { type: "application/pdf" })), name: latest });
    } catch (e) { toast((e as Error).message, "error"); } finally { setBusy(false); }
  };
  return (
    <>
      <button className="btn-outline !px-3 !py-1.5 text-xs" onClick={open} disabled={busy}>
        {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : isPdf ? <Eye className="h-3.5 w-3.5" /> : <Download className="h-3.5 w-3.5" />}
        {isPdf ? "View original resume" : "Download original resume"}</button>
      {preview && (
        <Modal wide title={preview.name} subtitle="Original file as uploaded" onClose={() => setPreview(null)}
          footer={<a className="btn-outline" href={preview.url} download={preview.name}><Download className="h-4 w-4" />Download</a>}>
          <iframe title={`Resume ${preview.name}`} src={preview.url} className="h-[70vh] w-full rounded-xl border border-slate-200 dark:border-slate-700" />
        </Modal>
      )}
    </>
  );
}

export default function CandidateDrawer({ id, onClose, onChanged, onOpen }: { id: string; onClose: () => void; onChanged: () => void; onOpen?: (id: string) => void }) {
  const { role } = useRole();
  const toast = useToast();
  const { data, loading, error, reload } = useAsync(() => api.get<{ status: string; candidate: CandidateDetail; error?: string }>(`/api/candidates/${id}`), [id, role]);
  const [saving, setSaving] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [reason, setReason] = useState("");
  const [editing, setEditing] = useState(false);
  const [tab, setTab] = useState<"profile" | "history">("profile");
  useEffect(() => { setEditing(false); setTab("profile"); }, [id]);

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
                {can.write(role) && !editing && <button className="btn-outline shrink-0 !px-3 !py-1.5" onClick={() => setEditing(true)}><Pencil className="h-4 w-4" />Edit profile</button>}
              </div>
              {editing && <EditProfile c={c} onCancel={() => setEditing(false)} onSaved={() => { setEditing(false); reload(); onChanged(); }} />}

              <div className="mt-5 flex gap-1 border-b border-slate-100 dark:border-slate-800" role="tablist">
                {(["profile", "history"] as const).map((t) => (
                  <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
                    className={cx("-mb-px border-b-2 px-3 py-2 text-sm font-medium capitalize transition", tab === t ? "border-brand-600 text-brand-700 dark:text-brand-200" : "border-transparent text-slate-500 hover:text-slate-700 dark:hover:text-slate-300")}>{t}</button>
                ))}
              </div>
              {tab === "history" ? <div className="mt-4"><HistoryTimeline id={c.candidate_id} version={c.version} /></div> : <>
              <ReviewPanel c={c} canResolve={can.write(role)} onResolved={(newId) => { onChanged(); if (newId && newId !== c.candidate_id && onOpen) onOpen(newId); else reload(); }} />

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
                {can.write(role) && <div className="mt-3"><ResumeButton c={c} /></div>}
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
              </>}
            </>
          )}
        </div>
      </aside>
    </div>
  );
}
