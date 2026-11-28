import { FormEvent, useState } from "react";
import { Loader2, Save } from "lucide-react";
import { api, JobFull } from "../lib/api";
import { ErrorNote, Modal } from "./ui";

const EDUCATION = [[0, "Any"], [1, "Diploma"], [2, "Bachelor's"], [3, "Master's"], [4, "Doctorate"]] as const;
const split = (v: string) => v.split(/[,;\n]/).map((x) => x.trim()).filter(Boolean);

/** Create a new job description, or edit an existing one. */
export default function JDEditor({ jd, onClose, onSaved }: { jd?: JobFull; onClose: () => void; onSaved: (jd: JobFull) => void }) {
  const [f, setF] = useState({
    title: jd?.title || "", department: jd?.department || "", location: jd?.location || "", remote_ok: jd?.remote_ok || false,
    min: jd ? String(jd.min_experience_years) : "", max: jd?.max_experience_years != null ? String(jd.max_experience_years) : "",
    required: jd?.required_skills.join(", ") || "", preferred: jd?.preferred_skills.join(", ") || "",
    certs: jd?.certifications.join(", ") || "", edu: jd?.min_education_level ?? 0, description: jd?.description || "",
  });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setF({ ...f, [k]: e.target.type === "checkbox" ? (e.target as HTMLInputElement).checked : e.target.value });

  const save = async (e?: FormEvent) => {
    e?.preventDefault();
    setErr(null);
    if (f.title.trim().length < 3) { setErr("Give the role a title (at least 3 characters)."); return; }
    if (!split(f.required).length) { setErr("Add at least one required skill so candidates can be matched."); return; }
    const body = {
      title: f.title, department: f.department || null, location: f.location || null, remote_ok: f.remote_ok,
      min_experience_years: f.min === "" ? 0 : Number(f.min), max_experience_years: f.max === "" ? null : Number(f.max),
      required_skills: split(f.required), preferred_skills: split(f.preferred), certifications: split(f.certs),
      min_education_level: Number(f.edu), description: f.description,
    };
    setBusy(true);
    try {
      const r = jd
        ? await api.send<{ status: string; jd: JobFull; error?: string }>(`/api/jds/${jd.jd_id}`, "PATCH", body)
        : await api.send<{ status: string; jd: JobFull; error?: string }>("/api/jds", "POST", body);
      if (r.status === "ok") onSaved(r.jd); else setErr(r.error || "Could not save");
    } catch (ex) { setErr((ex as Error).message); } finally { setBusy(false); }
  };

  const input = (k: "title" | "department" | "location" | "min" | "max" | "certs", label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <label className="block"><span className="label">{label}</span><input className="input mt-1" value={f[k]} onChange={set(k)} {...props} /></label>
  );

  return (
    <Modal wide title={jd ? `Edit ${jd.jd_id}` : "Create new job description"} subtitle="Skills are normalised (k8s becomes Kubernetes) so matching stays consistent."
      onClose={onClose}
      footer={<><button className="btn-outline" onClick={onClose} disabled={busy}>Cancel</button>
        <button className="btn-primary" onClick={() => save()} disabled={busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}{jd ? "Save changes" : "Create JD"}</button></>}>
      <form onSubmit={save} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <div className="sm:col-span-2">{input("title", "Job title *", { required: true, autoFocus: true, placeholder: "e.g. Senior Data Engineer" })}</div>
        {input("department", "Department", { placeholder: "e.g. Engineering" })}
        {input("location", "Location", { placeholder: "e.g. Pune" })}
        <label className="flex items-center gap-2 self-end pb-2.5 text-sm"><input type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600" checked={f.remote_ok} onChange={set("remote_ok")} />Remote OK</label>
        <label className="block"><span className="label">Minimum education</span>
          <select className="input mt-1" value={f.edu} onChange={set("edu")}>{EDUCATION.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        {input("min", "Min experience (years)", { type: "number", min: 0, max: 40, step: 0.5 })}
        {input("max", "Max experience (years)", { type: "number", min: 0, max: 40, step: 0.5, placeholder: "No limit" })}
        {input("certs", "Certifications", { placeholder: "e.g. AZ-104, CKA" })}
        <label className="block sm:col-span-2 lg:col-span-3"><span className="label">Required skills * (comma separated)</span>
          <input className="input mt-1" value={f.required} onChange={set("required")} placeholder="Python, Spark, SQL" /></label>
        <label className="block sm:col-span-2 lg:col-span-3"><span className="label">Preferred skills (comma separated)</span>
          <input className="input mt-1" value={f.preferred} onChange={set("preferred")} placeholder="Databricks, Azure" /></label>
        <label className="block sm:col-span-2 lg:col-span-3"><span className="label">Description</span>
          <textarea className="input mt-1 min-h-[120px]" value={f.description} onChange={set("description")} placeholder="What the role does. Used for the profile-relevance part of the score." /></label>
        <button type="submit" className="hidden" />
      </form>
      {err && <div className="mt-3"><ErrorNote message={err} /></div>}
    </Modal>
  );
}
