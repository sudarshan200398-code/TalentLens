import { FormEvent, KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ArrowRightLeft, Download, Filter, Loader2, MapPin, Search, ShieldCheck, Sparkles, UserRound, Users, X } from "lucide-react";
import { api, CandidateSummary, SearchHit, STATUSES, Suggestion } from "../lib/api";
import { can, useRole } from "../lib/role";
import { useAsync } from "../lib/useAsync";
import { Avatar, Chip, Empty, ErrorNote, PageHeader, RiskFlags, Spinner, StatusBadge, cx } from "../components/ui";
import CandidateDrawer from "../components/CandidateDrawer";
import { useToast } from "../components/Toast";

export function ExportButton({ className }: { className?: string }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true);
    try {
      const r = await api.download("/api/candidates/export", "talentlens-candidates.xlsx");
      toast(r.masked ? `Downloaded ${r.name} (contact details masked for your role)` : `Downloaded ${r.name}`, r.masked ? "info" : "success");
    } catch (e) { toast((e as Error).message, "error"); } finally { setBusy(false); }
  };
  return <button className={cx("btn-outline", className)} onClick={run} disabled={busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}Export Excel (.xlsx)</button>;
}

/** Live name / ID suggestions under the search bar (2+ characters, debounced). */
function useSuggestions(text: string, enabled: boolean) {
  const [items, setItems] = useState<Suggestion[]>([]);
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    const t = text.trim();
    if (!enabled || t.length < 2) { setItems([]); setLoading(false); return; }
    let live = true;
    setLoading(true);
    const timer = setTimeout(() => {
      api.get<{ status: string; suggestions: Suggestion[] }>(`/api/candidates/suggest?limit=8&q=${encodeURIComponent(t)}`)
        .then((r) => { if (live) setItems(r.suggestions || []); })
        .catch(() => { if (live) setItems([]); })
        .finally(() => { if (live) setLoading(false); });
    }, 200);
    return () => { live = false; clearTimeout(timer); };
  }, [text, enabled]);
  return { items, loading };
}

function BulkBar({ ids, onDone, onClear }: { ids: string[]; onDone: (r: { status: string; approval_id?: string; updated?: string[]; error?: string }, stage: string) => void; onClear: () => void }) {
  const [stage, setStage] = useState("Screening");
  const [busy, setBusy] = useState(false);
  const apply = async () => {
    setBusy(true);
    try { onDone(await api.send("/api/candidates/bulk-status", "POST", { candidate_ids: ids, stage }), stage); }
    catch (e) { onDone({ status: "error", error: (e as Error).message }, stage); } finally { setBusy(false); }
  };
  return (
    <div className="fixed inset-x-0 bottom-4 z-30 flex justify-center px-4 lg:pl-64">
      <div className="flex w-full max-w-2xl flex-wrap items-center gap-2 rounded-2xl bg-slate-900 px-4 py-3 text-white shadow-2xl ring-1 ring-white/10 dark:bg-slate-800">
        <span className="text-sm font-semibold">{ids.length} selected</span>
        <button className="rounded-lg px-2 py-1 text-xs text-slate-300 hover:bg-white/10" onClick={onClear}>Clear</button>
        <div className="flex-1" />
        <label className="flex items-center gap-2 text-sm"><span className="hidden sm:inline">Move to</span>
          <select value={stage} onChange={(e) => setStage(e.target.value)} aria-label="Target stage" className="rounded-lg border-0 bg-white/10 px-2 py-1.5 text-sm text-white focus:ring-2 focus:ring-brand-400 [&>option]:text-slate-900">
            {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
          </select></label>
        <button className="btn-primary !py-1.5" disabled={busy} onClick={apply}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowRightLeft className="h-4 w-4" />}Bulk change stage</button>
        {ids.length > 5 && <p className="w-full text-xs text-amber-300">More than 5 candidates: this will be sent to an HR admin for approval.</p>}
      </div>
    </div>
  );
}

function Highlight({ text, term }: { text: string; term: string }) {
  const i = text.toLowerCase().indexOf(term.trim().toLowerCase());
  if (!term.trim() || i < 0) return <>{text}</>;
  const j = i + term.trim().length;
  return <>{text.slice(0, i)}<mark className="rounded bg-brand-100 px-0.5 text-inherit dark:bg-brand-500/30">{text.slice(i, j)}</mark>{text.slice(j)}</>;
}

const EXAMPLES = ["Python developers in Bangalore with 5+ years", "ISTQB certified Selenium testers", "Kubernetes engineers", "candidates with a master's degree and Python"];

export default function Candidates() {
  const { role } = useRole();
  const { id } = useParams();
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") || "");
  const query = params.get("q") || "";
  const status = params.get("status") || "";
  const flagged = params.get("flagged") === "1";

  const list = useAsync(() => api.get<{ total: number; candidates: CandidateSummary[] }>("/api/candidates?limit=100"), [role]);
  const search = useAsync(() => query ? api.get<{ status: string; error?: string; count: number; results: SearchHit[]; query: Record<string, unknown> }>(`/api/candidates/search?limit=50&q=${encodeURIComponent(query)}`) : Promise.resolve(null), [query, role]);

  const byId = useMemo(() => Object.fromEntries((list.data?.candidates || []).map((c) => [c.candidate_id, c])), [list.data]);
  const rows: (CandidateSummary & { hit?: SearchHit })[] = useMemo(() => {
    let r: (CandidateSummary & { hit?: SearchHit })[] = query && search.data?.results
      ? search.data.results.map((h) => ({ ...(byId[h.candidate_id] || { ...h, skills: h.matched_skills, certifications: [], status: "New", risk_flags: [], extraction_confidence: 0 }), hit: h }))
      : list.data?.candidates || [];
    if (status) r = r.filter((c) => c.status === status);
    if (flagged) r = r.filter((c) => c.risk_flags?.length);
    return r;
  }, [query, search.data, list.data, byId, status, flagged]);

  const setParam = (k: string, v: string) => { const p = new URLSearchParams(params); if (v) p.set(k, v); else p.delete(k); setParams(p); };
  const toast = useToast();
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [banner, setBanner] = useState<{ approval_id: string; count: number; stage: string } | null>(null);
  const writable = can.write(role);
  useEffect(() => setPicked(new Set()), [role]);
  const togglePick = (cid: string) => setPicked((p) => { const n = new Set(p); if (n.has(cid)) n.delete(cid); else n.add(cid); return n; });
  const [focused, setFocused] = useState(false);
  const [active, setActive] = useState(-1);
  const boxRef = useRef<HTMLFormElement>(null);
  const sugg = useSuggestions(q, focused && q.trim() !== query);
  const showSugg = focused && q.trim().length >= 2 && q.trim() !== query;
  useEffect(() => setActive(-1), [sugg.items]);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (boxRef.current && !boxRef.current.contains(e.target as Node)) setFocused(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  const pick = (s: Suggestion) => {
    setQ(s.name); setFocused(false);
    const p = new URLSearchParams(params); p.set("q", s.name);
    nav(`/candidates/${s.candidate_id}?${p}`);
  };
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (!showSugg || !sugg.items.length) return;
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => (a + 1) % sugg.items.length); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => (a <= 0 ? sugg.items.length - 1 : a - 1)); }
    else if (e.key === "Escape") setFocused(false);
    else if (e.key === "Enter" && active >= 0) { e.preventDefault(); pick(sugg.items[active]); }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); setFocused(false); setParam("q", q.trim()); };
  const visibleIds = rows.map((c) => c.candidate_id);
  const allPicked = visibleIds.length > 0 && visibleIds.every((x) => picked.has(x));
  const toggleAll = () => setPicked((p) => { const n = new Set(p); if (allPicked) visibleIds.forEach((x) => n.delete(x)); else visibleIds.forEach((x) => n.add(x)); return n; });
  const bulkDone = (r: { status: string; approval_id?: string; updated?: string[]; error?: string }, stage: string) => {
    if (r.status === "pending_approval" && r.approval_id) { setBanner({ approval_id: r.approval_id, count: picked.size, stage }); setPicked(new Set()); }
    else if (r.status === "ok") { toast(`Moved ${r.updated?.length ?? 0} candidate(s) to ${stage}`, "success"); setPicked(new Set()); list.reload(); }
    else toast(r.error || "Not permitted", "error");
  };
  const counts = useMemo(() => {
    const m: Record<string, number> = {}; (list.data?.candidates || []).forEach((c) => (m[c.status] = (m[c.status] || 0) + 1)); return m;
  }, [list.data]);

  return (
    <>
      <PageHeader title="Candidates" subtitle={`${list.data?.total ?? "…"} profiles in the tracker. Search by name, ID or in plain English, or filter by stage.`} actions={<ExportButton />} />
      <form ref={boxRef} onSubmit={submit} className="relative z-10">
        <div className="card flex items-center gap-2 p-2">
          <Sparkles className="ml-2 h-5 w-5 shrink-0 text-brand-500" />
          <input value={q} onChange={(e) => { setQ(e.target.value); setFocused(true); }} onFocus={() => setFocused(true)} onKeyDown={onKey}
            role="combobox" aria-expanded={showSugg && sugg.items.length > 0} aria-controls="candidate-suggestions" aria-autocomplete="list"
            aria-activedescendant={active >= 0 ? `sugg-${active}` : undefined}
            placeholder="Type a name like “Ishita”, or: senior java developers in Bangalore" className="min-w-0 flex-1 bg-transparent px-2 py-2 text-sm focus:outline-none" />
          {(query || q) && <button type="button" className="btn-ghost !p-2" aria-label="Clear search" onClick={() => { setQ(""); setParam("q", ""); }}><X className="h-4 w-4" /></button>}
          <button className="btn-primary"><Search className="h-4 w-4" /><span className="hidden sm:inline">Search</span></button>
        </div>
        {showSugg && (sugg.loading || sugg.items.length > 0) && (
          <ul id="candidate-suggestions" role="listbox" className="card absolute inset-x-0 top-full mt-2 max-h-80 overflow-auto p-1.5 shadow-xl">
            {sugg.loading && !sugg.items.length ? <li className="flex items-center gap-2 px-3 py-2.5 text-sm text-slate-500"><Loader2 className="h-4 w-4 animate-spin" />Finding people…</li> :
              sugg.items.map((s, i) => (
                <li key={s.candidate_id} id={`sugg-${i}`} role="option" aria-selected={i === active}
                  onMouseDown={(e) => { e.preventDefault(); pick(s); }} onMouseEnter={() => setActive(i)}
                  className={cx("flex cursor-pointer items-center gap-3 rounded-xl px-3 py-2", i === active ? "bg-brand-50 dark:bg-brand-500/15" : "")}>
                  <Avatar name={s.name} size="sm" />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium"><Highlight text={s.name} term={q} /></div>
                    <div className="truncate text-xs text-slate-500">{s.current_role || "-"}{s.location ? ` · ${s.location}` : ""} · <span className="font-mono">{s.candidate_id}</span></div>
                  </div>
                  <StatusBadge status={s.stage} />
                </li>
              ))}
            {!sugg.loading && sugg.items.length > 0 && <li className="flex items-center gap-1.5 px-3 pb-1 pt-2 text-[11px] text-slate-400"><UserRound className="h-3 w-3" />Press Enter to run a full search instead</li>}
          </ul>
        )}
      </form>
      {!query && (
        <div className="mt-3 flex flex-wrap gap-2">
          {EXAMPLES.map((e) => <button key={e} onClick={() => { setQ(e); setParam("q", e); }} className="rounded-full border border-slate-200 bg-white px-3 py-1 text-xs text-slate-600 hover:border-brand-300 hover:text-brand-700 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300">{e}</button>)}
        </div>
      )}
      {query && search.data?.query && (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-500">
          <Filter className="h-3.5 w-3.5" />Understood as:
          {((search.data.query.skills as string[]) || []).map((s) => <Chip key={s} tone="brand">{s}</Chip>)}
          {search.data.query.location ? <Chip><MapPin className="h-3 w-3" />{String(search.data.query.location)}</Chip> : null}
          {search.data.query.min_experience_years != null ? <Chip>{String(search.data.query.min_experience_years)}+ yrs</Chip> : null}
          {search.data.query.max_experience_years != null ? <Chip>≤ {String(search.data.query.max_experience_years)} yrs</Chip> : null}
          {search.data.query.min_education_level ? <Chip>Master's or above</Chip> : null}
          {((search.data.query.certifications as string[]) || []).map((s) => <Chip key={s} tone="green">{s}</Chip>)}
        </div>
      )}

      {banner && (
        <div role="status" className="mt-4 flex flex-col gap-2 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-100 sm:flex-row sm:items-center">
          <ShieldCheck className="h-5 w-5 shrink-0" />
          <div className="flex-1"><b>Sent for HR admin approval.</b> Moving {banner.count} candidates to {banner.stage} needs approval because it is more than 5 at once. Request <span className="font-mono">{banner.approval_id}</span>.</div>
          <div className="flex gap-2"><Link to="/approvals" className="btn-outline !py-1.5">Open Approvals</Link><button className="btn-ghost !p-2" aria-label="Dismiss" onClick={() => setBanner(null)}><X className="h-4 w-4" /></button></div>
        </div>
      )}

      <div className="mt-5 flex gap-2 overflow-x-auto pb-1">
        {["", ...STATUSES].map((s) => (
          <button key={s || "all"} onClick={() => setParam("status", s)} className={cx("whitespace-nowrap rounded-xl px-3 py-1.5 text-sm font-medium transition",
            status === s ? "bg-slate-900 text-white dark:bg-white dark:text-slate-900" : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800")}>
            {s || "All"} <span className="ml-1 text-xs opacity-60">{s ? counts[s] || 0 : list.data?.total ?? ""}</span>
          </button>
        ))}
        <button onClick={() => setParam("flagged", flagged ? "" : "1")} className={cx("whitespace-nowrap rounded-xl px-3 py-1.5 text-sm font-medium", flagged ? "bg-amber-100 text-amber-800 dark:bg-amber-500/20 dark:text-amber-200" : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800")}>Flagged only</button>
      </div>

      <div className="card mt-4 overflow-hidden">
        {(list.loading && !list.data) || (query && search.loading) ? <Spinner /> :
          search.data?.status === "error" ? <div className="p-5"><ErrorNote message={search.data.error || "Search failed"} /></div> :
          list.error ? <div className="p-5"><ErrorNote message={list.error} /></div> :
          rows.length === 0 ? <Empty icon={<Users className="h-6 w-6" />} title="No candidates found" text={query ? "Try fewer filters or related skills." : "Upload resumes to populate the tracker."} /> : (
          <>
            <table className="hidden w-full text-left text-sm md:table">
              <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500 dark:bg-slate-800/50">
                <tr>{writable && <th className="w-10 py-3 pl-5"><input type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600 focus:ring-brand-500" checked={allPicked} onChange={toggleAll} aria-label="Select all visible candidates" /></th>}<th className="px-5 py-3 font-medium">Candidate</th><th className="px-3 py-3 font-medium">Experience</th><th className="px-3 py-3 font-medium">Skills</th><th className="px-3 py-3 font-medium">Status</th>{query && <th className="px-5 py-3 text-right font-medium">Relevance</th>}</tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {rows.map((c) => (
                  <tr key={c.candidate_id} onClick={() => nav(`/candidates/${c.candidate_id}?${params}`)} className={cx("cursor-pointer transition hover:bg-slate-50 dark:hover:bg-slate-800/40", picked.has(c.candidate_id) && "bg-brand-50/60 dark:bg-brand-500/10")}>
                    {writable && <td className="py-3.5 pl-5" onClick={(e) => e.stopPropagation()}><input type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600 focus:ring-brand-500" checked={picked.has(c.candidate_id)} onChange={() => togglePick(c.candidate_id)} aria-label={`Select ${c.full_name}`} /></td>}
                    <td className="px-5 py-3.5"><div className="flex items-center gap-3"><Avatar name={c.full_name} size="sm" />
                      <div className="min-w-0"><div className="font-medium">{c.full_name}</div><div className="flex items-center gap-1 text-xs text-slate-500">{c.current_title || "-"}{c.location && <><span>·</span><MapPin className="h-3 w-3" />{c.location}</>}</div>
                        <div className="mt-1"><RiskFlags flags={c.risk_flags} /></div></div></div></td>
                    <td className="px-3 py-3.5 tabular-nums">{c.total_experience_years} yrs</td>
                    <td className="px-3 py-3.5"><div className="flex max-w-xs flex-wrap gap-1">{c.skills.slice(0, 4).map((s) => <Chip key={s} tone={c.hit?.matched_skills.includes(s) ? "brand" : "slate"}>{s}</Chip>)}{c.skills.length > 4 && <span className="text-xs text-slate-400">+{c.skills.length - 4}</span>}</div></td>
                    <td className="px-3 py-3.5"><StatusBadge status={c.status} /></td>
                    {query && <td className="px-5 py-3.5 text-right"><span className="font-semibold tabular-nums">{Math.round((c.hit?.score || 0) * 100)}%</span></td>}
                  </tr>
                ))}
              </tbody>
            </table>
            <ul className="divide-y divide-slate-100 dark:divide-slate-800 md:hidden">
              {writable && <li className="flex items-center gap-3 bg-slate-50 px-4 py-2 text-xs text-slate-500 dark:bg-slate-800/50"><input type="checkbox" className="h-4 w-4 rounded border-slate-300 text-brand-600" checked={allPicked} onChange={toggleAll} aria-label="Select all visible candidates" />Select all visible</li>}
              {rows.map((c) => (
                <li key={c.candidate_id} onClick={() => nav(`/candidates/${c.candidate_id}?${params}`)} className={cx("flex gap-3 p-4", picked.has(c.candidate_id) && "bg-brand-50/60 dark:bg-brand-500/10")}>
                  {writable && <input type="checkbox" onClick={(e) => e.stopPropagation()} className="mt-2 h-4 w-4 shrink-0 rounded border-slate-300 text-brand-600" checked={picked.has(c.candidate_id)} onChange={() => togglePick(c.candidate_id)} aria-label={`Select ${c.full_name}`} />}
                  <Avatar name={c.full_name} size="sm" />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-start justify-between gap-2"><div className="font-medium">{c.full_name}</div><StatusBadge status={c.status} /></div>
                    <div className="text-xs text-slate-500">{c.current_title} · {c.total_experience_years} yrs{c.location ? ` · ${c.location}` : ""}</div>
                    <div className="mt-2 flex flex-wrap gap-1">{c.skills.slice(0, 3).map((s) => <Chip key={s}>{s}</Chip>)}</div>
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
      {writable && picked.size > 0 && !id && <BulkBar ids={[...picked]} onDone={bulkDone} onClear={() => setPicked(new Set())} />}
      {picked.size > 0 && <div className="h-24" />}
      {id && <CandidateDrawer id={id} onClose={() => nav(`/candidates?${params}`)} onChanged={() => list.reload()} onOpen={(nid) => nav(`/candidates/${nid}?${params}`)} />}
    </>
  );
}
