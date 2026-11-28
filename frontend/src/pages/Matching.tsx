import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Briefcase, CheckCircle2, ClipboardPaste, Loader2, Lock, MapPin, Star, XCircle } from "lucide-react";
import { api, Job, MatchResult } from "../lib/api";
import { can, useRole } from "../lib/role";
import { useAsync } from "../lib/useAsync";
import { Avatar, Bar, Chip, Empty, ErrorNote, PageHeader, RiskFlags, ScoreRing, Spinner, cx } from "../components/ui";
import { useToast } from "../components/Toast";

const COMPONENTS: [keyof MatchResult["breakdown"], string, number][] = [
  ["skills", "Skills", 45], ["experience", "Experience", 20], ["education", "Education", 10], ["location", "Location", 10], ["semantic", "Profile relevance", 10], ["certifications", "Certifications", 5],
];

export default function Matching() {
  const { role } = useRole();
  const toast = useToast();
  const jobs = useAsync(() => api.get<{ status: string; jobs: Job[] }>("/api/jds"), [role]);
  const [mode, setMode] = useState<"stored" | "paste">("stored");
  const [selected, setSelected] = useState<string>("");
  const [jdText, setJdText] = useState("");
  const [topK, setTopK] = useState(5);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<{ title: string; results: MatchResult[]; error?: string } | null>(null);

  useEffect(() => { if (!selected && jobs.data?.jobs?.length) setSelected(jobs.data.jobs[0].jd_id); }, [jobs.data, selected]);
  useEffect(() => { if (mode === "stored" && selected && can.match(role)) run(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [selected, topK, role, mode]);

  async function run() {
    setBusy(true);
    try {
      const r = mode === "stored"
        ? await api.get<{ status: string; jd?: { title: string }; results: MatchResult[]; error?: string }>(`/api/jds/${selected}/matches?top_k=${topK}`)
        : await api.send<{ status: string; parsed_jd?: { title: string }; results: MatchResult[]; error?: string }>("/api/jds/match-text", "POST", { jd_text: jdText, top_k: topK });
      if (r.status !== "ok") setRes({ title: "", results: [], error: r.error || "Not permitted" });
      else setRes({ title: ("jd" in r && r.jd?.title) || ("parsed_jd" in r && r.parsed_jd?.title) || "Job description", results: r.results });
    } catch (e) { setRes({ title: "", results: [], error: String((e as Error).message) }); } finally { setBusy(false); }
  }

  const shortlist = async (m: MatchResult) => {
    const r = await api.send<{ status: string; error?: string }>(`/api/candidates/${m.candidate_id}/status`, "PATCH", { status: "Shortlisted" });
    toast(r.status === "ok" ? `${m.full_name} shortlisted` : r.error || "Not permitted", r.status === "ok" ? "success" : "error");
  };

  if (!can.match(role)) return <><PageHeader title="Job matching" /><div className="card"><Empty icon={<Lock className="h-6 w-6" />} title="Matching isn't available for viewers" text="Sign in as a recruiter, hiring manager or HR admin to rank candidates." /></div></>;
  const job = jobs.data?.jobs.find((j) => j.jd_id === selected);

  return (
    <>
      <PageHeader title="Job matching" subtitle="Rank candidates against a job description. Every score is explained component by component." />
      <div className="grid gap-6 lg:grid-cols-[340px,1fr]">
        <div className="space-y-4">
          <div className="card flex p-1">
            {(["stored", "paste"] as const).map((m) => <button key={m} onClick={() => setMode(m)} className={cx("flex-1 rounded-xl px-3 py-2 text-sm font-medium transition", mode === m ? "bg-brand-600 text-white shadow" : "text-slate-600 dark:text-slate-300")}>{m === "stored" ? "Open roles" : "Paste a JD"}</button>)}
          </div>
          {mode === "stored" ? (
            jobs.loading ? <Spinner /> : jobs.error ? <ErrorNote message={jobs.error} /> : (
              <div className="space-y-2">
                {jobs.data?.jobs.map((j) => (
                  <button key={j.jd_id} onClick={() => setSelected(j.jd_id)} className={cx("card w-full p-4 text-left transition hover:border-brand-300", selected === j.jd_id && "!border-brand-500 ring-4 ring-brand-100 dark:ring-brand-900")}>
                    <div className="flex items-start justify-between gap-2"><div className="font-medium leading-snug">{j.title}</div><span className="text-xs text-slate-400">{j.jd_id}</span></div>
                    <div className="mt-1 flex items-center gap-2 text-xs text-slate-500"><MapPin className="h-3 w-3" />{j.location || "Any"} · {j.min_experience_years}+ yrs</div>
                    <div className="mt-2 flex flex-wrap gap-1">{j.required_skills.map((s) => <Chip key={s}>{s}</Chip>)}</div>
                  </button>
                ))}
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
        </div>

        <div>
          <div className="mb-3 flex items-center justify-between gap-3">
            <div className="min-w-0"><div className="truncate font-semibold">{res?.title || job?.title || "Results"}</div><div className="text-xs text-slate-500">Decision support only. Review profiles before shortlisting.</div></div>
            <select value={topK} onChange={(e) => setTopK(Number(e.target.value))} className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900" aria-label="Number of results">
              {[3, 5, 10, 20].map((n) => <option key={n} value={n}>Top {n}</option>)}
            </select>
          </div>
          {busy ? <div className="card"><Spinner label="Scoring candidates" /></div> : res?.error ? <ErrorNote message={res.error} /> : !res ? <div className="card"><Empty icon={<Briefcase className="h-6 w-6" />} title="Pick a role" text="Choose an open role or paste a job description." /></div> : res.results.length === 0 ? <div className="card"><Empty icon={<Briefcase className="h-6 w-6" />} title="No matches" /></div> : (
            <div className="space-y-3">
              {res.results.map((m, i) => (
                <article key={m.candidate_id} className="card p-5">
                  <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
                    <div className="flex flex-1 items-center gap-3">
                      <div className="flex h-7 w-7 items-center justify-center rounded-full bg-slate-100 text-xs font-bold text-slate-600 dark:bg-slate-800 dark:text-slate-300">{i + 1}</div>
                      <Avatar name={m.full_name} />
                      <div className="min-w-0"><Link to={`/candidates/${m.candidate_id}`} className="font-semibold hover:text-brand-600">{m.full_name}</Link><div className="text-xs text-slate-400">{m.candidate_id}</div><div className="mt-1"><RiskFlags flags={m.risk_flags} /></div></div>
                    </div>
                    <div className="flex items-center gap-3"><ScoreRing score={m.score} />
                      {can.write(role) && <button className="btn-outline !px-3" onClick={() => shortlist(m)}><Star className="h-4 w-4" />Shortlist</button>}</div>
                  </div>
                  <div className="mt-4 grid gap-x-6 gap-y-2.5 sm:grid-cols-3">
                    {COMPONENTS.map(([k, label, w]) => (
                      <div key={k}><div className="mb-1 flex justify-between text-xs"><span className="text-slate-500">{label} <span className="text-slate-400">({w}%)</span></span><span className="font-medium tabular-nums">{Math.round(m.breakdown[k] * 100)}%</span></div>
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
    </>
  );
}
