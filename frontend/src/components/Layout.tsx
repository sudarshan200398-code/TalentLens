import { ReactNode, useEffect, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { Bell, BookOpenText, Briefcase, UserCog, LayoutDashboard, LogOut, Menu, MessageSquareText, Moon, ShieldCheck, Sun, UploadCloud, Users, X } from "lucide-react";
import { ROLE_LABELS } from "../lib/api";
import { canOpen, useAuth } from "../lib/role";
import { Avatar, cx } from "./ui";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/upload", label: "Upload resumes", icon: UploadCloud },
  { to: "/candidates", label: "Candidates", icon: Users },
  { to: "/matching", label: "Job matching", icon: Briefcase },
  { to: "/assistant", label: "HR assistant", icon: MessageSquareText },
  { to: "/approvals", label: "Approvals", icon: ShieldCheck },
  { to: "/activity", label: "Activity", icon: Bell },
  { to: "/design-eval", label: "Design & Eval", icon: BookOpenText },
  { to: "/users", label: "Users", icon: UserCog },
];

function useDark() {
  const [dark, setDark] = useState(() => { try { return localStorage.getItem("hr.theme") === "dark"; } catch { return false; } });
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    try { localStorage.setItem("hr.theme", dark ? "dark" : "light"); } catch { /* ignore */ }
  }, [dark]);
  return [dark, setDark] as const;
}

export default function Layout({ children }: { children: ReactNode }) {
  const { user, role, signOut } = useAuth();
  const [open, setOpen] = useState(false);
  const [dark, setDark] = useDark();
  const loc = useLocation();
  useEffect(() => setOpen(false), [loc.pathname]);

  const sidebar = (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2.5 px-5 py-5">
        <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-violet-600 text-white shadow-md shadow-brand-500/30">
          <Users className="h-5 w-5" />
        </div>
        <div><div className="font-semibold leading-tight">TalentLens</div><div className="text-xs text-slate-500">Recruitment intelligence</div></div>
      </div>
      <nav className="flex-1 space-y-1 px-3">
        {NAV.filter(({ to }) => canOpen(to, role)).map(({ to, label, icon: Icon }) => (
          <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => cx(
            "flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition",
            isActive ? "bg-brand-50 text-brand-700 dark:bg-brand-500/15 dark:text-brand-100" : "text-slate-600 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800/60")}>
            <Icon className="h-[18px] w-[18px]" />{label}
          </NavLink>
        ))}
      </nav>
      <div className="m-3 rounded-2xl bg-gradient-to-br from-brand-600 to-violet-700 p-4 text-white">
        <div className="text-sm font-semibold">Microsoft Agent Framework</div>
        <p className="mt-1 text-xs text-brand-100">Tools run through MCP with role-based guardrails and a full audit trail.</p>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 lg:block">{sidebar}</aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/40 backdrop-blur-sm" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 bg-white shadow-xl dark:bg-slate-900">
            <button className="btn-ghost absolute right-2 top-4 !p-2" onClick={() => setOpen(false)} aria-label="Close menu"><X className="h-5 w-5" /></button>
            {sidebar}
          </aside>
        </div>
      )}
      <div className="lg:pl-64">
        <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-slate-200 bg-white/80 px-4 backdrop-blur dark:border-slate-800 dark:bg-slate-950/80 sm:px-6">
          <button className="btn-ghost !p-2 lg:hidden" onClick={() => setOpen(true)} aria-label="Open menu"><Menu className="h-5 w-5" /></button>
          <div className="flex-1" />
          <NavLink to="/design-eval" className={({ isActive }) => cx("btn-ghost !px-2.5 !py-2 text-sm", isActive && "text-brand-700 dark:text-brand-200")} title="Design guide and evaluation scorecard">
            <BookOpenText className="h-5 w-5" /><span className="hidden sm:inline">Design &amp; Eval</span></NavLink>
          <button className="btn-ghost !p-2" onClick={() => setDark(!dark)} aria-label="Toggle theme">{dark ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}</button>
          <div className="flex min-w-0 items-center gap-3 border-l border-slate-200 pl-3 dark:border-slate-800">
            <Avatar name={user?.name || "User"} size="sm" />
            <div className="hidden min-w-0 sm:block">
              <div className="truncate text-sm font-medium leading-tight">{user?.name}</div>
              <div className="truncate text-xs text-slate-500">{user?.employee_id ? <>Employee ID <span className="font-mono">{user.employee_id}</span></> : user?.email}</div>
            </div>
            <span className={cx("whitespace-nowrap rounded-lg px-2 py-0.5 text-xs font-semibold",
              role === "hr_admin" ? "bg-violet-100 text-violet-700 dark:bg-violet-500/20 dark:text-violet-200"
                : role === "recruiter" ? "bg-brand-100 text-brand-700 dark:bg-brand-500/20 dark:text-brand-100"
                : role === "hiring_manager" ? "bg-teal-100 text-teal-700 dark:bg-teal-500/20 dark:text-teal-200"
                : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300")}>{ROLE_LABELS[role]}</span>
            <button className="btn-ghost !px-2.5 !py-2 text-sm" onClick={() => signOut()} aria-label="Sign out" title="Sign out"><LogOut className="h-5 w-5" /><span className="hidden md:inline">Logout</span></button>
          </div>
        </header>
        <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:py-8">{children}</main>
      </div>
    </div>
  );
}
