import { FormEvent, useEffect, useRef, useState } from "react";
import { Briefcase, Fingerprint, KeyRound, Loader2, LogIn, ShieldAlert, ShieldCheck, Smartphone, Users } from "lucide-react";
import { ApiError, authApi, DemoAccount, EasyAuthChallenge, Role } from "../lib/api";
import { useAuth } from "../lib/role";
import { cx } from "../components/ui";

const ROLE_STYLE: Partial<Record<Role, { icon: typeof Users; tone: string }>> = {
  hr_admin: { icon: ShieldCheck, tone: "bg-violet-50 text-violet-600 dark:bg-violet-500/15 dark:text-violet-300" },
  recruiter: { icon: Users, tone: "bg-brand-50 text-brand-600 dark:bg-brand-500/15 dark:text-brand-200" },
  hiring_manager: { icon: Briefcase, tone: "bg-teal-50 text-teal-600 dark:bg-teal-500/15 dark:text-teal-300" },
};
type Method = "code" | "easy";
type Problem = { text: string; denied?: boolean };

export default function Login() {
  const { signedIn, expired } = useAuth();
  const [employeeId, setEmployeeId] = useState("");
  const [method, setMethod] = useState<Method>("code");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<Problem | null>(expired ? { text: "Your session ended. Please sign in again." } : null);
  const [demo, setDemo] = useState<DemoAccount[]>([]);
  const [challenge, setChallenge] = useState<EasyAuthChallenge | null>(null);
  const [secondsLeft, setSecondsLeft] = useState(0);
  const timer = useRef<number>();

  useEffect(() => { authApi.demoAccounts().then((r) => setDemo(r.accounts)).catch(() => setDemo([])); }, []);
  useEffect(() => {
    window.clearInterval(timer.current);
    if (!challenge) return;
    setSecondsLeft(challenge.expires_in);
    timer.current = window.setInterval(() => setSecondsLeft((s) => {
      if (s <= 1) { window.clearInterval(timer.current); setChallenge(null); setProblem({ text: "The Easy Auth request expired. Send a new one." }); return 0; }
      return s - 1;
    }), 1000);
    return () => window.clearInterval(timer.current);
  }, [challenge]);

  const id = employeeId.trim();
  const idValid = /^[A-Za-z0-9]{3,20}$/.test(id);
  const fail = (err: unknown) => {
    const e = err as ApiError;
    setProblem({ text: e.message || "Sign-in failed", denied: e.status === 403 });
  };
  const run = async (key: string, fn: () => Promise<void>) => {
    setBusy(key); setProblem(null);
    try { await fn(); } catch (err) { fail(err); } finally { setBusy(null); }
  };

  const submitCode = (ev: FormEvent) => {
    ev.preventDefault();
    if (!idValid) { setProblem({ text: "Enter your Employee ID." }); return; }
    if (!/^\d{6}$/.test(code)) { setProblem({ text: "The auth code is 6 digits." }); return; }
    run("code", async () => { signedIn((await authApi.loginWithCode(id, code)).user); });
  };
  const sendEasyAuth = () => {
    if (!idValid) { setProblem({ text: "Enter your Employee ID." }); return; }
    run("easy", async () => { setChallenge(await authApi.easyAuthInitiate(id)); });
  };
  const pick = (n: number) => {
    if (!challenge) return;
    const ch = challenge;
    run(`pick-${n}`, async () => {
      try { signedIn((await authApi.easyAuthVerify(ch.challenge_id, n)).user); }
      finally { setChallenge(null); }
    });
  };
  const quick = (a: DemoAccount) => { setEmployeeId(a.employee_id); run(a.employee_id, async () => { signedIn((await authApi.demoLogin(a.employee_id)).user); }); };
  const switchMethod = (m: Method) => { setMethod(m); setProblem(null); setChallenge(null); };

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
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">For HR admins, recruiters and hiring managers. Use your Employee ID.</p>

          <label className="mt-6 block"><span className="label">Employee ID</span>
            <input className="input mt-1.5 text-base tracking-wide" autoComplete="username" inputMode="numeric" autoFocus maxLength={20}
              value={employeeId} onChange={(e) => { setEmployeeId(e.target.value.replace(/\s/g, "")); setChallenge(null); setProblem(null); }}
              placeholder="Enter Employee ID, e.g. 2001002" /></label>

          <div className="mt-4 grid grid-cols-2 gap-1 rounded-xl bg-slate-100 p-1 dark:bg-slate-800" role="tablist" aria-label="Sign-in method">
            {([["code", "Auth Code", KeyRound], ["easy", "Easy Auth", Smartphone]] as const).map(([m, label, I]) => (
              <button key={m} role="tab" aria-selected={method === m} onClick={() => switchMethod(m)}
                className={cx("flex items-center justify-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium transition", method === m ? "bg-white text-brand-700 shadow-sm dark:bg-slate-900 dark:text-brand-200" : "text-slate-600 hover:text-slate-900 dark:text-slate-300")}>
                <I className="h-4 w-4" />{label}</button>
            ))}
          </div>

          {method === "code" ? (
            <form onSubmit={submitCode} className="mt-4 space-y-3">
              <label className="block"><span className="label">6-digit auth code</span>
                <input className="input mt-1.5 text-center font-mono text-lg tracking-[0.5em]" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
                  value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} placeholder="••••••" aria-label="Auth code" /></label>
              <button className="btn-primary w-full !py-2.5" disabled={!!busy}>{busy === "code" ? <Loader2 className="h-4 w-4 animate-spin" /> : <LogIn className="h-4 w-4" />}Sign In</button>
              <p className="text-center text-xs text-slate-400">Demo Auth Code: 123456 · Try 2001004 to test Access Denied</p>
            </form>
          ) : (
            <div className="mt-4 space-y-3">
              {!challenge ? (
                <>
                  <button className="btn-primary w-full !py-2.5" onClick={sendEasyAuth} disabled={!!busy}>{busy === "easy" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Fingerprint className="h-4 w-4" />}Send Easy Auth Request</button>
                  <p className="text-center text-xs text-slate-400">We'll show a number. Tap the same number in the Easy Auth prompt to approve.</p>
                </>
              ) : (
                <div className="space-y-3">
                  <div className="rounded-2xl border border-slate-200 p-4 text-center dark:border-slate-700">
                    <div className="text-xs font-medium uppercase tracking-wide text-slate-500">Your sign-in number</div>
                    <div className="mt-1 font-mono text-5xl font-bold tracking-wider text-brand-600 dark:text-brand-300" aria-live="polite">{challenge.display_number}</div>
                    <div className="mt-1 text-xs text-slate-500">Expires in {Math.floor(secondsLeft / 60)}:{String(secondsLeft % 60).padStart(2, "0")}</div>
                  </div>
                  <div className="rounded-2xl bg-slate-900 p-4 text-white shadow-xl dark:bg-slate-800" role="group" aria-label="Simulated Easy Auth prompt">
                    <div className="flex items-center gap-2 text-xs text-slate-300"><Smartphone className="h-3.5 w-3.5" />Simulated Easy Auth prompt</div>
                    <div className="mt-2 text-sm font-medium">Approve sign-in to TalentLens for {challenge.name}?</div>
                    <div className="mt-1 text-xs text-slate-400">Tap the number shown on the sign-in screen.</div>
                    <div className="mt-3 grid grid-cols-3 gap-2">
                      {challenge.options.map((n) => (
                        <button key={n} onClick={() => pick(n)} disabled={!!busy} aria-label={`Select ${n}`}
                          className="rounded-xl bg-white/10 py-3 font-mono text-xl font-semibold ring-1 ring-white/15 transition hover:bg-white/20 disabled:opacity-50">
                          {busy === `pick-${n}` ? <Loader2 className="mx-auto h-5 w-5 animate-spin" /> : n}</button>
                      ))}
                    </div>
                  </div>
                  <button className="btn-ghost w-full text-xs" onClick={() => setChallenge(null)}>Cancel request</button>
                </div>
              )}
            </div>
          )}

          {problem && (problem.denied ? (
            <div role="alert" className="mt-4 flex gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-200">
              <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0" />
              <div><div className="font-semibold">403 Forbidden</div><p className="mt-0.5">{problem.text}</p><p className="mt-1 text-xs opacity-80">This attempt has been recorded in the audit log.</p></div>
            </div>
          ) : <div role="alert" className="mt-4 rounded-xl bg-rose-50 px-3.5 py-2.5 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-200">{problem.text}</div>)}

          {demo.length > 0 && (
            <div className="mt-8">
              <div className="flex items-center gap-3 text-xs font-medium uppercase tracking-wide text-slate-400"><span className="h-px flex-1 bg-slate-200 dark:bg-slate-800" />Demo accounts<span className="h-px flex-1 bg-slate-200 dark:bg-slate-800" /></div>
              <div className="mt-4 grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                {demo.map((a) => {
                  const st = ROLE_STYLE[a.role] || ROLE_STYLE.recruiter!; const I = st.icon;
                  return (
                    <button key={a.employee_id} type="button" disabled={!!busy} onClick={() => quick(a)}
                      className={cx("card flex items-center gap-3 p-3 text-left transition hover:-translate-y-0.5 hover:border-brand-300 hover:shadow-lg disabled:opacity-60 sm:flex-col sm:items-start sm:gap-2", busy === a.employee_id && "ring-2 ring-brand-400")}>
                      <span className={cx("flex h-9 w-9 shrink-0 items-center justify-center rounded-xl", st.tone)}>{busy === a.employee_id ? <Loader2 className="h-4 w-4 animate-spin" /> : <I className="h-4 w-4" />}</span>
                      <span className="min-w-0"><span className="block text-sm font-semibold leading-tight">{a.label}</span><span className="block font-mono text-xs text-slate-500">{a.employee_id}</span></span>
                    </button>
                  );
                })}
              </div>
              <p className="mt-3 text-center text-xs text-slate-400">Demo sign-in is for testing. Turn it off with HR_DEMO_ACCOUNTS=false.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
