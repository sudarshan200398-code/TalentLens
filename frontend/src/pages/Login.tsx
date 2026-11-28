import { FormEvent, useEffect, useState } from "react";
import { Briefcase, Eye, EyeOff, Loader2, LogIn, ShieldCheck, UserRound, Users } from "lucide-react";
import { authApi, DemoAccount, Role } from "../lib/api";
import { useAuth } from "../lib/role";
import { cx } from "../components/ui";

const ROLE_STYLE: Record<Role, { icon: typeof Users; tone: string; hint: string }> = {
  hr_admin: { icon: ShieldCheck, tone: "bg-violet-50 text-violet-600 dark:bg-violet-500/15 dark:text-violet-300", hint: "Approvals and audit" },
  recruiter: { icon: Users, tone: "bg-brand-50 text-brand-600 dark:bg-brand-500/15 dark:text-brand-200", hint: "Full candidate access" },
  hiring_manager: { icon: Briefcase, tone: "bg-teal-50 text-teal-600 dark:bg-teal-500/15 dark:text-teal-300", hint: "Matching, masked contacts" },
  viewer: { icon: UserRound, tone: "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300", hint: "Read-only" },
};

export default function Login() {
  const { signIn, expired } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(expired ? "Your session ended. Please sign in again." : null);
  const [demo, setDemo] = useState<DemoAccount[]>([]);

  useEffect(() => { authApi.demoAccounts().then((r) => setDemo(r.accounts)).catch(() => setDemo([])); }, []);

  const go = async (e: string, p: string, key: string) => {
    setBusy(key); setError(null);
    try { await signIn(e, p); } catch (err) { setError((err as Error).message); } finally { setBusy(null); }
  };
  const submit = (ev: FormEvent) => { ev.preventDefault(); go(email.trim(), password, "form"); };
  const quick = (a: DemoAccount) => { setEmail(a.email); setPassword(a.password); go(a.email, a.password, a.email); };

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="relative hidden overflow-hidden bg-gradient-to-br from-brand-600 via-brand-700 to-violet-800 p-12 text-white lg:flex lg:flex-col">
        <div className="flex items-center gap-2.5">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-white/15 ring-1 ring-white/25"><Users className="h-5 w-5" /></div>
          <div><div className="text-lg font-semibold leading-tight">TalentLens</div><div className="text-xs text-brand-100">Recruitment intelligence</div></div>
        </div>
        <div className="mt-auto max-w-md">
          <h1 className="text-4xl font-semibold leading-tight tracking-tight">Read every resume. Find the right people. Keep candidates safe.</h1>
          <p className="mt-4 text-brand-100">Resumes become structured profiles in your Excel tracker, ranked against open roles, with role-based access, human approvals and a full audit trail.</p>
        </div>
        <div className="mt-10 grid max-w-md grid-cols-3 gap-3 text-sm">
          {[["Upload", "PDF and Word"], ["Match", "Explainable scores"], ["Safe", "RBAC and audit"]].map(([a, b]) => (
            <div key={a} className="rounded-xl bg-white/10 p-3 ring-1 ring-white/15"><div className="font-semibold">{a}</div><div className="text-xs text-brand-100">{b}</div></div>
          ))}
        </div>
      </div>

      <div className="flex items-center justify-center px-4 py-10 sm:px-8">
        <div className="w-full max-w-md">
          <div className="mb-8 flex items-center gap-2.5 lg:hidden">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-violet-600 text-white"><Users className="h-5 w-5" /></div>
            <div className="font-semibold">TalentLens</div>
          </div>
          <h2 className="text-2xl font-semibold tracking-tight">Sign in</h2>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">Use your work account, or pick a demo account below.</p>

          <form onSubmit={submit} className="mt-6 space-y-4">
            <label className="block"><span className="label">Email</span>
              <input className="input mt-1.5" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" /></label>
            <div><label htmlFor="login-password" className="label">Password</label>
              <div className="relative mt-1.5">
                <input id="login-password" className="input pr-11" type={show ? "text" : "password"} autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
                <button type="button" onClick={() => setShow(!show)} className="absolute inset-y-0 right-0 flex w-11 items-center justify-center text-slate-400 hover:text-slate-600" aria-label={show ? "Hide password" : "Show password"}>
                  {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div></div>
            {error && <div role="alert" className="rounded-xl bg-rose-50 px-3.5 py-2.5 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-200">{error}</div>}
            <button className="btn-primary w-full !py-2.5" disabled={!!busy}>{busy === "form" ? <Loader2 className="h-4 w-4 animate-spin" /> : <LogIn className="h-4 w-4" />}Sign in</button>
          </form>

          {demo.length > 0 && (
            <div className="mt-8">
              <div className="flex items-center gap-3 text-xs font-medium uppercase tracking-wide text-slate-400"><span className="h-px flex-1 bg-slate-200 dark:bg-slate-800" />Demo accounts<span className="h-px flex-1 bg-slate-200 dark:bg-slate-800" /></div>
              <div className="mt-4 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {demo.map((a) => {
                  const st = ROLE_STYLE[a.role]; const I = st.icon;
                  return (
                    <button key={a.email} type="button" disabled={!!busy} onClick={() => quick(a)}
                      className={cx("card flex items-center gap-3 p-3 text-left transition hover:-translate-y-0.5 hover:border-brand-300 hover:shadow-lg disabled:opacity-60", busy === a.email && "ring-2 ring-brand-400")}>
                      <span className={cx("flex h-10 w-10 shrink-0 items-center justify-center rounded-xl", st.tone)}>{busy === a.email ? <Loader2 className="h-5 w-5 animate-spin" /> : <I className="h-5 w-5" />}</span>
                      <span className="min-w-0"><span className="block text-sm font-semibold">{a.label}</span><span className="block truncate text-xs text-slate-500">{st.hint}</span></span>
                    </button>
                  );
                })}
              </div>
              <p className="mt-3 text-center text-xs text-slate-400">Demo accounts are for testing. Turn them off with HR_DEMO_ACCOUNTS=false.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
