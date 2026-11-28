import { Bell, ShieldAlert, ShieldCheck } from "lucide-react";
import { api, EventItem } from "../lib/api";
import { useRole } from "../lib/role";
import { useAsync } from "../lib/useAsync";
import { Chip, Empty, PageHeader, Spinner, cx } from "../components/ui";

type Audit = { chain_valid: boolean; entries: { ts: string; actor: string; role: string; action: string; outcome: string }[] };

export default function Activity() {
  const { role } = useRole();
  const events = useAsync(() => api.get<EventItem[]>("/api/notifications?limit=50"), [role]);
  const audit = useAsync(() => role === "hr_admin" ? api.get<Audit>("/api/audit?limit=40") : Promise.resolve(null), [role]);

  return (
    <>
      <PageHeader title="Activity" subtitle="Teams notifications and the tamper-evident audit trail." />
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <section className="card p-6">
          <h2 className="font-semibold">Teams notifications</h2>
          {events.loading ? <Spinner /> : !events.data?.length ? <Empty icon={<Bell className="h-6 w-6" />} title="No notifications yet" /> : (
            <ul className="mt-4 space-y-3">
              {events.data.map((e, i) => (
                <li key={i} className="rounded-xl border border-slate-100 p-4 dark:border-slate-800">
                  <div className="flex flex-col gap-1 sm:flex-row sm:items-start sm:justify-between sm:gap-2">
                    <div className="flex min-w-0 items-start gap-2"><span className={cx("mt-1.5 h-2 w-2 shrink-0 rounded-full", e.severity === "critical" ? "bg-rose-500" : e.severity === "warning" ? "bg-amber-400" : "bg-brand-400")} /><span className="min-w-0 break-words text-sm font-medium [overflow-wrap:anywhere]">{e.title}</span></div>
                    <span className="shrink-0 pl-4 text-xs text-slate-400 sm:pl-0">{new Date(e.ts).toLocaleString()}</span>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-1.5">{Object.entries(e.facts).map(([k, v]) => <Chip key={k}><span className="text-slate-400">{k}:</span> <span className="[overflow-wrap:anywhere]">{v}</span></Chip>)}</div>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section className="card p-6">
          <div className="flex items-center justify-between"><h2 className="font-semibold">Audit log</h2>
            {audit.data && <Chip tone={audit.data.chain_valid ? "green" : "red"}>{audit.data.chain_valid ? <><ShieldCheck className="h-3 w-3" />Chain verified</> : <><ShieldAlert className="h-3 w-3" />Tampering detected</>}</Chip>}</div>
          {role !== "hr_admin" ? <Empty icon={<ShieldCheck className="h-6 w-6" />} title="HR admins only" text="The audit log needs the audit:read permission." /> : audit.loading ? <Spinner /> : (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="text-slate-500"><tr><th className="py-2 pr-3 font-medium">Time</th><th className="py-2 pr-3 font-medium">Actor</th><th className="py-2 pr-3 font-medium">Action</th><th className="py-2 font-medium">Outcome</th></tr></thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {[...(audit.data?.entries || [])].reverse().map((e, i) => (
                    <tr key={i}><td className="whitespace-nowrap py-2 pr-3 text-slate-400">{new Date(e.ts).toLocaleTimeString()}</td><td className="py-2 pr-3">{e.actor}</td><td className="py-2 pr-3 font-mono">{e.action}</td>
                      <td className="py-2"><Chip tone={/denied|blocked|failure/.test(e.outcome) ? "red" : /pending/.test(e.outcome) ? "amber" : "slate"}>{e.outcome}</Chip></td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
