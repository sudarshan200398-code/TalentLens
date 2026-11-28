import { FormEvent, useEffect, useRef, useState } from "react";
import { Bot, Check, Send, ShieldCheck, Sparkles, ThumbsDown, ThumbsUp } from "lucide-react";
import { api, ROLE_LABELS } from "../lib/api";
import { useRole } from "../lib/role";
import { Markdown, cx } from "../components/ui";

type Msg = { from: "user" | "bot"; text: string; id?: string };

/** Thumbs up / down under an assistant reply. Thumbs down offers an optional short comment. */
function Feedback({ messageId }: { messageId: string }) {
  const [state, setState] = useState<"idle" | "commenting" | "sending" | "done" | "error">("idle");
  const [rating, setRating] = useState<"up" | "down" | null>(null);
  const [comment, setComment] = useState("");
  const submit = async (r: "up" | "down", note?: string) => {
    setRating(r); setState("sending");
    try {
      const res = await api.send<{ status: string }>("/api/chat/feedback", "POST", { message_id: messageId, rating: r, comment: note?.trim() || null });
      setState(res.status === "ok" ? "done" : "error");
    } catch { setState("error"); }
  };
  if (state === "done") return <div className="mt-1.5 flex items-center gap-1 text-xs text-slate-400"><Check className="h-3.5 w-3.5 text-emerald-500" />Feedback recorded{rating === "down" ? ". Thanks, this helps us improve the answers." : ""}</div>;
  const btn = "rounded-md p-1.5 text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 disabled:opacity-50 dark:hover:bg-slate-800 dark:hover:text-slate-200";
  return (
    <div className="mt-1.5">
      <div className="flex items-center gap-0.5">
        <button className={cx(btn, rating === "up" && "text-emerald-600")} aria-label="Good answer" title="Good answer" disabled={state === "sending"} onClick={() => submit("up")}><ThumbsUp className="h-3.5 w-3.5" /></button>
        <button className={cx(btn, rating === "down" && "text-rose-600")} aria-label="Bad answer" title="Bad answer" disabled={state === "sending"} onClick={() => { setRating("down"); setState("commenting"); }}><ThumbsDown className="h-3.5 w-3.5" /></button>
        {state === "error" && <span className="ml-1 text-xs text-rose-600">Couldn't save feedback. Try again.</span>}
      </div>
      {state === "commenting" && (
        <form className="mt-1.5 flex max-w-md gap-2" onSubmit={(e) => { e.preventDefault(); submit("down", comment); }}>
          <input autoFocus className="input !py-1.5 text-xs" maxLength={500} value={comment} onChange={(e) => setComment(e.target.value)} placeholder="What was wrong? (optional)" aria-label="Feedback comment" />
          <button className="btn-primary !px-3 !py-1.5 text-xs">Send</button>
          <button type="button" className="btn-ghost !px-2 !py-1.5 text-xs" onClick={() => { setState("idle"); setRating(null); }}>Cancel</button>
        </form>
      )}
    </div>
  );
}
const SUGGESTIONS = [
  "Who are the top 3 candidates for JD-002?",
  "Find Python developers in Bangalore with 5+ years",
  "Recommend the best candidates for the data scientist role",
  "Give me a summary of the candidate pipeline",
  "Match candidates for JD-005 and notify the team on Teams",
  "List open job descriptions",
];

export default function Assistant() {
  const { role } = useRole();
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { setMsgs([]); }, [role]);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs, busy]);

  const send = async (message: string) => {
    if (!message.trim() || busy) return;
    setMsgs((m) => [...m, { from: "user", text: message }]);
    setText("");
    setBusy(true);
    try {
      const r = await api.send<{ reply: string; message_id?: string }>("/api/chat", "POST", { message });
      setMsgs((m) => [...m, { from: "bot", text: r.reply, id: r.message_id }]);
    } catch (e) { setMsgs((m) => [...m, { from: "bot", text: `Sorry, something went wrong: ${(e as Error).message}` }]); } finally { setBusy(false); }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); send(text); };
  const roleLabel = ROLE_LABELS[role];

  return (
    <div className="flex h-[calc(100vh-8rem)] flex-col lg:h-[calc(100vh-7rem)]">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div><h1 className="text-2xl font-semibold tracking-tight">HR assistant</h1><p className="text-sm text-slate-500">Ask about candidates, roles and your pipeline. Answers come only from the tracker.</p></div>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300"><ShieldCheck className="h-3.5 w-3.5" />Guardrails on · acting as {roleLabel}</span>
      </div>
      <div className="card flex min-h-0 flex-1 flex-col overflow-hidden">
        <div className="flex-1 space-y-5 overflow-y-auto p-4 sm:p-6">
          {msgs.length === 0 && (
            <div className="mx-auto flex max-w-2xl flex-col items-center pt-6 text-center">
              <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-brand-500 to-violet-600 text-white shadow-lg shadow-brand-500/30"><Sparkles className="h-7 w-7" /></div>
              <h2 className="mt-4 text-lg font-semibold">How can I help with recruiting today?</h2>
              <p className="mt-1 text-sm text-slate-500">I search and rank candidates, summarise the pipeline, update stages and post updates to Teams.</p>
              <div className="mt-6 grid w-full gap-2 sm:grid-cols-2">
                {SUGGESTIONS.map((s) => <button key={s} onClick={() => send(s)} className="rounded-xl border border-slate-200 px-4 py-3 text-left text-sm text-slate-700 transition hover:border-brand-300 hover:bg-brand-50/50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-brand-500/10">{s}</button>)}
              </div>
            </div>
          )}
          {msgs.map((m, i) => (
            <div key={i} className={cx("flex gap-3", m.from === "user" && "justify-end")}>
              {m.from === "bot" && <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-brand-600 text-white"><Bot className="h-4 w-4" /></div>}
              <div className="min-w-0 max-w-[85%]">
                <div className={cx("rounded-2xl px-4 py-3", m.from === "user" ? "rounded-br-md bg-brand-600 text-white" : "rounded-bl-md bg-slate-100 dark:bg-slate-800")}>
                  {m.from === "user" ? <p className="text-sm">{m.text}</p> : <Markdown text={m.text} />}
                </div>
                {m.from === "bot" && m.id && <Feedback messageId={m.id} />}
              </div>
            </div>
          ))}
          {busy && (
            <div className="flex gap-3"><div className="flex h-8 w-8 items-center justify-center rounded-full bg-brand-600 text-white"><Bot className="h-4 w-4" /></div>
              <div className="flex items-center gap-1 rounded-2xl rounded-bl-md bg-slate-100 px-4 py-3 dark:bg-slate-800">{[0, 1, 2].map((d) => <span key={d} className="h-2 w-2 animate-bounce rounded-full bg-slate-400" style={{ animationDelay: `${d * 150}ms` }} />)}</div></div>
          )}
          <div ref={end} />
        </div>
        <form onSubmit={submit} className="flex gap-2 border-t border-slate-100 p-3 dark:border-slate-800">
          <input value={text} onChange={(e) => setText(e.target.value)} maxLength={2000} placeholder="Ask anything about your candidates…" className="input flex-1" aria-label="Message" />
          <button className="btn-primary" disabled={!text.trim() || busy} aria-label="Send"><Send className="h-4 w-4" /></button>
        </form>
      </div>
    </div>
  );
}
