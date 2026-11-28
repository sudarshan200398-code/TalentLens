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
import { useAuth } from "./lib/role";
import { Spinner } from "./components/ui";

export default function App() {
  const { user, checking } = useAuth();
  if (checking) return <div className="flex min-h-screen items-center justify-center"><Spinner label="Checking your session" /></div>;
  if (!user) return <Login />;
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/upload" element={<Upload />} />
        <Route path="/candidates" element={<Candidates />} />
        <Route path="/candidates/:id" element={<Candidates />} />
        <Route path="/matching" element={<Matching />} />
        <Route path="/assistant" element={<Assistant />} />
        <Route path="/approvals" element={<Approvals />} />
        <Route path="/activity" element={<Activity />} />
        <Route path="/design-eval" element={<DesignEval />} />
        <Route path="*" element={<Dashboard />} />
      </Routes>
    </Layout>
  );
}
