import { Check, ShieldCheck, X } from "lucide-react";
import { api, Approval } from "../lib/api";
import { can, useRole } from "../lib/role";
import { useAsync } from "../lib/useAsync";
import { Chip, Empty, ErrorNote, PageHeader, Spinner } from "../components/ui";
import { useToast } from "../components/Toast";

export default function Approvals() {
  const { role, setRole } = useRole();
  const toast = useToast();
  const { data, loading, error, reload } = useAsync(() => can.approve(role) ? api.get<Approval[]>("/api/approvals") : Promise.resolve([]), [role]);

  const decide = async (a: Approval, approve: boolean) => {
    const r = await api.send<{ status: string; error?: string }>(`/api/approvals/${a.approval_id}/decision`, "POST", { approve });
    if (r.status === "ok" || r.status === "rejected") toast(approve ? `Approved: ${a.reason}` : "Request rejected", approve ? "success" : "info");
    else toast(r.error || "Could not decide", "error");
    reload();
  };

  return (
    <>
      <PageHeader title="Approvals" subtitle="Deletions and bulk stage changes wait here until an HR admin approves them. Requesters can't approve their own requests." />
      {!can.approve(role) ? (
        <div className="card"><Empty icon={<ShieldCheck className="h-6 w-6" />} title="Only HR admins can decide approvals" text="Your requests are queued here for an HR admin." action={<button className="btn-outline" onClick={() => setRole("hr_admin")}>Switch to HR admin</button>} /></div>
      ) : loading ? <Spinner /> : error ? <ErrorNote message={error} /> : !data?.length ? (
        <div className="card"><Empty icon={<ShieldCheck className="h-6 w-6" />} title="Nothing waiting" text="All requests have been decided." /></div>
      ) : (
        <div className="space-y-3">
          {data.map((a) => (
            <div key={a.approval_id} className="card flex flex-col gap-4 p-5 sm:flex-row sm:items-center">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2"><span className="font-semibold">{a.reason}</span><Chip tone="amber">{a.tool_name.replace(/_/g, " ")}</Chip></div>
                <div className="mt-1 text-xs text-slate-500">{a.approval_id} · requested by {a.requested_by} ({a.requested_role}) · {new Date(a.created_at).toLocaleString()}</div>
              </div>
              <div className="flex gap-2">
                <button className="btn-outline" onClick={() => decide(a, false)}><X className="h-4 w-4" />Reject</button>
                <button className="btn bg-emerald-600 text-white hover:bg-emerald-700" onClick={() => decide(a, true)}><Check className="h-4 w-4" />Approve</button>
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  );
}
