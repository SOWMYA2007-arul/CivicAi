import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api, postForm, upload } from "../../api";
import { EvidenceCard, LocationCard, TimelineCard } from "../../components/ComplaintParts";
import { ErrorBox, PriorityBadge, Section, Spinner, StatusBadge, fmtDate } from "../../components/ui";
import type { ComplaintDetail } from "../../types";

function AIPanel({ c }: { c: ComplaintDetail }) {
  const a = c.ai_analysis;
  if (!a) return null;
  const ents = a.entities as Record<string, { text?: string } | null>;
  return (
    <Section title="AI analysis (recommendation only)">
      <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
        <div className="text-slate-500">Language</div><div>{a.language}</div>
        <div className="text-slate-500">Category</div><div>{a.category_pred} {a.category_confidence != null && <span className="text-xs text-slate-400">({Math.round(a.category_confidence * 100)}%)</span>}</div>
        <div className="text-slate-500">Method</div><div className="text-xs">{a.category_method}</div>
        <div className="text-slate-500">Priority</div><div><PriorityBadge priority={a.priority_pred ?? "normal"} /> <span className="text-xs text-slate-400">{a.priority_details?.method}</span></div>
        {["street", "landmark", "locality", "duration"].map((k) => (
          <div key={k} className="contents"><div className="text-slate-500 capitalize">{k}</div><div>{ents?.[k]?.text ?? "—"}</div></div>
        ))}
      </div>
      {(a.priority_details?.reasons?.length ?? 0) > 0 && (
        <ul className="mt-2 list-disc pl-5 text-xs text-slate-600">{a.priority_details.reasons!.map((r) => <li key={r}>{r}</li>)}</ul>
      )}
      {a.transcript && <p className="mt-2 text-xs text-slate-600"><b>Voice transcript:</b> {a.transcript}</p>}
      <p className="mt-2 text-xs text-slate-500">Normalized text: {c.normalized_text}</p>
    </Section>
  );
}

function Actions({ c, reload }: { c: ComplaintDetail; reload: (d?: ComplaintDetail) => void }) {
  const [type, setType] = useState("progress");
  const [msg, setMsg] = useState("");
  const [date, setDate] = useState("");
  const [resolveMsg, setResolveMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [comparison, setComparison] = useState<Record<string, unknown> | null>(null);

  const go = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      const r = await fn();
      if (r && typeof r === "object" && "public_id" in r) reload(r as ComplaintDetail);
      else reload();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (c.status === "closed") return <Section title="Actions"><p className="text-sm text-slate-500">Closed – the citizen confirmed the resolution.</p></Section>;
  const canAck = ["submitted", "assigned", "reopened"].includes(c.status);
  const hasCompletion = c.media.some((m) => m.kind === "completion_photo");

  return (
    <Section title="Department actions">
      <ErrorBox error={error} />
      {canAck && (
        <button className="btn-primary mb-4 w-full" disabled={busy} onClick={() => go(() => api(`/api/officer/complaints/${c.id}/acknowledge`, { method: "POST" }))}>
          Acknowledge complaint
        </button>
      )}
      {c.status !== "resolved" && (
        <form className="space-y-2" onSubmit={(e) => {
          e.preventDefault();
          go(async () => {
            const r = await api(`/api/officer/complaints/${c.id}/updates`, { method: "POST", json: { update_type: type, message: msg, expected_completion_date: date ? new Date(date).toISOString() : null } });
            setMsg(""); setDate("");
            return r;
          });
        }}>
          <label className="label">Post an update to the citizen</label>
          <select className="input" value={type} onChange={(e) => setType(e.target.value)}>
            <option value="progress">Progress update</option>
            <option value="expected_date">Expected completion date</option>
            <option value="delay">Explain a delay</option>
            <option value="note">Note</option>
          </select>
          <textarea className="input" rows={3} required minLength={3} value={msg} onChange={(e) => setMsg(e.target.value)}
            placeholder="e.g. Road repair work will begin after the material arrives." />
          {(type === "expected_date" || type === "progress") && (
            <div><label className="label">Expected completion date {type === "expected_date" ? "(required)" : "(optional)"}</label>
              <input className="input" type="date" value={date} onChange={(e) => setDate(e.target.value)} required={type === "expected_date"} /></div>
          )}
          <button className="btn-secondary w-full" disabled={busy}>Post update</button>
          <p className="text-xs text-slate-500">CivicAI explains your update to the citizen in simple language – it never adds facts.</p>
        </form>
      )}
      {c.status !== "resolved" && (
        <div className="mt-5 border-t pt-4">
          <label className="label">Completion photograph</label>
          <input type="file" accept="image/jpeg,image/png,image/webp" className="text-sm" disabled={busy}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) go(async () => {
                const r = await upload<{ comparison: Record<string, unknown> | null; note: string | null }>(`/api/officer/complaints/${c.id}/completion-photo`, f, f.name);
                setComparison(r.comparison ?? { hint: r.note });
              });
            }} />
          {comparison && <div className="mt-2 rounded-lg bg-slate-50 p-2 text-xs">AI comparison: <b>{String(comparison.hint)}</b></div>}
          <textarea className="input mt-3" rows={2} placeholder="Describe the work done" value={resolveMsg} onChange={(e) => setResolveMsg(e.target.value)} />
          <button className="btn-primary mt-2 w-full" disabled={busy || !hasCompletion || resolveMsg.trim().length < 3}
            onClick={() => go(() => postForm(`/api/officer/complaints/${c.id}/resolve`, { message: resolveMsg }))}>
            Mark as resolved
          </button>
          {!hasCompletion && <p className="mt-1 text-xs text-slate-500">Upload a completion photo first.</p>}
        </div>
      )}
      {c.status === "resolved" && <p className="text-sm text-slate-600">Waiting for the citizen to confirm the resolution.</p>}
    </Section>
  );
}

function ResolutionEvidence({ c }: { c: ComplaintDetail }) {
  if (!c.resolution_evidence?.length) return null;
  const r = c.resolution_evidence[c.resolution_evidence.length - 1];
  return (
    <Section title="AI-assisted resolution check">
      <p className="text-sm font-medium">{r.hint}</p>
      <div className="mt-2 grid grid-cols-2 gap-1 text-xs text-slate-600">
        <div>Same-scene confidence</div><div>{String(r.comparison.same_scene_confidence)}</div>
        <div>Structural similarity (SSIM)</div><div>{String(r.comparison.ssim)}</div>
        <div>Changed area</div><div>{String(r.comparison.changed_area_pct)}%</div>
        <div>Feature matches</div><div>{String(r.comparison.feature_matches)}</div>
      </div>
      <p className="mt-2 text-xs text-slate-400">Supporting evidence only – the citizen's confirmation decides.</p>
    </Section>
  );
}

export default function OfficerComplaint({ adminView = false }: { adminView?: boolean }) {
  const { id } = useParams();
  const [c, setC] = useState<ComplaintDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback((d?: ComplaintDetail) => {
    if (d) return setC(d);
    api<ComplaintDetail>(`/api/complaints/${id}`).then(setC).catch((e) => setError(e.message));
  }, [id]);
  useEffect(() => {
    load();
  }, [load]);

  if (error) return <ErrorBox error={error} />;
  if (!c) return <Spinner label="Loading…" />;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="font-mono text-xl font-bold">{c.public_id}</h1>
        <StatusBadge status={c.status} />
        <PriorityBadge priority={c.priority} />
        {c.is_overdue && <span className="rounded-full bg-rose-600 px-2 py-0.5 text-xs font-semibold text-white">OVERDUE · level {c.escalation_level}</span>}
        {c.needs_human_review && <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-800">Emergency suggestion awaiting human review</span>}
      </div>
      <div className="grid gap-4 lg:grid-cols-[1fr_380px]">
        <div className="space-y-4">
          <Section title="Complaint">
            <div className="rounded-lg bg-slate-50 p-3 text-sm">{c.formal_text}</div>
            <p className="mt-3 text-sm text-slate-600"><span className="text-slate-500">Citizen's own words ({c.original_language}):</span> “{c.original_text}”</p>
            <div className="mt-3 grid grid-cols-2 gap-2 text-xs text-slate-600">
              <div>Citizen: {c.citizen?.name}{adminView && c.citizen?.email ? ` · ${c.citizen.email}` : ""}</div>
              <div>Inputs: {c.input_modes.join(", ")}</div>
              <div>Acknowledge by: {fmtDate(c.due_ack_at)}</div>
              <div>Resolve by: {fmtDate(c.due_resolve_at)}</div>
              <div>Assigned: {c.assignment?.officer ?? "—"} ({c.assignment?.department})</div>
              <div>Formal text: {c.formal_text_source}</div>
            </div>
            {c.group && <p className="mt-3 rounded-lg bg-sky-50 p-2 text-xs text-sky-800">Community issue: {c.group.report_count} related citizen reports ({c.group.label}).</p>}
          </Section>
          <AIPanel c={c} />
          <TimelineCard c={c} />
        </div>
        <div className="space-y-4">
          {!adminView && <Actions c={c} reload={load} />}
          <ResolutionEvidence c={c} />
          <LocationCard c={c} />
          <EvidenceCard c={c} />
        </div>
      </div>
    </div>
  );
}
