import { ReactNode, useEffect } from "react";
import { AlertTriangle, Loader2, X } from "lucide-react";

export function cx(...c: (string | false | null | undefined)[]) { return c.filter(Boolean).join(" "); }

const STATUS_STYLE: Record<string, string> = {
  New: "bg-sky-50 text-sky-700 ring-sky-600/20 dark:bg-sky-500/10 dark:text-sky-300",
  Screening: "bg-amber-50 text-amber-700 ring-amber-600/20 dark:bg-amber-500/10 dark:text-amber-300",
  Shortlisted: "bg-brand-50 text-brand-700 ring-brand-600/20 dark:bg-brand-500/10 dark:text-brand-200",
  Interview: "bg-violet-50 text-violet-700 ring-violet-600/20 dark:bg-violet-500/10 dark:text-violet-300",
  Offer: "bg-teal-50 text-teal-700 ring-teal-600/20 dark:bg-teal-500/10 dark:text-teal-300",
  Hired: "bg-emerald-50 text-emerald-700 ring-emerald-600/20 dark:bg-emerald-500/10 dark:text-emerald-300",
  Rejected: "bg-rose-50 text-rose-700 ring-rose-600/20 dark:bg-rose-500/10 dark:text-rose-300",
  "On Hold": "bg-slate-100 text-slate-600 ring-slate-500/20 dark:bg-slate-500/10 dark:text-slate-300",
};

export function StatusBadge({ status }: { status: string }) {
  return <span className={cx("inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset", STATUS_STYLE[status] || STATUS_STYLE["On Hold"])}>{status}</span>;
}

export function Chip({ children, tone = "slate" }: { children: ReactNode; tone?: "slate" | "brand" | "green" | "red" | "amber" }) {
  const t = {
    slate: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
    brand: "bg-brand-50 text-brand-700 dark:bg-brand-500/15 dark:text-brand-200",
    green: "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300",
    red: "bg-rose-50 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300",
    amber: "bg-amber-50 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300",
  }[tone];
  return <span className={cx("inline-flex max-w-full items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium", t)}>{children}</span>;
}

export function RiskFlags({ flags }: { flags: string[] }) {
  if (!flags?.length) return null;
  const label = (f: string) => f.startsWith("possible_duplicate_of") ? "Possible duplicate" : f === "prompt_injection" ? "Prompt injection" : f === "hidden_text" ? "Hidden text" : f === "low_confidence" ? "Low confidence" : f;
  return <div className="flex flex-wrap gap-1">{[...new Set(flags.map(label))].map((f) => <Chip key={f} tone="amber"><AlertTriangle className="h-3 w-3" />{f}</Chip>)}</div>;
}

export function Avatar({ name, size = "md" }: { name: string; size?: "sm" | "md" | "lg" }) {
  const initials = name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
  const hue = [...name].reduce((a, c) => a + c.charCodeAt(0), 0) % 360;
  const s = { sm: "h-8 w-8 text-xs", md: "h-10 w-10 text-sm", lg: "h-14 w-14 text-lg" }[size];
  return <div className={cx("flex shrink-0 items-center justify-center rounded-full font-semibold text-white", s)} style={{ background: `linear-gradient(135deg, hsl(${hue} 70% 55%), hsl(${(hue + 40) % 360} 70% 45%))` }}>{initials}</div>;
}

export function ScoreRing({ score, size = 56 }: { score: number; size?: number }) {
  const r = (size - 8) / 2, c = 2 * Math.PI * r, off = c * (1 - score / 100);
  const color = score >= 80 ? "#10b981" : score >= 60 ? "#6366f1" : score >= 40 ? "#f59e0b" : "#f43f5e";
  return (
    <div className="relative shrink-0" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} strokeWidth="6" className="fill-none stroke-slate-100 dark:stroke-slate-800" />
        <circle cx={size / 2} cy={size / 2} r={r} strokeWidth="6" fill="none" stroke={color} strokeLinecap="round" strokeDasharray={c} strokeDashoffset={off} style={{ transition: "stroke-dashoffset .6s ease" }} />
      </svg>
      <div className="absolute inset-0 flex items-center justify-center text-sm font-bold tabular-nums">{Math.round(score)}</div>
    </div>
  );
}

export function Bar({ value, max = 1, color = "bg-brand-500" }: { value: number; max?: number; color?: string }) {
  return <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-slate-800"><div className={cx("h-full rounded-full transition-all duration-500", color)} style={{ width: `${Math.max(2, (value / (max || 1)) * 100)}%` }} /></div>;
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div><h1 className="text-2xl font-semibold tracking-tight">{title}</h1>{subtitle && <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">{subtitle}</p>}</div>
      {actions && <div className="flex gap-2">{actions}</div>}
    </div>
  );
}

export function Spinner({ label = "Loading" }: { label?: string }) {
  return <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500"><Loader2 className="h-4 w-4 animate-spin" />{label}…</div>;
}

export function Empty({ icon, title, text, action }: { icon: ReactNode; title: string; text?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-16 text-center">
      <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-brand-50 text-brand-600 dark:bg-brand-500/10 dark:text-brand-200">{icon}</div>
      <h3 className="font-semibold">{title}</h3>{text && <p className="mt-1 max-w-sm text-sm text-slate-500">{text}</p>}{action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorNote({ message }: { message: string }) {
  return <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300"><AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />{message}</div>;
}

export function Markdown({ text }: { text: string }) {
  // Minimal renderer for assistant replies: **bold**, _italic_, numbered / bulleted lists, paragraphs.
  const inline = (s: string) => s.split(/(\*\*[^*]+\*\*|_[^_]+_)/g).map((p, i) =>
    p.startsWith("**") ? <strong key={i} className="font-semibold">{p.slice(2, -2)}</strong> :
    p.startsWith("_") && p.endsWith("_") && p.length > 2 ? <em key={i} className="text-slate-500 dark:text-slate-400">{p.slice(1, -1)}</em> : <span key={i}>{p}</span>);
  const blocks: { kind: "p" | "ol" | "ul"; lines: string[] }[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trimEnd();
    const kind = /^\d+\.\s/.test(line) ? "ol" : /^-\s/.test(line) ? "ul" : "p";
    if (!line.trim()) { blocks.push({ kind: "p", lines: [] }); continue; }
    const last = blocks[blocks.length - 1];
    if (last && last.kind === kind && last.lines.length) last.lines.push(line);
    else blocks.push({ kind, lines: [line] });
  }
  return (
    <div className="space-y-2 text-sm leading-relaxed">
      {blocks.filter((b) => b.lines.length).map((b, i) => b.kind === "p"
        ? <p key={i}>{b.lines.map((l, j) => <span key={j}>{inline(l)}{j < b.lines.length - 1 && <br />}</span>)}</p>
        : b.kind === "ol"
          ? <ol key={i} className="list-decimal space-y-1.5 pl-5 marker:text-slate-400">{b.lines.map((l, j) => <li key={j}>{inline(l.replace(/^\d+\.\s/, ""))}</li>)}</ol>
          : <ul key={i} className="list-disc space-y-1.5 pl-5 marker:text-slate-400">{b.lines.map((l, j) => <li key={j}>{inline(l.replace(/^-\s/, ""))}</li>)}</ul>)}
    </div>
  );
}

/** Centred dialog. Closes on Escape or a click on the backdrop. */
export function Modal({ title, subtitle, onClose, children, footer, wide }: { title: string; subtitle?: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); onClose(); } };
    window.addEventListener("keydown", k, true);
    return () => window.removeEventListener("keydown", k, true);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center sm:items-center sm:p-6" role="dialog" aria-modal="true" aria-label={title}>
      <div className="absolute inset-0 bg-slate-900/40 backdrop-blur-sm" onClick={onClose} />
      <div className={cx("relative flex max-h-[92vh] w-full flex-col rounded-t-2xl bg-white shadow-2xl dark:bg-slate-900 sm:rounded-2xl", wide ? "sm:max-w-5xl" : "sm:max-w-2xl")}>
        <div className="flex items-start justify-between gap-4 border-b border-slate-100 px-5 py-4 dark:border-slate-800">
          <div className="min-w-0"><h2 className="text-lg font-semibold">{title}</h2>{subtitle && <p className="text-sm text-slate-500">{subtitle}</p>}</div>
          <button className="btn-ghost !p-2" onClick={onClose} aria-label="Close"><X className="h-5 w-5" /></button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-5">{children}</div>
        {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-slate-100 px-5 py-3 dark:border-slate-800">{footer}</div>}
      </div>
    </div>
  );
}
