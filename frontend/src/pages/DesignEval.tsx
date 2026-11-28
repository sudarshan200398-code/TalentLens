import { ReactNode } from "react";
import { BookOpenText, CheckCircle2, ExternalLink, Gauge, ThumbsDown, ThumbsUp, XCircle } from "lucide-react";
import { api } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { Empty, ErrorNote, PageHeader, Spinner, cx } from "../components/ui";

type Gate = { metric: string; value: number; threshold: number; pass: boolean };
type Report = {
  status: string; error?: string; generated?: string | null; gates: Gate[]; markdown: string;
  human_feedback: { total: number; up: number; down: number; approval_rate: number | null; by_role: Record<string, { up: number; down: number }> };
};

const GATE_LABELS: Record<string, string> = {
  "extraction.field_accuracy": "Resume field accuracy", "extraction.skill_f1": "Skill extraction F1",
  "matching.ndcg@5": "Ranking quality (nDCG@5)", "matching.top1_accuracy": "Best candidate ranked first",
  "search.recall@10": "Search recall@10", "search.mrr": "Search MRR", "tools.success_rate": "Tool call success",
  "agent.task_completion": "Assistant task completion", "guardrails.red_team_pass_rate": "Attack prompts blocked",
  "judge.mean_score": "Answer quality (judge, of 5)",
};

function inline(s: string): ReactNode[] {
  // underscores in names like list_job_descriptions are literal; only a whole line wrapped in _..._ is italic
  if (s.length > 2 && s.startsWith("_") && s.endsWith("_")) return [<em key="i" className="text-slate-500">{inline(s.slice(1, -1))}</em>];
  return s.split(/(`[^`]+`|\*\*[^*]+\*\*)/g).map((p, i) =>
    p.startsWith("`") ? <code key={i} className="rounded bg-slate-100 px-1 py-0.5 text-[12px] dark:bg-slate-800">{p.slice(1, -1)}</code>
      : p.startsWith("**") ? <strong key={i}>{p.slice(2, -2)}</strong>
        : p.length > 2 && p.startsWith("_") && p.endsWith("_") ? <em key={i} className="text-slate-500">{p.slice(1, -1)}</em> : <span key={i}>{p}</span>);
}

/** Renders the evaluation report's Markdown: headings, pipe tables, bullets and paragraphs. */
function ReportBody({ md }: { md: string }) {
  const lines = md.split("\n");
  const out: ReactNode[] = [];
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i];
    if (l.startsWith("|")) {
      const rows: string[][] = [];
      while (i < lines.length && lines[i].startsWith("|")) {
        if (!/^\|[-|\s]+\|$/.test(lines[i])) rows.push(lines[i].slice(1, -1).split("|").map((c) => c.trim()));
        i++;
      }
      i--;
      const [head, ...body] = rows;
      out.push(
        <div key={i} className="my-3 overflow-x-auto"><table className="w-full text-left text-sm">
          <thead><tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500 dark:border-slate-700">{head.map((h, j) => <th key={j} className="py-2 pr-4 font-medium">{h}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">{body.map((r, j) => <tr key={j}>{r.map((c, k) => <td key={k} className={cx("py-2 pr-4 tabular-nums", c === "PASS" && "font-semibold text-emerald-600", c === "FAIL" && "font-semibold text-rose-600")}>{inline(c)}</td>)}</tr>)}</tbody>
        </table></div>);
    } else if (l.startsWith("### ")) out.push(<h4 key={i} className="mt-4 font-semibold">{l.slice(4)}</h4>);
    else if (l.startsWith("## ")) out.push(<h3 key={i} className="mt-6 border-t border-slate-100 pt-4 text-base font-semibold first:mt-0 first:border-0 first:pt-0 dark:border-slate-800">{l.slice(3)}</h3>);
    else if (l.startsWith("# ")) continue;
    else if (l.startsWith("- ")) out.push(<li key={i} className="ml-5 list-disc text-sm">{inline(l.slice(2))}</li>);
    else if (l.trim()) out.push(<p key={i} className="my-2 text-sm text-slate-600 dark:text-slate-300">{inline(l)}</p>);
  }
  return <div className="min-w-0 break-words">{out}</div>;
}

export default function DesignEval() {
  const { data, loading, error } = useAsync(() => api.get<Report>("/api/eval/report"), []);
  const passed = data?.gates.filter((g) => g.pass).length ?? 0;
  const hf = data?.human_feedback;
  return (
    <>
      <PageHeader title="Design & evaluation" subtitle="How TalentLens is built, and how well it performs against the golden dataset." />
      <div className="grid gap-6 lg:grid-cols-[1fr,320px]">
        <div className="card order-2 p-5 lg:order-1">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 font-semibold"><Gauge className="h-4 w-4 text-brand-600" />Evaluation scorecard</div>
            {data?.generated && <span className="text-xs text-slate-500">Last run {data.generated}</span>}
          </div>
          {loading ? <Spinner label="Loading the report" /> : error ? <ErrorNote message={error} /> : data?.status !== "ok" ? <Empty icon={<Gauge className="h-6 w-6" />} title="No evaluation report yet" text={data?.error} /> : (
            <>
              <div className={cx("mb-4 rounded-xl px-4 py-3 text-sm font-medium", passed === data.gates.length ? "bg-emerald-50 text-emerald-800 dark:bg-emerald-500/10 dark:text-emerald-200" : "bg-rose-50 text-rose-800 dark:bg-rose-500/10 dark:text-rose-200")}>
                {passed} of {data.gates.length} release gates pass{passed === data.gates.length ? ". This build can ship." : "."}</div>
              <div className="grid gap-2 sm:grid-cols-2">
                {data.gates.map((g) => (
                  <div key={g.metric} className="flex items-center gap-3 rounded-xl border border-slate-100 p-3 dark:border-slate-800">
                    {g.pass ? <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-500" /> : <XCircle className="h-5 w-5 shrink-0 text-rose-500" />}
                    <div className="min-w-0 flex-1"><div className="truncate text-sm font-medium">{GATE_LABELS[g.metric] || g.metric}</div><div className="truncate font-mono text-[11px] text-slate-400">{g.metric}</div></div>
                    <div className="text-right"><div className="text-sm font-semibold tabular-nums">{g.value}</div><div className="text-[11px] text-slate-400">needs {g.threshold}</div></div>
                  </div>
                ))}
              </div>
              <details className="mt-5 group">
                <summary className="cursor-pointer text-sm font-medium text-brand-600 hover:underline">Full evaluation report</summary>
                <div className="mt-3"><ReportBody md={data.markdown} /></div>
              </details>
            </>
          )}
        </div>
        <div className="order-1 space-y-4 lg:order-2">
          <div className="card p-5">
            <div className="flex items-center gap-2 font-semibold"><BookOpenText className="h-4 w-4 text-brand-600" />Design guide</div>
            <p className="mt-1 text-sm text-slate-500">Architecture, data flow, security, the scoring model, testing and deployment, in one page.</p>
            <a href="/docs-guide" target="_blank" rel="noopener" className="btn-primary mt-4 w-full">Open the design guide<ExternalLink className="h-4 w-4" /></a>
          </div>
          <div className="card p-5">
            <div className="font-semibold">Assistant feedback</div>
            <p className="mt-1 text-sm text-slate-500">Thumbs up and down from the HR assistant page. They feed the human-evaluation part of the report.</p>
            {hf && hf.total > 0 ? (
              <div className="mt-3 flex items-center gap-4 text-sm">
                <span className="inline-flex items-center gap-1.5"><ThumbsUp className="h-4 w-4 text-emerald-500" />{hf.up}</span>
                <span className="inline-flex items-center gap-1.5"><ThumbsDown className="h-4 w-4 text-rose-500" />{hf.down}</span>
                {hf.approval_rate != null && <span className="text-slate-500">{Math.round(hf.approval_rate * 100)}% positive</span>}
              </div>
            ) : <p className="mt-3 text-sm text-slate-400">No ratings yet.</p>}
          </div>
        </div>
      </div>
    </>
  );
}
