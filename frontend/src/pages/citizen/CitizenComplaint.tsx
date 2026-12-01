import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../../api";
import { EvidenceCard, LocationCard, TimelineCard } from "../../components/ComplaintParts";
import { ErrorBox, PriorityBadge, Section, Spinner, StatusBadge, fmtDate } from "../../components/ui";
import type { ChatMessage, ComplaintDetail } from "../../types";

const SUGGESTED = ["Why is my complaint delayed?", "When is it expected to be resolved?", "What action has been taken?", "Which department is responsible?"];

function Assistant({ id }: { id: number }) {
  const [msgs, setMsgs] = useState<ChatMessage[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<ChatMessage[]>(`/api/complaints/${id}/assistant`).then(setMsgs).catch(() => undefined);
  }, [id]);

  const ask = async (question: string) => {
    if (!question.trim()) return;
    setBusy(true);
    setError(null);
    setQ("");
    setMsgs((m) => [...m, { role: "citizen", content: question, meta: {}, at: new Date().toISOString() }]);
    try {
      const r = await api<{ answer: string; intent: string; method: string; sources: { id: string; kind: string; text: string }[] }>(
        `/api/complaints/${id}/ask`, { method: "POST", json: { question } });
      setMsgs((m) => [...m, { role: "assistant", content: r.answer, meta: { intent: r.intent, method: r.method, sources: r.sources }, at: new Date().toISOString() }]);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Section title="Ask about this complaint" right={<span className="text-xs text-slate-400">Answers use only real department records</span>}>
      <div className="max-h-80 space-y-2 overflow-y-auto">
        {msgs.map((m, i) => (
          <div key={i} className={`flex ${m.role === "citizen" ? "justify-end" : ""}`}>
            <div className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm ${m.role === "citizen" ? "bg-brand-700 text-white" : "bg-slate-100"}`}>
              {m.content}
              {m.role === "assistant" && Array.isArray(m.meta.sources) && (
                <details className="mt-1 text-xs text-slate-500">
                  <summary className="cursor-pointer">Sources ({(m.meta.sources as unknown[]).length}) · {String(m.meta.method)}</summary>
                  <ul className="mt-1 list-disc pl-4">
                    {(m.meta.sources as { id: string; text: string }[]).map((s) => <li key={s.id}>{s.text}</li>)}
                  </ul>
                </details>
              )}
            </div>
          </div>
        ))}
        {busy && <Spinner label="Looking up your complaint records…" />}
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        {SUGGESTED.map((s) => <button key={s} className="rounded-full border border-slate-300 px-3 py-1 text-xs hover:bg-slate-50" onClick={() => ask(s)} disabled={busy}>{s}</button>)}
      </div>
      <ErrorBox error={error} />
      <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
        <input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask in any language, e.g. eppo sari pannuvanga?" />
        <button className="btn-primary" disabled={busy}>Ask</button>
      </form>
    </Section>
  );
}

function ResolutionFeedback({ c, onDone }: { c: ComplaintDetail; onDone: () => void }) {
  const [comment, setComment] = useState("");
  const [rating, setRating] = useState(4);
  const [error, setError] = useState<string | null>(null);
  const send = async (is_resolved: boolean) => {
    try {
      await api(`/api/complaints/${c.id}/feedback`, { method: "POST", json: { is_resolved, rating, comment: comment || null } });
      onDone();
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return (
    <section className="card border-emerald-300 bg-emerald-50 p-5">
      <h2 className="font-semibold text-emerald-900">The department says this problem is fixed. Is it?</h2>
      <p className="text-sm text-emerald-800">Your confirmation decides – the photo comparison is only supporting evidence.</p>
      <div className="mt-3 flex items-center gap-2 text-sm">
        Rating:
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} onClick={() => setRating(n)} className={`text-xl ${n <= rating ? "text-amber-500" : "text-slate-300"}`}>★</button>
        ))}
      </div>
      <textarea className="input mt-3" rows={2} placeholder="Comment (optional)" value={comment} onChange={(e) => setComment(e.target.value)} />
      <ErrorBox error={error} />
      <div className="mt-3 flex gap-2">
        <button className="btn-primary" onClick={() => send(true)}>Yes, it is resolved</button>
        <button className="btn-danger" onClick={() => send(false)}>No, problem still exists</button>
      </div>
    </section>
  );
}

export default function CitizenComplaint() {
  const { id } = useParams();
  const [c, setC] = useState<ComplaintDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    api<ComplaintDetail>(`/api/complaints/${id}`).then(setC).catch((e) => setError(e.message));
  }, [id]);
  useEffect(() => {
    load();
  }, [load]);

  if (error) return <ErrorBox error={error} />;
  if (!c) return <Spinner label="Loading…" />;
  const latest = [...c.updates].reverse()[0];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="font-mono text-xl font-bold">{c.public_id}</h1>
        <StatusBadge status={c.status} />
        <PriorityBadge priority={c.priority} />
        {c.is_overdue && <span className="rounded-full bg-rose-100 px-2 py-0.5 text-xs font-semibold text-rose-700">overdue · escalated level {c.escalation_level}</span>}
      </div>
      {c.status === "resolved" && <ResolutionFeedback c={c} onDone={load} />}
      <div className="grid gap-4 lg:grid-cols-[1fr_380px]">
        <div className="space-y-4">
          <Section title="Your complaint">
            <p className="text-sm text-slate-700">“{c.original_text}”</p>
            <div className="mt-3 rounded-lg bg-slate-50 p-3 text-sm">
              <div className="label">Formal complaint sent to the department</div>
              {c.formal_text}
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2 text-sm">
              <div><span className="text-slate-500">Department:</span> {c.department}</div>
              <div><span className="text-slate-500">Submitted:</span> {fmtDate(c.created_at)}</div>
              <div><span className="text-slate-500">Expected completion:</span> {c.expected_completion_date ? fmtDate(c.expected_completion_date, false) : "not given yet"}</div>
              <div><span className="text-slate-500">Acknowledged:</span> {c.acknowledged_at ? fmtDate(c.acknowledged_at) : "not yet"}</div>
            </div>
            {c.group && c.group.report_count > 1 && (
              <p className="mt-3 rounded-lg bg-sky-50 p-2 text-xs text-sky-800">{c.group.report_count} citizens have reported this same issue. Your complaint keeps its own ID.</p>
            )}
          </Section>
          {latest && (
            <Section title="Latest from the department">
              <p className="text-sm">{latest.simplified_message ?? latest.message}</p>
              <p className="mt-1 text-xs text-slate-400">{fmtDate(latest.created_at)}</p>
            </Section>
          )}
          <Assistant id={c.id} />
          <TimelineCard c={c} showOriginal={false} />
        </div>
        <div className="space-y-4">
          <LocationCard c={c} />
          <EvidenceCard c={c} />
        </div>
      </div>
    </div>
  );
}
