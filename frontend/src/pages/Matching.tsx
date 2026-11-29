import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Archive, ArchiveRestore, Briefcase, CheckCircle2, ChevronDown, ClipboardPaste, Columns3, Globe2, Loader2, Lock, MapPin, Pencil, Plus, RotateCcw, SlidersHorizontal, Star, XCircle } from "lucide-react";
import { api, CandidateDetail, JobFull, MatchResult } from "../lib/api";
import { can, useRole } from "../lib/role";
import { useAsync } from "../lib/useAsync";
import { Avatar, Bar, Chip, Empty, ErrorNote, Modal, PageHeader, RiskFlags, ScoreRing, Spinner, cx } from "../components/ui";
import JDEditor from "../components/JDEditor";
import { useToast } from "../components/Toast";

type WeightKey = "skills" | "experience" | "education" | "location" | "relevance" | "certifications";
type Weights = Record<WeightKey, number>;
const DEFAULT_WEIGHTS: Weights = { skills: 45, experience: 20, education: 10, location: 10, relevance: 10, certifications: 5 };
const REMOTE_PRESET: Weights = { skills: 55, experience: 20, education: 10, location: 0, relevance: 10, certifications: 5 };
const COMPONENTS: [keyof MatchResult["breakdown"], string, WeightKey][] = [
  ["skills", "Skills", "skills"], ["experience", "Experience", "experience"], ["education", "Education", "education"], ["location", "Location", "location"], ["semantic", "Relevance", "relevance"], ["certifications", "Certifications", "certifications"],
];
const sameWeights = (a: Weights, b: Weights) => COMPONENTS.every(([, , k]) => a[k] === b[k]);

/** Move one weight and spread the difference over the others (in proportion) so the total stays at 100. */
function rebalance(w: Weights, key: WeightKey, value: number): Weights {
  const v = Math.max(0, Math.min(100, Math.round(value)));
  const others = COMPONENTS.map(([, , k]) => k).filter((k) => k !== key);
  const pool = others.reduce((t, k) => t + w[k], 0);
  const target = 100 - v;
  const next: Weights = { ...w, [key]: v };
  let given = 0;
  others.forEach((k) => { next[k] = Math.floor(pool ? (w[k] / pool) * target : target / others.length); given += next[k]; });
  // hand out the rounding remainder to the largest remaining weights first
  const order = [...others].sort((a, b) => (pool ? w[b] - w[a] : 0));
  for (let i = 0; given < target; i = (i + 1) % order.length) { next[order[i]] += 1; given += 1; }
  return next;
}

function WeightsPanel({ weights, onChange }: { weights: Weights; onChange: (w: Weights) => void }) {
  const [open, setOpen] = useState(false);
  const custom = !sameWeights(weights, DEFAULT_WEIGHTS);
  const total = COMPONENTS.reduce((t, [, , k]) => t + weights[k], 0);
  return (
    <div className="card">
      <button className="flex w-full items-center justify-between gap-2 p-4 text-left" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className="flex items-center gap-2 text-sm font-medium"><SlidersHorizontal className="h-4 w-4 text-brand-600" />Adjust scoring weights</span>
        <span className="flex items-center gap-2">{custom && <Chip tone="amber">Custom</Chip>}<ChevronDown className={cx("h-4 w-4 text-slate-400 transition", open && "rotate-180")} /></span>
      </button>
      {open && (
        <div className="border-t border-slate-100 p-4 dark:border-slate-800">
          <div className="space-y-3">
            {COMPONENTS.map(([, label, k]) => (
              <label key={k} className="block">
                <div className="mb-1 flex justify-between text-xs"><span className="text-slate-600 dark:text-slate-300">{label}</span><span className="font-semibold tabular-nums">{weights[k]}%</span></div>
                <input type="range" min={0} max={100} step={1} value={weights[k]} aria-label={`${label} weight`}
                  onChange={(e) => onChange(rebalance(weights, k, Number(e.target.value)))} className="w-full accent-brand-600" />
              </label>
            ))}
          </div>
          <div className={cx("mt-3 flex items-center gap-1.5 text-xs", total === 100 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600")}>
            <CheckCircle2 className="h-3.5 w-3.5" />Total {total}%{total === 100 ? " · the other weights adjust automatically" : ""}</div>
          <div className="mt-3 flex flex-wrap gap-2">
            <button className="btn-outline !px-3 !py-1.5 text-xs" onClick={() => onChange(REMOTE_PRESET)}><Globe2 className="h-3.5 w-3.5" />Remote role preset</button>
            <button className="btn-ghost !px-3 !py-1.5 text-xs" disabled={!custom} onClick={() => onChange(DEFAULT_WEIGHTS)}><RotateCcw className="h-3.5 w-3.5" />Reset defaults</button>
          </div>
          <p className="mt-2 text-xs text-slate-500">Applies to this session only. The remote preset ignores location and gives its 10% to skills.</p>
        </div>
      )}
    </div>
  );
}


function CompareModal({ items, jdTitle, weights, onClose }: { items: MatchResult[]; jdTitle: string; weights: Weights; onClose: () => void }) {
  const details = useAsync(() => Promise.all(items.map((m) => api.get<{ status: string; candidate?: CandidateDetail }>(`/api/candidates/${m.candidate_id}`).then((r) => r.candidate).catch(() => undefined))), [items.map((m) => m.candidate_id).join(",")]);
  const best = (vals: number[]) => Math.max(...vals);
  const scoreRow = (label: string, get: (m: MatchResult) => number, weight?: number) => {
    const vals = items.map(get); const top = best(vals);
    return (
      <tr key={label}><th scope="row" className="py-2.5 pr-3 text-left text-xs font-medium text-slate-500">{label}{weight !== undefined ? <span className="text-slate-400"> ({weight}%)</span> : null}</th>
        {items.map((m, i) => (
          <td key={m.candidate_id} className="px-3 py-2.5 align-top">
            <div className="flex items-center gap-2"><span className={cx("w-10 text-sm tabular-nums", vals[i] === top && items.length > 1 ? "font-semibold text-emerald-600 dark:text-emerald-400" : "")}>{label === "Overall score" ? vals[i].toFixed(1) : `${Math.round(vals[i] * 100)}%`}</span>
              {label !== "Overall score" && <div className="flex-1"><Bar value={vals[i]} color={vals[i] >= 0.75 ? "bg-emerald-500" : vals[i] >= 0.4 ? "bg-brand-500" : "bg-amber-400"} /></div>}</div>
          </td>
        ))}</tr>
    );
  };
  const textRow = (label: string, render: (m: MatchResult, c?: CandidateDetail) => React.ReactNode) => (
    <tr key={label}><th scope="row" className="py-2.5 pr-3 text-left align-top text-xs font-medium text-slate-500">{label}</th>
      {items.map((m, i) => <td key={m.candidate_id} className="px-3 py-2.5 align-top text-sm">{render(m, details.data?.[i])}</td>)}</tr>
  );
  return (
    <Modal wide title="Compare candidates" subtitle={`For ${jdTitle}. The best value in each row is highlighted.`} onClose={onClose}>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] table-fixed">
          <colgroup><col className="w-36" />{items.map((m) => <col key={m.candidate_id} />)}</colgroup>
          <thead><tr><th />{items.map((m) => (
            <th key={m.candidate_id} className="px-3 pb-3 text-left align-bottom"><div className="flex items-center gap-2"><Avatar name={m.full_name} size="sm" />
              <div className="min-w-0"><div className="truncate text-sm font-semibold">{m.full_name}</div><div className="truncate font-mono text-[11px] font-normal text-slate-400">{m.candidate_id}</div></div></div></th>))}</tr></thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {scoreRow("Overall score", (m) => m.score)}
            {COMPONENTS.map(([k, label, w]) => scoreRow(label, (m) => m.breakdown[k], weights[w]))}
            {textRow("Experience", (_m, c) => c ? `${c.total_experience_years} yrs${c.current_title ? ` · ${c.current_title}` : ""}` : "…")}
            {textRow("Location", (_m, c) => c ? c.location || "-" : "…")}
            {textRow("Education", (_m, c) => c ? (c.education[0]?.degree || "-") : "…")}
            {textRow("Matched skills", (m) => <div className="flex flex-wrap gap-1">{[...new Set(m.matched_skills)].map((x) => <Chip key={x} tone="green">{x}</Chip>)}{!m.matched_skills.length && "-"}</div>)}
            {textRow("Missing skills", (m) => <div className="flex flex-wrap gap-1">{[...new Set(m.missing_skills)].map((x) => <Chip key={x} tone="red">{x}</Chip>)}{!m.missing_skills.length && <span className="text-emerald-600">None</span>}</div>)}
            {textRow("Certifications", (_m, c) => c ? (c.certifications.join(", ") || "-") : "…")}
            {textRow("Review flags", (m) => m.risk_flags.length ? <RiskFlags flags={m.risk_flags} /> : <span className="text-slate-400">None</span>)}
            {textRow("Why", (m) => <span className="text-slate-600 dark:text-slate-300">{m.explanation}</span>)}
          </tbody>
        </table>
      </div>
    </Modal>
  );
}

export default function Matching() {
  const { role } = useRole();
  const toast = useToast();
  const writable = can.write(role);
  const jobs = useAsync(() => api.get<{ status: string; jobs: JobFull[] }>(`/api/jds?full=true&include_archived=${writable}`), [role]);
  const [editing, setEditing] = useState<JobFull | "new" | null>(null);
  const [confirmArchive, setConfirmArchive] = useState(false);
  const [showArchived, setShowArchived] = useState(false);
  const [compare, setCompare] = useState<string[]>([]);
  const [comparing, setComparing] = useState(false);
  const [mode, setMode] = useState<"stored" | "paste">("stored");
  const [selected, setSelected] = useState<string>("");
  const [jdText, setJdText] = useState("");
  const [topK, setTopK] = useState(5);
  const [weights, setWeights] = useState<Weights>(DEFAULT_WEIGHTS);
  const [applied, setApplied] = useState<Weights>(DEFAULT_WEIGHTS);
  useEffect(() => { const t = setTimeout(() => setApplied(weights), 350); return () => clearTimeout(t); }, [weights]);
  const weightKey = COMPONENTS.map(([, , k]) => applied[k]).join("-");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<{ title: string; results: MatchResult[]; weights?: Weights; error?: string } | null>(null);

  const openJobs = (jobs.data?.jobs || []).filter((j) => j.status !== "archived");
  const archivedJobs = (jobs.data?.jobs || []).filter((j) => j.status === "archived");
  useEffect(() => { if ((!selected || !openJobs.some((j) => j.jd_id === selected)) && openJobs.length) setSelected(openJobs[0].jd_id); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [jobs.data]);
  useEffect(() => { setCompare([]); setConfirmArchive(false); }, [selected, mode]);
  const toggleCompare = (id: string) => setCompare((c) => c.includes(id) ? c.filter((x) => x !== id) : c.length >= 3 ? c : [...c, id]);
  const archive = async (j: JobFull, restore = false) => {
    const r = restore ? await api.send<{ status: string; error?: string }>(`/api/jds/${j.jd_id}/restore`, "POST")
      : await api.send<{ status: string; error?: string }>(`/api/jds/${j.jd_id}`, "DELETE");
    if (r.status === "ok") { toast(restore ? `${j.title} reopened` : `${j.title} archived`, "success"); setConfirmArchive(false); jobs.reload(); }
    else toast(r.error || "Not permitted", "error");
  };
  useEffect(() => { if (mode === "stored" && selected && can.match(role)) run(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [selected, topK, role, mode, weightKey]);
  useEffect(() => { if (mode === "paste" && res && jdText.trim()) run(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [weightKey]);

  async function run() {
    setBusy(true);
    try {
      const body: Record<string, unknown> = mode === "stored" ? { jd_id: selected, top_k: topK } : { jd_text: jdText, top_k: topK };
      if (!sameWeights(applied, DEFAULT_WEIGHTS)) body.weights = applied;
      const r = await api.send<{ status: string; jd?: { title: string }; results: MatchResult[]; weights?: Weights; error?: string }>("/api/match", "POST", body);
      if (r.status !== "ok") setRes({ title: "", results: [], error: r.error || "Not permitted" });
      else setRes({ title: r.jd?.title || "Job description", results: r.results, weights: r.weights || applied });
    } catch (e) { setRes({ title: "", results: [], error: String((e as Error).message) }); } finally { setBusy(false); }
  }

  const shortlist = async (m: MatchResult) => {
    const r = await api.send<{ status: string; error?: string }>(`/api/candidates/${m.candidate_id}/status`, "PATCH", { status: "Shortlisted" });
    toast(r.status === "ok" ? `${m.full_name} shortlisted` : r.error || "Not permitted", r.status === "ok" ? "success" : "error");
  };

  if (!can.match(role)) return <><PageHeader title="Job matching" /><div className="card"><Empty icon={<Lock className="h-6 w-6" />} title="Matching isn't available for viewers" text="Sign in as a recruiter, hiring manager or HR admin to rank candidates." /></div></>;
  const job = jobs.data?.jobs.find((j) => j.jd_id === selected);
  const compareItems = (res?.results || []).filter((m) => compare.includes(m.candidate_id));

  return (
    <>
      <PageHeader title="Job matching" subtitle="Rank candidates against a job description. Every score is explained component by component."
        actions={writable ? <button className="btn-primary" onClick={() => setEditing("new")}><Plus className="h-4 w-4" />Create new JD</button> : undefined} />
      <div className="grid gap-6 lg:grid-cols-[340px,1fr]">
        <div className="space-y-4">
          <div className="card flex p-1">
            {(["stored", "paste"] as const).map((m) => <button key={m} onClick={() => setMode(m)} className={cx("flex-1 rounded-xl px-3 py-2 text-sm font-medium transition", mode === m ? "bg-brand-600 text-white shadow" : "text-slate-600 dark:text-slate-300")}>{m === "stored" ? "Open roles" : "Paste a JD"}</button>)}
          </div>
          {mode === "stored" ? (
            jobs.loading ? <Spinner /> : jobs.error ? <ErrorNote message={jobs.error} /> : (
              <div className="space-y-2">
                {openJobs.map((j) => (
                  <div key={j.jd_id} className={cx("card overflow-hidden transition hover:border-brand-300", selected === j.jd_id && "!border-brand-500 ring-4 ring-brand-100 dark:ring-brand-900")}>
                    <button onClick={() => setSelected(j.jd_id)} className="w-full p-4 text-left">
                      <div className="flex items-start justify-between gap-2"><div className="font-medium leading-snug">{j.title}</div><span className="text-xs text-slate-400">{j.jd_id}</span></div>
                      <div className="mt-1 flex flex-wrap items-center gap-x-2 text-xs text-slate-500"><MapPin className="h-3 w-3" />{j.location || "Any"}{j.remote_ok ? " · remote OK" : ""} · {j.min_experience_years}+ yrs{j.department ? ` · ${j.department}` : ""}</div>
                      <div className="mt-2 flex flex-wrap gap-1">{j.required_skills.map((s) => <Chip key={s}>{s}</Chip>)}</div>
                    </button>
                    {writable && selected === j.jd_id && (
                      <div className="flex flex-wrap items-center gap-1 border-t border-slate-100 px-3 py-2 dark:border-slate-800">
                        {!confirmArchive ? <>
                          <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setEditing(j)}><Pencil className="h-3.5 w-3.5" />Edit</button>
                          <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setConfirmArchive(true)}><Archive className="h-3.5 w-3.5" />Archive</button>
                        </> : <>
                          <span className="text-xs text-slate-600 dark:text-slate-300">Archive this role? It leaves the open list and the assistant.</span>
                          <button className="btn !px-2 !py-1 bg-rose-600 text-xs text-white hover:bg-rose-700" onClick={() => archive(j)}>Archive</button>
                          <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => setConfirmArchive(false)}>Cancel</button>
                        </>}
                      </div>
                    )}
                  </div>
                ))}
                {writable && archivedJobs.length > 0 && (
                  <div className="pt-2">
                    <button className="text-xs font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300" onClick={() => setShowArchived(!showArchived)}>{showArchived ? "Hide" : "Show"} archived ({archivedJobs.length})</button>
                    {showArchived && <ul className="mt-2 space-y-1.5">{archivedJobs.map((j) => (
                      <li key={j.jd_id} className="flex items-center gap-2 rounded-xl border border-dashed border-slate-200 px-3 py-2 text-sm dark:border-slate-700">
                        <span className="min-w-0 flex-1 truncate text-slate-500">{j.title} <span className="text-xs">{j.jd_id}</span></span>
                        <button className="btn-ghost !px-2 !py-1 text-xs" onClick={() => archive(j, true)}><ArchiveRestore className="h-3.5 w-3.5" />Restore</button>
                      </li>))}</ul>}
                  </div>
                )}
              </div>
            )
          ) : (
            <div className="card p-4">
              <label className="label" htmlFor="jd">Job description</label>
              <textarea id="jd" value={jdText} onChange={(e) => setJdText(e.target.value)} rows={12} className="input mt-2 resize-y font-mono text-xs"
                placeholder={"Senior Data Engineer\nLocation: Pune\nMust have 4+ years with Python, Spark and SQL.\nNice to have: Databricks, Azure"} />
              <button className="btn-primary mt-3 w-full" disabled={!jdText.trim() || busy} onClick={run}><ClipboardPaste className="h-4 w-4" />Find matches</button>
            </div>
          )}
          <WeightsPanel weights={weights} onChange={setWeights} />
        </div>

        <div>
          <div className="mb-3 flex items-center justify-between gap-3">
            <div className="min-w-0"><div className="truncate font-semibold">{res?.title || job?.title || "Results"}</div><div className="text-xs text-slate-500">Decision support only. Review profiles before shortlisting.{res?.weights && !sameWeights(res.weights, DEFAULT_WEIGHTS) ? <span className="ml-1 font-medium text-amber-700 dark:text-amber-300">Custom weights in use.</span> : null}</div></div>
            <select value={topK} onChange={(e) => setTopK(Number(e.target.value))} className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900" aria-label="Number of results">
              {[3, 5, 10, 20].map((n) => <option key={n} value={n}>Top {n}</option>)}
            </select>
          </div>
          {busy ? <div className="card"><Spinner label="Scoring candidates" /></div> : res?.error ? <ErrorNote message={res.error} /> : !res ? <div className="card"><Empty icon={<Briefcase className="h-6 w-6" />} title="Pick a role" text="Choose an open role or paste a job description." /></div> : res.results.length === 0 ? <div className="card"><Empty icon={<Briefcase className="h-6 w-6" />} title="No matches yet" text="Upload resumes to rank candidates for this role." /></div> : (
            <div className="space-y-3">
              {res.results.map((m, i) => (
                <article key={m.candidate_id} className="card p-5">
                  <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
                    <div className="flex flex-1 items-center gap-3">
                      <div className="flex h-7 w-7 items-center justify-center rounded-full bg-slate-100 text-xs font-bold text-slate-600 dark:bg-slate-800 dark:text-slate-300">{i + 1}</div>
                      <Avatar name={m.full_name} />
                      <div className="min-w-0"><Link to={`/candidates/${m.candidate_id}`} className="font-semibold hover:text-brand-600">{m.full_name}</Link><div className="text-xs text-slate-400">{m.candidate_id}</div><div className="mt-1"><RiskFlags flags={m.risk_flags} /></div></div>
                    </div>
                    <div className="flex items-center gap-3">
                      <label className={cx("flex cursor-pointer items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-medium", compare.includes(m.candidate_id) ? "bg-brand-50 text-brand-700 dark:bg-brand-500/15 dark:text-brand-200" : "text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800", !compare.includes(m.candidate_id) && compare.length >= 3 && "opacity-40")}>
                        <input type="checkbox" className="h-3.5 w-3.5 rounded border-slate-300 text-brand-600" checked={compare.includes(m.candidate_id)} disabled={!compare.includes(m.candidate_id) && compare.length >= 3} onChange={() => toggleCompare(m.candidate_id)} />Compare</label>
                      <ScoreRing score={m.score} />
                      {can.write(role) && <button className="btn-outline !px-3" onClick={() => shortlist(m)}><Star className="h-4 w-4" />Shortlist</button>}</div>
                  </div>
                  <div className="mt-4 grid gap-x-6 gap-y-2.5 sm:grid-cols-3">
                    {COMPONENTS.map(([k, label, w]) => (
                      <div key={k}><div className="mb-1 flex justify-between text-xs"><span className="text-slate-500">{label} <span className="text-slate-400">({(res.weights || DEFAULT_WEIGHTS)[w]}%)</span></span><span className="font-medium tabular-nums">{Math.round(m.breakdown[k] * 100)}%</span></div>
                        <Bar value={m.breakdown[k]} color={m.breakdown[k] >= 0.75 ? "bg-emerald-500" : m.breakdown[k] >= 0.4 ? "bg-brand-500" : "bg-amber-400"} /></div>
                    ))}
                  </div>
                  <div className="mt-4 flex flex-wrap gap-1.5">
                    {[...new Set(m.matched_skills)].map((s) => <Chip key={s} tone="green"><CheckCircle2 className="h-3 w-3" />{s}</Chip>)}
                    {[...new Set(m.missing_skills)].map((s) => <Chip key={s} tone="red"><XCircle className="h-3 w-3" />{s}</Chip>)}
                  </div>
                  <p className="mt-3 text-sm text-slate-600 dark:text-slate-300">{m.explanation}</p>
                </article>
              ))}
            </div>
          )}
          {busy && <Loader2 className="hidden" />}
        </div>
      </div>
      {compare.length > 0 && !comparing && (
        <div className="fixed inset-x-0 bottom-4 z-30 flex justify-center px-4 lg:pl-64">
          <div className="flex items-center gap-3 rounded-2xl bg-slate-900 px-4 py-3 text-white shadow-2xl dark:bg-slate-800">
            <span className="text-sm">{compare.length} of 3 selected{compare.length < 2 ? " · pick at least 2" : ""}</span>
            <button className="rounded-lg px-2 py-1 text-xs text-slate-300 hover:bg-white/10" onClick={() => setCompare([])}>Clear</button>
            <button className="btn-primary !py-1.5" disabled={compare.length < 2} onClick={() => setComparing(true)}><Columns3 className="h-4 w-4" />Compare selected</button>
          </div>
        </div>
      )}
      {comparing && compareItems.length >= 2 && <CompareModal items={compareItems} jdTitle={res?.title || "this role"} weights={res?.weights || DEFAULT_WEIGHTS} onClose={() => setComparing(false)} />}
      {editing && <JDEditor jd={editing === "new" ? undefined : editing} onClose={() => setEditing(null)}
        onSaved={(jd) => { toast(editing === "new" ? `Created ${jd.jd_id}: ${jd.title}` : `Saved ${jd.jd_id}`, "success"); setEditing(null); setMode("stored"); setSelected(jd.jd_id); jobs.reload(); if (jd.jd_id === selected) run(); }} />}
    </>
  );
}
