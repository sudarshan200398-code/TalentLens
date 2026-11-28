import { FormEvent, useState } from "react";
import { Loader2, ShieldCheck, UserCog, UserPlus, UserX } from "lucide-react";
import { api, Employee, ROLE_LABELS, Role } from "../lib/api";
import { useAuth } from "../lib/role";
import { useAsync } from "../lib/useAsync";
import { Chip, ErrorNote, Modal, PageHeader, Spinner, cx } from "../components/ui";
import { useToast } from "../components/Toast";

const LOGIN_ROLES: Role[] = ["hr_admin", "recruiter", "hiring_manager"];
const roleLabel = (r: string) => (r === "employee" ? "Employee (no access)" : ROLE_LABELS[r as Role] || r);

function AddUser({ onClose, onAdded }: { onClose: () => void; onAdded: (e: Employee) => void }) {
  const [f, setF] = useState({ employee_id: "", name: "", email: "", designation: "", role: "recruiter" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  const save = async (e?: FormEvent) => {
    e?.preventDefault(); setErr(null);
    if (!/^[A-Za-z0-9]{3,20}$/.test(f.employee_id.trim())) { setErr("Employee ID must be 3 to 20 letters or digits."); return; }
    if (f.name.trim().length < 2 || f.designation.trim().length < 2 || !f.email.includes("@")) { setErr("Fill in the name, a work email and the designation."); return; }
    setBusy(true);
    try {
      const r = await api.send<{ status: string; user?: Employee; error?: string }>("/api/users", "POST", { ...f, employee_id: f.employee_id.trim() });
      if (r.status === "ok" && r.user) onAdded(r.user); else setErr(r.error || "Could not add the employee");
    } catch (ex) { setErr((ex as Error).message); } finally { setBusy(false); }
  };
  const field = (k: "employee_id" | "name" | "email" | "designation", label: string, props: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <label className="block"><span className="label">{label}</span><input className="input mt-1" value={f[k]} onChange={set(k)} {...props} /></label>
  );
  return (
    <Modal title="Add authorised employee" subtitle="They can sign in with their Employee ID. The demo auth code for new people is 123456."
      onClose={onClose}
      footer={<><button className="btn-outline" onClick={onClose} disabled={busy}>Cancel</button>
        <button className="btn-primary" onClick={() => save()} disabled={busy}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <UserPlus className="h-4 w-4" />}Add employee</button></>}>
      <form onSubmit={save} className="grid gap-3 sm:grid-cols-2">
        {field("employee_id", "Employee ID *", { autoFocus: true, inputMode: "numeric", placeholder: "e.g. 2001005" })}
        {field("name", "Full name *")}
        {field("email", "Work email *", { type: "email" })}
        {field("designation", "Designation *", { placeholder: "e.g. Senior Recruiter" })}
        <label className="block sm:col-span-2"><span className="label">Access role *</span>
          <select className="input mt-1" value={f.role} onChange={set("role")}>{LOGIN_ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}</select></label>
        <button type="submit" className="hidden" />
      </form>
      {err && <div className="mt-3"><ErrorNote message={err} /></div>}
    </Modal>
  );
}

export default function Users() {
  const { user } = useAuth();
  const toast = useToast();
  const { data, loading, error, reload } = useAsync(() => api.get<{ status: string; users: Employee[] }>("/api/users"), []);
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);

  const change = async (e: Employee, body: { role?: string; is_active?: boolean }, okText: string) => {
    setBusy(e.employee_id);
    try {
      const r = await api.send<{ status: string; error?: string }>(`/api/users/${e.employee_id}/role`, "PATCH", body);
      if (r.status === "ok") { toast(okText, "success"); reload(); } else toast(r.error || "Not permitted", "error");
    } catch (ex) { toast((ex as Error).message, "error"); } finally { setBusy(null); }
  };

  const users = data?.users || [];
  const active = users.filter((u) => u.is_active && LOGIN_ROLES.includes(u.role as Role)).length;

  return (
    <>
      <PageHeader title="Users" subtitle="Who can sign in to TalentLens. Only HR admins, recruiters and hiring managers are allowed; every change is audited."
        actions={<button className="btn-primary" onClick={() => setAdding(true)}><UserPlus className="h-4 w-4" />Add employee</button>} />
      {loading && !data ? <div className="card"><Spinner label="Loading the directory" /></div> : error ? <ErrorNote message={error} /> : (
        <div className="card overflow-hidden">
          <div className="flex items-center gap-2 border-b border-slate-100 px-4 py-3 text-sm text-slate-600 dark:border-slate-800 dark:text-slate-300">
            <ShieldCheck className="h-4 w-4 text-emerald-500" />{active} of {users.length} employees can sign in</div>
          <ul className="divide-y divide-slate-100 dark:divide-slate-800">
            {users.map((u) => {
              const allowed = u.is_active && LOGIN_ROLES.includes(u.role as Role);
              const self = u.employee_id === user?.employee_id;
              return (
                <li key={u.employee_id} className="flex flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2"><span className="font-medium">{u.name}</span><span className="font-mono text-xs text-slate-400">{u.employee_id}</span>
                      {self && <Chip>You</Chip>}
                      {allowed ? <Chip tone="green">Can sign in</Chip> : <Chip tone="red">{u.is_active ? "Blocked by role" : "Access revoked"}</Chip>}</div>
                    <div className="truncate text-sm text-slate-500">{u.designation} · {u.email}</div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <select className={cx("input !w-auto !py-1.5 text-sm")} aria-label={`Role for ${u.name}`} value={u.role} disabled={self || busy === u.employee_id}
                      onChange={(ev) => change(u, { role: ev.target.value }, `${u.name} is now ${roleLabel(ev.target.value)}`)}>
                      {[...LOGIN_ROLES, "employee"].map((r) => <option key={r} value={r}>{roleLabel(r)}</option>)}
                    </select>
                    {u.is_active
                      ? <button className="btn-outline !px-3 !py-1.5 text-xs text-rose-600" disabled={self || busy === u.employee_id} onClick={() => change(u, { is_active: false }, `Access revoked for ${u.name}`)}>
                          {busy === u.employee_id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <UserX className="h-3.5 w-3.5" />}Revoke access</button>
                      : <button className="btn-outline !px-3 !py-1.5 text-xs" disabled={busy === u.employee_id} onClick={() => change(u, { is_active: true }, `Access restored for ${u.name}`)}>
                          <UserCog className="h-3.5 w-3.5" />Restore</button>}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}
      {adding && <AddUser onClose={() => setAdding(false)} onAdded={(e) => { setAdding(false); toast(`${e.name} can now sign in as ${ROLE_LABELS[e.role as Role]}`, "success"); reload(); }} />}
    </>
  );
}
