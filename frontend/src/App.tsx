import { Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import Dashboard from "./pages/Dashboard";
import Upload from "./pages/Upload";
import Candidates from "./pages/Candidates";
import Matching from "./pages/Matching";
import Assistant from "./pages/Assistant";
import Approvals from "./pages/Approvals";
import Activity from "./pages/Activity";
import DesignEval from "./pages/DesignEval";
import Login from "./pages/Login";
import Users from "./pages/Users";
import { canOpen, useAuth } from "./lib/role";
import { Spinner } from "./components/ui";
import { ShieldAlert } from "lucide-react";
import { Link } from "react-router-dom";
import { ReactElement } from "react";

/** Shown when someone types a restricted address (e.g. a hiring manager opening /approvals). */
function Guard({ path, children }: { path: string; children: ReactElement }) {
  const { role } = useAuth();
  if (canOpen(path, role)) return children;
  return (
    <div className="card mx-auto mt-10 max-w-lg p-8 text-center">
      <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-rose-50 text-rose-600 dark:bg-rose-500/10 dark:text-rose-300"><ShieldAlert className="h-6 w-6" /></div>
      <h1 className="mt-4 text-xl font-semibold">Access Denied</h1>
      <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">You do not have permission to access this HR section.</p>
      <Link to="/" className="btn-primary mt-5 inline-flex">Back to dashboard</Link>
    </div>
  );
}

export default function App() {
  const { user, checking } = useAuth();
  if (checking) return <div className="flex min-h-screen items-center justify-center"><Spinner label="Checking your session" /></div>;
  if (!user) return <Login />;
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/upload" element={<Guard path="/upload"><Upload /></Guard>} />
        <Route path="/candidates" element={<Candidates />} />
        <Route path="/candidates/:id" element={<Candidates />} />
        <Route path="/matching" element={<Matching />} />
        <Route path="/assistant" element={<Assistant />} />
        <Route path="/approvals" element={<Guard path="/approvals"><Approvals /></Guard>} />
        <Route path="/users" element={<Guard path="/users"><Users /></Guard>} />
        <Route path="/activity" element={<Activity />} />
        <Route path="/design-eval" element={<DesignEval />} />
        <Route path="*" element={<Dashboard />} />
      </Routes>
    </Layout>
  );
}
