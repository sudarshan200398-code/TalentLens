import { ArrowRightLeft, CheckCircle2, FilePlus2, GitMerge, History, Pencil, Trash2, UserPlus } from "lucide-react";
import { api, HistoryEntry, ROLE_LABELS, Role } from "../lib/api";
import { useAsync } from "../lib/useAsync";
import { Empty, ErrorNote, Spinner, StatusBadge } from "./ui";

const FIELD_LABELS: Record<string, string> = {
  full_name: "name", email: "email", phone: "phone", location: "location", current_title: "title",
  total_experience_years: "experience", skills: "skills", education: "education", certifications: "certifications",
};

function describe(h: HistoryEntry): { icon: typeof History; title: string; detail?: React.ReactNode } {
  const d = h.details || {};
  const op = h.operation || "";
  if (d.resolution === "merge_into") return { icon: GitMerge, title: `Merged with ${String(d.merged_from)}`, detail: d.note ? String(d.note) : undefined };
  if (d.resolution === "mark_distinct") return { icon: CheckCircle2, title: "Marked as a different person", detail: `Not a duplicate of ${(d.distinct_from as string[] || []).join(", ")}` };
  if (d.resolution === "clear_flag") return { icon: CheckCircle2, title: "Review flag cleared", detail: `${(d.cleared as string[] || []).join(", ").replace(/_/g, " ")}${d.note ? ` · ${String(d.note)}` : ""}` };
  if (d.stage_to) return { icon: ArrowRightLeft, title: "Stage changed", detail: <span className="inline-flex flex-wrap items-center gap-1.5"><StatusBadge status={String(d.stage_from)} />→<StatusBadge status={String(d.stage_to)} /></span> };
  if (d.changed_fields) return { icon: Pencil, title: "Profile edited", detail: `Changed ${(d.changed_fields as string[]).map((f) => FIELD_LABELS[f] || f).join(", ")}` };
  if (d.manual_entry) return { icon: UserPlus, title: "Created manually", detail: d.source_file ? `From ${String(d.source_file)}` : undefined };
  if (h.action === "delete") return { icon: Trash2, title: "Deleted" };
  if (op === "ingest_resume" || d.file) {
    if (h.action === "create") return { icon: FilePlus2, title: "Created from resume", detail: String(d.file || h.source || "") };
    return { icon: GitMerge, title: "Resume re-submitted and merged", detail: `${String(d.file || "")}${d.match_reason ? ` · matched on ${String(d.match_reason)}` : ""}` };
  }
  return { icon: h.action === "create" ? FilePlus2 : Pencil, title: h.action === "create" ? "Created" : "Updated", detail: h.source || undefined };
}

function when(ts: string) {
  const d = new Date(ts);
  return Number.isNaN(d.getTime()) ? ts : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export default function HistoryTimeline({ id, version }: { id: string; version: number }) {
  const { data, loading, error } = useAsync(() => api.get<{ status: string; entries: HistoryEntry[]; error?: string }>(`/api/candidates/${id}/history`), [id, version]);
  if (loading && !data) return <Spinner label="Loading history" />;
  if (error) return <ErrorNote message={error} />;
  if (data?.status !== "ok") return <ErrorNote message={data?.error || "History unavailable"} />;
  const entries = [...data.entries].reverse();
  if (!entries.length) return <Empty icon={<History className="h-6 w-6" />} title="No history yet" text="Changes appear here once the tracker records them." />;
  return (
    <ol className="relative mt-2 space-y-5 border-l border-slate-200 pl-6 dark:border-slate-700">
      {entries.map((h, i) => {
        const { icon: I, title, detail } = describe(h);
        return (
          <li key={i} className="relative">
            <span className="absolute -left-[37px] flex h-7 w-7 items-center justify-center rounded-full bg-white ring-1 ring-slate-200 dark:bg-slate-900 dark:ring-slate-700"><I className="h-3.5 w-3.5 text-brand-600 dark:text-brand-300" /></span>
            <div className="flex flex-wrap items-baseline justify-between gap-x-3">
              <div className="text-sm font-medium">{title}{h.version ? <span className="ml-2 rounded-md bg-slate-100 px-1.5 py-0.5 text-[11px] font-semibold text-slate-600 dark:bg-slate-800 dark:text-slate-300">v{h.version}</span> : null}</div>
              <time className="text-xs text-slate-500">{when(h.ts)}</time>
            </div>
            {detail && <div className="mt-0.5 break-words text-sm text-slate-600 dark:text-slate-300">{detail}</div>}
            <div className="mt-0.5 text-xs text-slate-400">
              {h.role ? `by ${ROLE_LABELS[h.role as Role] || h.role}` : "by the system (before history tracking)"}
              {h.from_candidate ? ` · on merged profile ${h.from_candidate}` : ""}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
