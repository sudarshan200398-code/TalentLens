import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { Loader2, UserPlus } from "lucide-react";
import { api } from "../lib/api";
import { ErrorNote, Modal } from "./ui";
import { useToast } from "./Toast";

const split = (v: string) => v.split(/[,;\n]/).map((x) => x.trim()).filter(Boolean);

/** Type in a candidate whose resume could not be read (scanned image, empty text). */
export default function ManualProfile({ sourceFile, onClose, onCreated }: { sourceFile?: string; onClose: () => void; onCreated: (id: string, name: string) => void }) {
  const toast = useToast();
  const [f, setF] = useState({ name: "", email: "", phone: "", location: "", current_title: "", experience_years: "", skills: "", certifications: "", degree: "", institution: "", year: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<{ text: string; id?: string } | null>(null);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });

  const submit = async (e?: FormEvent) => {
    e?.preventDefault();
    setErr(null);
    if (!f.name.trim()) { setErr({ text: "Enter the candidate's name." }); return; }
    if (!f.email.trim() && !f.phone.trim()) { setErr({ text: "Add an email or phone number so duplicates can be detected." }); return; }
    setBusy(true);
    const body: Record<string, unknown> = { name: f.name, source_file: sourceFile || null, skills: split(f.skills), certifications: split(f.certifications) };
    for (const k of ["email", "phone", "location", "current_title"] as const) if (f[k].trim()) body[k] = f[k].trim();
    if (f.experience_years.trim()) body.experience_years = Number(f.experience_years);
    if (f.degree.trim()) body.education = [{ degree: f.degree, institution: f.institution || null, year: f.year ? Number(f.year) : null }];
    try {
      const r = await api.send<{ status: string; error?: string; candidate_id?: string; full_name?: string; outcome?: string }>("/api/candidates/manual", "POST", body);
      if (r.status === "ok" && r.candidate_id) {
        toast(r.outcome === "possible_duplicate" ? `${r.full_name} added and flagged as a possible duplicate` : `${r.full_name} added to the tracker`, r.outcome === "possible_duplicate" ? "info" : "success");
        onCreated(r.candidate_id, r.full_name || f.name);
      } else setErr({ text: r.error || "Could not create the profile", id: r.status === "duplicate" ? r.candidate_id : undefined });
    } catch (ex) { setErr({ text: (ex as Error).message }); } finally { setBusy(false); }
  };

  const field = (k: keyof typeof f, label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}, wide = false) => (
    <label className={wide ? "block sm:col-span-2" : "block"}><span className="label">{label}</span><input className="input mt-1" value={f[k]} onChange={set(k)} {...props} /></label>
  );

  return (
    <Modal title="Create profile manually" subtitle={sourceFile ? `The text in ${sourceFile} could not be read. Enter the details from the document.` : "Enter the candidate's details."}
      onClose={onClose}
      footer={<><button className="btn-outline" onClick={onClose} disabled={busy}>Cancel</button>
        <button className="btn-primary" onClick={() => submit()} disabled={busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <UserPlus className="h-4 w-4" />}Create profile</button></>}>
      <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2">
        {field("name", "Full name *", { required: true, autoFocus: true })}
        {field("current_title", "Current title")}
        {field("email", "Email", { type: "email" })}
        {field("phone", "Phone", { inputMode: "tel" })}
        {field("location", "City")}
        {field("experience_years", "Experience (years)", { type: "number", min: 0, max: 60, step: 0.5 })}
        <label className="block sm:col-span-2"><span className="label">Skills (comma separated)</span><textarea className="input mt-1 min-h-[64px]" value={f.skills} onChange={set("skills")} placeholder="Python, SQL, Power BI" /></label>
        {field("certifications", "Certifications (comma separated)", {}, true)}
        {field("degree", "Highest degree", { placeholder: "e.g. B.Tech Computer Science" })}
        {field("institution", "Institution")}
        {field("year", "Graduation year", { inputMode: "numeric" })}
        <button type="submit" className="hidden" />
      </form>
      <p className="mt-3 text-xs text-slate-500">* Name plus an email or phone are required. Duplicate checks run before saving, and the entry is recorded in the audit log.</p>
      {err && <div className="mt-3"><ErrorNote message={err.text} />{err.id && <Link to={`/candidates/${err.id}`} className="mt-2 inline-block text-sm font-medium text-brand-600 hover:underline">Open the existing profile</Link>}</div>}
    </Modal>
  );
}
