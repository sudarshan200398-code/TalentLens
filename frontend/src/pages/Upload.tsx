import { DragEvent, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, Cloud, Copy, FileText, Loader2, Lock, RefreshCw, ShieldAlert, UploadCloud, UserPlus, X, XCircle } from "lucide-react";
import { api, IngestResult, SyncResponse } from "../lib/api";
import { can, useRole } from "../lib/role";
import { Chip, Empty, PageHeader, cx } from "../components/ui";
import { useToast } from "../components/Toast";
import ManualProfile from "../components/ManualProfile";

const MANUAL_OK = /scanned|no candidate details|unreadable|empty|not a valid/i;

const OUTCOME: Record<string, { label: string; tone: "green" | "brand" | "amber" | "red"; icon: typeof CheckCircle2 }> = {
  created: { label: "Added", tone: "green", icon: CheckCircle2 },
  updated: { label: "Updated", tone: "brand", icon: CheckCircle2 },
  duplicate_merged: { label: "Duplicate merged", tone: "brand", icon: Copy },
  possible_duplicate: { label: "Possible duplicate", tone: "amber", icon: ShieldAlert },
  rejected: { label: "Rejected", tone: "red", icon: XCircle },
  denied: { label: "Not permitted", tone: "red", icon: Lock },
  error: { label: "Error", tone: "red", icon: XCircle },
};

export default function Upload() {
  const { role } = useRole();
  const toast = useToast();
  const [files, setFiles] = useState<File[]>([]);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState<IngestResult[]>([]);
  const input = useRef<HTMLInputElement>(null);
  const [syncing, setSyncing] = useState(false);
  const [sync, setSync] = useState<SyncResponse | null>(null);
  const [manualFor, setManualFor] = useState<string | null>(null);

  const add = (list: FileList | null) => {
    if (!list) return;
    const ok = Array.from(list).filter((f) => /\.(pdf|docx)$/i.test(f.name));
    if (ok.length < list.length) toast("Only PDF and DOCX files are accepted", "error");
    setFiles((cur) => [...cur, ...ok.filter((f) => !cur.some((c) => c.name === f.name))].slice(0, 25));
  };
  const onDrop = (e: DragEvent) => { e.preventDefault(); setDrag(false); add(e.dataTransfer.files); };

  const submit = async () => {
    setBusy(true);
    try {
      const res = await api.upload<{ results: IngestResult[] }>("/api/resumes", files);
      setResults(res.results);
      setFiles([]);
      const okCount = res.results.filter((r) => r.status === "ok").length;
      toast(`${okCount} of ${res.results.length} resume(s) processed`, okCount ? "success" : "error");
    } catch (e) { toast(String((e as Error).message), "error"); } finally { setBusy(false); }
  };

  const runSync = async () => {
    setSyncing(true);
    try {
      const r = await api.send<SyncResponse>("/api/ingest/sync", "POST");
      setSync(r);
      if (r.status !== "ok") { toast(r.error || "Sync failed", "error"); return; }
      setResults(r.results || []);
      const n = r.results?.length || 0;
      toast(n ? `Synced ${n} new file(s) from ${r.source === "sharepoint" ? "SharePoint / OneDrive" : "the inbox folder"}` : "No new resumes to sync", n ? "success" : "info");
    } catch (e) { toast((e as Error).message, "error"); } finally { setSyncing(false); }
  };

  if (!can.upload(role)) {
    return <><PageHeader title="Upload resumes" /><div className="card"><Empty icon={<Lock className="h-6 w-6" />} title="Uploading needs recruiter access" text="Sign in as a recruiter or HR admin to add resumes." /></div></>;
  }

  return (
    <>
      <PageHeader title="Upload resumes" subtitle="PDF or DOCX, up to 5 MB each and 25 files at a time. Profiles are extracted and saved to the Excel tracker." />
      <div className="grid gap-6 lg:grid-cols-5">
        <div className="lg:col-span-3">
          <div onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)} onDrop={onDrop} onClick={() => input.current?.click()}
            className={cx("card flex cursor-pointer flex-col items-center justify-center border-2 border-dashed px-6 py-14 text-center transition",
              drag ? "border-brand-400 bg-brand-50/60 dark:bg-brand-500/10" : "border-slate-200 hover:border-brand-300 dark:border-slate-700")}>
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-brand-500 to-violet-600 text-white shadow-lg shadow-brand-500/30"><UploadCloud className="h-7 w-7" /></div>
            <div className="mt-4 font-semibold">Drop resumes here or click to browse</div>
            <div className="mt-1 text-sm text-slate-500">Files are checked for type, size, macros and hidden instructions before extraction.</div>
            <input ref={input} type="file" multiple accept=".pdf,.docx" className="hidden" onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
          </div>
          {files.length > 0 && (
            <div className="card mt-4 p-4">
              <div className="mb-3 flex items-center justify-between"><span className="text-sm font-medium">{files.length} file(s) ready</span>
                <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setFiles([])}>Clear</button></div>
              <ul className="max-h-64 space-y-2 overflow-auto">
                {files.map((f) => (
                  <li key={f.name} className="flex items-center gap-3 rounded-xl bg-slate-50 px-3 py-2 dark:bg-slate-800/60">
                    <FileText className="h-4 w-4 text-brand-500" /><span className="flex-1 truncate text-sm">{f.name}</span>
                    <span className="text-xs text-slate-500">{(f.size / 1024).toFixed(0)} KB</span>
                    <button onClick={() => setFiles(files.filter((x) => x !== f))} aria-label={`Remove ${f.name}`}><X className="h-4 w-4 text-slate-400 hover:text-slate-700" /></button>
                  </li>
                ))}
              </ul>
              <button className="btn-primary mt-4 w-full" disabled={busy} onClick={submit}>{busy ? <><Loader2 className="h-4 w-4 animate-spin" />Processing…</> : <>Process {files.length} resume(s)</>}</button>
            </div>
          )}
        </div>
        <div className="space-y-4 lg:col-span-2">
          <div className="card p-5">
            <div className="flex items-start gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-sky-50 text-sky-600 dark:bg-sky-500/15 dark:text-sky-300"><Cloud className="h-5 w-5" /></div>
              <div className="min-w-0"><h3 className="font-semibold">Sync from SharePoint / OneDrive</h3>
                <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">Pull new resumes from the recruitment folder. Files already synced are skipped.</p></div>
            </div>
            <button className="btn-primary mt-4 w-full" onClick={runSync} disabled={syncing}>{syncing ? <><Loader2 className="h-4 w-4 animate-spin" />Syncing…</> : <><RefreshCw className="h-4 w-4" />Sync from SharePoint / OneDrive</>}</button>
            {sync?.status === "ok" && sync.summary && (
              <div className="mt-4 space-y-2">
                <div className="flex flex-wrap gap-1.5">
                  <Chip tone="green">{sync.summary.added} added</Chip>
                  <Chip tone="brand">{sync.summary.duplicate_merged + sync.summary.updated} merged</Chip>
                  <Chip tone="amber">{sync.summary.flagged} flagged</Chip>
                  <Chip tone="red">{sync.summary.rejected} rejected</Chip>
                  <Chip>{sync.summary.skipped} already synced</Chip>
                </div>
                <p className="break-words text-xs text-slate-500">Source: {sync.source_label}</p>
              </div>
            )}
          </div>
          <div className="card p-5">
            <h3 className="font-semibold">What happens on upload</h3>
            <ol className="mt-3 space-y-2.5 text-sm text-slate-600 dark:text-slate-300">
              {["File validated (type, magic bytes, size, macros)", "Text extracted, hidden text separated", "Scanned for prompt-injection attempts", "Profile extracted: contact, skills, experience, education", "Duplicates checked by email and phone", "Saved to the Excel tracker, Teams notified"].map((s, i) => (
                <li key={s} className="flex gap-3"><span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-brand-50 text-xs font-semibold text-brand-700 dark:bg-brand-500/15 dark:text-brand-200">{i + 1}</span>{s}</li>
              ))}
            </ol>
          </div>
        </div>
      </div>

      {results.length > 0 && (
        <div className="card mt-6 overflow-hidden">
          <div className="border-b border-slate-100 px-5 py-4 font-semibold dark:border-slate-800">Results</div>
          <ul className="divide-y divide-slate-100 dark:divide-slate-800">
            {results.map((r) => {
              const o = OUTCOME[r.outcome || r.status] || OUTCOME.error; const I = o.icon;
              return (
                <li key={r.file_name} className="flex flex-col gap-2 px-5 py-4 sm:flex-row sm:items-center">
                  <div className="flex min-w-0 flex-1 items-center gap-3">
                    <I className={cx("h-5 w-5 shrink-0", o.tone === "green" ? "text-emerald-500" : o.tone === "red" ? "text-rose-500" : o.tone === "amber" ? "text-amber-500" : "text-brand-500")} />
                    <div className="min-w-0">
                      <div className="truncate text-sm font-medium">{r.full_name || r.file_name}</div>
                      <div className="truncate text-xs text-slate-500">{r.file_name}{r.error ? ` · ${r.error}` : ""}{r.match_reason ? ` · matched on ${r.match_reason}` : ""}</div>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {r.warnings?.filter((w) => w.startsWith("prompt_injection") || w.includes("hidden")).length || r.profile?.risk_flags?.some((f) => f === "prompt_injection" || f === "hidden_text") ? <Chip tone="amber">Flagged for review</Chip> : null}
                    <Chip tone={o.tone}>{o.label}</Chip>
                    {r.candidate_id && <Link className="text-sm font-medium text-brand-600 hover:underline" to={`/candidates/${r.candidate_id}`}>Open</Link>}
                    {!r.candidate_id && (r.outcome || r.status) === "rejected" && MANUAL_OK.test(r.error || "") && (
                      <button className="btn-outline !px-3 !py-1.5 text-xs" onClick={() => setManualFor(r.file_name)}><UserPlus className="h-3.5 w-3.5" />Create profile manually</button>)}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {manualFor && <ManualProfile sourceFile={manualFor} onClose={() => setManualFor(null)}
        onCreated={(id, name) => { setResults((rs) => rs.map((x) => x.file_name === manualFor ? { ...x, status: "ok", outcome: "created", candidate_id: id, full_name: name, error: undefined } : x)); setManualFor(null); }} />}
    </>
  );
}
