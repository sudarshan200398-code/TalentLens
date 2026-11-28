import { Link } from "react-router-dom";
import { AlertTriangle, ArrowRight, Briefcase, Clock, ShieldCheck, Users } from "lucide-react";
import { api, Dashboard as D, STATUSES } from "../lib/api";
import { useRole } from "../lib/role";
import { useAsync } from "../lib/useAsync";
import { Avatar, Bar, Empty, ErrorNote, PageHeader, Spinner, StatusBadge, cx } from "../components/ui";
import { ExportButton } from "./Candidates";

const STATUS_COLORS: Record<string, string> = {
  New: "bg-sky-400", Screening: "bg-amber-400", Shortlisted: "bg-brand-500", Interview: "bg-violet-500",
  Offer: "bg-teal-500", Hired: "bg-emerald-500", Rejected: "bg-rose-400", "On Hold": "bg-slate-400",
};

function Kpi({ icon: Icon, label, value, tone, to }: { icon: typeof Users; label: string; value: number | string; tone: string; to: string }) {
  return (
    <Link to={to} className="card group flex items-center gap-4 p-5 transition hover:-translate-y-0.5 hover:shadow-lg">
      <div className={cx("flex h-12 w-12 items-center justify-center rounded-2xl", tone)}><Icon className="h-6 w-6" /></div>
      <div className="flex-1"><div className="text-sm text-slate-500 dark:text-slate-400">{label}</div><div className="text-2xl font-semibold tabular-nums">{value}</div></div>
      <ArrowRight className="h-4 w-4 text-slate-300 transition group-hover:translate-x-1 group-hover:text-brand-500" />
    </Link>
  );
}

function ago(ts: string) {
  const s = (Date.now() - new Date(ts).getTime()) / 1000;
  if (s < 60) return "just now"; if (s < 3600) return `${Math.floor(s / 60)}m ago`; if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

export default function Dashboard() {
  const { role } = useRole();
  const { data, error, loading } = useAsync(() => api.get<D>("/api/dashboard"), [role]);
  if (loading && !data) return <Spinner />;
  if (error) return <ErrorNote message={error} />;
  if (!data) return null;
  const total = data.total_candidates || 1;
  const maxSkill = Math.max(1, ...Object.values(data.top_skills));
  const maxExp = Math.max(1, ...Object.values(data.experience_bands));

  return (
    <>
      <PageHeader title="Recruitment overview" subtitle="Live view of the candidate repository in the Excel tracker." actions={<ExportButton />} />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Kpi icon={Users} label="Candidates" value={data.total_candidates} tone="bg-brand-50 text-brand-600 dark:bg-brand-500/15 dark:text-brand-200" to="/candidates" />
        <Kpi icon={Briefcase} label="Open job descriptions" value={data.jobs} tone="bg-violet-50 text-violet-600 dark:bg-violet-500/15 dark:text-violet-300" to="/matching" />
        <Kpi icon={AlertTriangle} label="Flagged for review" value={data.flagged_for_review} tone="bg-amber-50 text-amber-600 dark:bg-amber-500/15 dark:text-amber-300" to="/candidates?flagged=1" />
        <Kpi icon={ShieldCheck} label="Pending approvals" value={data.pending_approvals} tone="bg-emerald-50 text-emerald-600 dark:bg-emerald-500/15 dark:text-emerald-300" to="/approvals" />
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-3">
        <section className="card p-6 xl:col-span-2">
          <h2 className="font-semibold">Pipeline</h2>
          <p className="text-sm text-slate-500">Candidates by status</p>
          <div className="mt-5 flex h-3 overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800">
            {STATUSES.filter((s) => data.by_status[s]).map((s) => (
              <div key={s} className={STATUS_COLORS[s]} style={{ width: `${(data.by_status[s] / total) * 100}%` }} title={`${s}: ${data.by_status[s]}`} />
            ))}
          </div>
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {STATUSES.map((s) => (
              <div key={s} className="rounded-xl border border-slate-100 p-3 dark:border-slate-800">
                <div className="flex items-center gap-2 text-xs text-slate-500"><span className={cx("h-2 w-2 rounded-full", STATUS_COLORS[s])} />{s}</div>
                <div className="mt-1 text-lg font-semibold tabular-nums">{data.by_status[s] || 0}</div>
              </div>
            ))}
          </div>
        </section>

        <section className="card p-6">
          <h2 className="font-semibold">Experience</h2>
          <p className="text-sm text-slate-500">Years of experience</p>
          <div className="mt-6 flex h-40 items-end gap-3">
            {Object.entries(data.experience_bands).map(([band, n]) => (
              <div key={band} className="flex flex-1 flex-col items-center gap-2">
                <div className="text-xs font-medium tabular-nums">{n}</div>
                <div className="w-full rounded-t-lg bg-gradient-to-t from-brand-600 to-violet-400" style={{ height: `${Math.max(4, (n / maxExp) * 120)}px` }} />
                <div className="text-xs text-slate-500">{band}</div>
              </div>
            ))}
          </div>
        </section>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-3">
        <section className="card p-6">
          <h2 className="font-semibold">Top skills</h2>
          <div className="mt-4 space-y-3">
            {Object.entries(data.top_skills).map(([skill, n]) => (
              <div key={skill}><div className="mb-1 flex justify-between text-sm"><span>{skill}</span><span className="tabular-nums text-slate-500">{n}</span></div><Bar value={n} max={maxSkill} /></div>
            ))}
          </div>
        </section>

        <section className="card p-6">
          <div className="flex items-center justify-between"><h2 className="font-semibold">Recently updated</h2><Link to="/candidates" className="text-sm font-medium text-brand-600 hover:underline">View all</Link></div>
          {data.recent_candidates.length === 0 ? <Empty icon={<Users className="h-6 w-6" />} title="No candidates yet" text="Upload resumes to build the tracker." /> : (
            <ul className="mt-3 divide-y divide-slate-100 dark:divide-slate-800">
              {data.recent_candidates.map((c) => (
                <li key={c.candidate_id}>
                  <Link to={`/candidates/${c.candidate_id}`} className="flex items-center gap-3 py-3 hover:opacity-80">
                    <Avatar name={c.full_name} size="sm" />
                    <div className="min-w-0 flex-1"><div className="truncate text-sm font-medium">{c.full_name}</div><div className="truncate text-xs text-slate-500">{c.current_title || "-"}</div></div>
                    <StatusBadge status={c.status} />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="card p-6">
          <div className="flex items-center justify-between"><h2 className="font-semibold">Teams notifications</h2><Link to="/activity" className="text-sm font-medium text-brand-600 hover:underline">Activity</Link></div>
          <ul className="mt-3 space-y-3">
            {data.recent_events.length === 0 && <li className="text-sm text-slate-500">No events yet.</li>}
            {data.recent_events.map((e, i) => (
              <li key={i} className="flex gap-3">
                <span className={cx("mt-1.5 h-2 w-2 shrink-0 rounded-full", e.severity === "critical" ? "bg-rose-500" : e.severity === "warning" ? "bg-amber-400" : "bg-brand-400")} />
                <div className="min-w-0"><div className="truncate text-sm">{e.title}</div><div className="flex items-center gap-1 text-xs text-slate-500"><Clock className="h-3 w-3" />{ago(e.ts)}</div></div>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </>
  );
}
