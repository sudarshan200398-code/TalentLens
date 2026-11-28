import { useState } from "react";
import { AlertTriangle, CheckCircle2, GitMerge, Loader2, ShieldCheck, Split } from "lucide-react";
import { api, CandidateDetail, Review } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { Chip, cx, Modal } from "./ui";
import { useToast } from "./Toast";

const REASON_TEXT: Record<string, string> = {
  low_extraction_confidence: "Low extraction confidence",
  no_contact_identifier: "No email or phone found",
};
function reasonLabel(r: string) {
  if (r.startsWith("prompt_injection:")) return `Instruction-like text: ${r.split(":")[1].replace(/,/g, ", ").replace(/_/g, " ")}`;
  return REASON_TEXT[r] || r.replace(/_/g, " ");
}

const ROWS: [string, (c: CandidateDetail) => string][] = [
  ["Name", (c) => c.full_name],
  ["Email", (c) => c.email || "-"],
  ["Phone", (c) => c.phone || "-"],
  ["Location", (c) => c.location || "-"],
  ["Current title", (c) => c.current_title || "-"],
  ["Experience", (c) => `${c.total_experience_years} yrs`],
  ["Skills", (c) => c.skills.join(", ") || "-"],
  ["Education", (c) => c.education.map((e) => e.degree).join(", ") || "-"],
  ["Source files", (c) => c.source_files.join(", ") || "-"],
];

/** "Review & resolve" for flagged candidates: explains each flag and offers the matching fix. */
export default function ReviewPanel({ c, canResolve, onResolved }: { c: CandidateDetail; canResolve: boolean; onResolved: (newId?: string) => void }) {
  const toast = useToast();
  const review = useAsync(() => api.get<Review>(`/api/candidates/${c.candidate_id}/review`), [c.candidate_id, c.version]);
  const [busy, setBusy] = useState<string | null>(null);
  const [compareWith, setCompareWith] = useState<string | null>(null);
  const r = review.data;

  const act = async (key: string, body: Record<string, unknown>, okText: string) => {
    setBusy(key);
    try {
      const res = await api.send<{ status: string; error?: string; candidate_id?: string }>(`/api/candidates/${c.candidate_id}/resolve-flag`, "POST", body);
      if (res.status === "ok") { toast(okText, "success"); setCompareWith(null); onResolved(body.action === "merge_into" ? res.candidate_id : undefined); }
      else toast(res.error || "Not permitted", "error");
    } catch (e) { toast((e as Error).message, "error"); } finally { setBusy(null); }
  };

  if (!r || r.status !== "ok" || (!r.flags.length && !r.duplicates.length)) return null;
  const dup = r.duplicates.find((d) => d.candidate_id === compareWith);

  return (
    <section className="mt-5 rounded-2xl border border-amber-200 bg-amber-50/70 p-4 dark:border-amber-500/30 dark:bg-amber-500/10">
      <div className="flex items-center gap-2 font-semibold text-amber-900 dark:text-amber-100"><ShieldCheck className="h-4 w-4" />Review &amp; resolve</div>
      <p className="mt-1 text-xs text-amber-800/80 dark:text-amber-200/80">Check the resume, then resolve each item. Every decision goes to the ChangeLog and the audit log.</p>

      {r.flags.map((f) => (
        <div key={f.flag} className="mt-3 rounded-xl bg-white p-3 text-sm shadow-sm dark:bg-slate-900">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="flex min-w-0 items-start gap-2"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" />
              <div className="min-w-0"><div className="font-medium">{f.flag === "prompt_injection" ? "Prompt injection" : f.flag === "hidden_text" ? "Hidden text" : f.flag === "low_confidence" ? "Low extraction confidence" : f.flag}</div>
                <p className="text-slate-600 dark:text-slate-300">{f.explanation}</p></div></div>
            {canResolve && <button className="btn-outline shrink-0 !px-3 !py-1.5 text-xs" disabled={!!busy} onClick={() => act(f.flag, { action: "clear_flag", flag: f.flag, note: "Reviewed manually" }, "Review flag cleared")}>
              {busy === f.flag ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5" />}Clear review flag</button>}
          </div>
        </div>
      ))}
      {r.reasons.length > 0 && r.flags.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs"><span className="text-amber-900/70 dark:text-amber-100/70">Recorded when the resume was read:</span>{r.reasons.map((x) => <Chip key={x} tone="amber">{reasonLabel(x)}</Chip>)}</div>
      )}

      {r.duplicates.map((d) => (
        <div key={d.flag} className="mt-3 rounded-xl bg-white p-3 text-sm shadow-sm dark:bg-slate-900">
          <div className="font-medium">Possible duplicate of {d.candidate?.full_name || d.candidate_id}</div>
          <p className="text-slate-600 dark:text-slate-300">Same name and city as <span className="font-mono text-xs">{d.candidate_id}</span>, but a different email and phone. Compare them, then merge or keep both.</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <button className="btn-outline !px-3 !py-1.5 text-xs" onClick={() => setCompareWith(d.candidate_id)} disabled={!d.candidate}><Split className="h-3.5 w-3.5" />Compare side by side</button>
            {canResolve && <button className="btn-outline !px-3 !py-1.5 text-xs" disabled={!!busy} onClick={() => act(`distinct-${d.candidate_id}`, { action: "mark_distinct", target_candidate_id: d.candidate_id }, "Marked as a different person")}>
              {busy === `distinct-${d.candidate_id}` ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5" />}Mark as distinct</button>}
          </div>
          {!d.candidate && <p className="mt-2 text-xs text-slate-500">The suspected match no longer exists. Mark this profile as distinct to clear the flag.</p>}
        </div>
      ))}

      {dup?.candidate && (
        <Modal wide title="Compare possible duplicates" subtitle="Merging keeps the existing profile, adds this resume's skills and files to it, and removes this copy."
          onClose={() => setCompareWith(null)}
          footer={canResolve ? <>
            <button className="btn-outline" disabled={!!busy} onClick={() => act(`distinct-${dup.candidate_id}`, { action: "mark_distinct", target_candidate_id: dup.candidate_id }, "Marked as a different person")}>Mark as distinct</button>
            <button className="btn-primary" disabled={!!busy} onClick={() => act("merge", { action: "merge_into", target_candidate_id: dup.candidate_id, note: "Merged after side-by-side review" }, `Merged into ${dup.candidate!.full_name}`)}>
              {busy === "merge" ? <Loader2 className="h-4 w-4 animate-spin" /> : <GitMerge className="h-4 w-4" />}Merge profiles</button></> : undefined}>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-left text-sm">
              <thead><tr className="text-xs uppercase tracking-wide text-slate-500"><th className="w-32 py-2 pr-3 font-medium"></th>
                <th className="py-2 pr-3 font-medium">This profile <span className="font-mono normal-case">{c.candidate_id}</span></th>
                <th className="py-2 font-medium">Suspected match <span className="font-mono normal-case">{dup.candidate_id}</span></th></tr></thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {ROWS.map(([label, get]) => {
                  const a = get(c), b = get(dup.candidate!);
                  return (
                    <tr key={label}><td className="py-2.5 pr-3 text-xs font-medium text-slate-500">{label}</td>
                      <td className={cx("py-2.5 pr-3 align-top", a !== b && "text-amber-700 dark:text-amber-300")}>{a}</td>
                      <td className={cx("py-2.5 align-top", a !== b && "text-amber-700 dark:text-amber-300")}>{b}</td></tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="mt-3 text-xs text-slate-500">Highlighted rows differ.</p>
        </Modal>
      )}
    </section>
  );
}
