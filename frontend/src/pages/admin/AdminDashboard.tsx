import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../../api";
import MapView from "../../components/MapView";
import { Empty, ErrorBox, PriorityBadge, Section, Spinner, Stat, StatusBadge, fmtDate } from "../../components/ui";
import type { ComplaintSummary } from "../../types";

const CAT_COLORS: Record<string, string> = {
  garbage: "#16a34a", road_damage: "#a16207", streetlight: "#eab308", water_leakage: "#0284c7", drainage: "#7c3aed",
  fallen_tree: "#15803d", stray_animals: "#db2777", public_infrastructure: "#64748b", other: "#94a3b8",
};

function useLoad<T>(url: string, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reload = () => api<T>(url).then(setData).catch((e) => setError(e.message));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { setData(null); reload(); }, deps);
  return { data, error, reload, setData };
}

function Wrap<T>({ s, children }: { s: { data: T | null; error: string | null }; children: (d: T) => ReactNode }) {
  if (s.error) return <ErrorBox error={s.error} />;
  if (!s.data) return <Spinner label="Loading…" />;
  return <>{children(s.data)}</>;
}

const toRows = (o: Record<string, number>) => Object.entries(o).map(([name, value]) => ({ name, value }));

function Overview() {
  const [syn, setSyn] = useState(false);
  const s = useLoad<Record<string, unknown> & { by_category: Record<string, number>; by_status: Record<string, number>; by_language: Record<string, number>; by_priority: Record<string, number> }>(
    `/api/admin/stats?include_synthetic=${syn}`, [syn]);
  const ts = useLoad<{ months: string[]; data: Record<string, number | string>[] }>("/api/admin/analytics/timeseries?months=18");
  return (
    <div className="space-y-4">
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={syn} onChange={(e) => setSyn(e.target.checked)} /> Include synthetic historical seed data</label>
      <Wrap s={s}>{(d) => (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-6">
            <Stat label="Total" value={String(d.total)} />
            <Stat label="Active" value={String(d.active)} />
            <Stat label="Overdue" value={String(d.overdue)} tone="text-rose-600" />
            <Stat label="Emergency reviews" value={String(d.emergency_pending_review)} tone="text-rose-600" />
            <Stat label="Avg resolution (h)" value={d.avg_resolution_hours == null ? "—" : String(d.avg_resolution_hours)} />
            <Stat label="Community groups" value={String(d.groups)} />
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            {([["Complaints by category", d.by_category], ["Complaints by status", d.by_status], ["By language", d.by_language], ["By priority", d.by_priority]] as const).map(([t, o]) => (
              <Section key={t} title={t}>
                <ResponsiveContainer width="100%" height={220}>
                  <BarChart data={toRows(o)} layout="vertical" margin={{ left: 40 }}>
                    <CartesianGrid strokeDasharray="3 3" horizontal={false} />
                    <XAxis type="number" allowDecimals={false} />
                    <YAxis type="category" dataKey="name" width={140} tick={{ fontSize: 12 }} />
                    <Tooltip />
                    <Bar dataKey="value" fill="#0f766e" radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </Section>
            ))}
          </div>
        </>
      )}</Wrap>
      <Section title="Monthly complaints by category (includes synthetic history)">
        <Wrap s={ts}>{(d) => (
          <ResponsiveContainer width="100%" height={280}>
            <LineChart data={d.data}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="month" tick={{ fontSize: 11 }} />
              <YAxis allowDecimals={false} />
              <Tooltip /><Legend />
              {Object.keys(CAT_COLORS).map((k) => <Line key={k} type="monotone" dataKey={k} stroke={CAT_COLORS[k]} dot={false} strokeWidth={2} />)}
            </LineChart>
          </ResponsiveContainer>
        )}</Wrap>
      </Section>
    </div>
  );
}

function Complaints() {
  const [q, setQ] = useState("");
  const s = useLoad<ComplaintSummary[]>(`/api/admin/complaints?${q}`, [q]);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        {[["All", ""], ["Overdue", "overdue=true"], ["Emergency", "priority=emergency"], ["Reopened", "status=reopened"], ["Resolved (awaiting citizen)", "status=resolved"]].map(([l, v]) => (
          <button key={l} onClick={() => setQ(v)} className={`rounded-full px-3 py-1 text-sm ${q === v ? "bg-brand-700 text-white" : "border border-slate-300 bg-white"}`}>{l}</button>
        ))}
      </div>
      <Wrap s={s}>{(rows) => rows.length === 0 ? <Empty>No complaints.</Empty> : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs text-slate-500 uppercase"><tr><th className="p-3">ID</th><th className="p-3">Category</th><th className="p-3">Department</th><th className="p-3">Priority</th><th className="p-3">Status</th><th className="p-3">Group</th><th className="p-3">Created</th></tr></thead>
            <tbody>{rows.map((c) => (
              <tr key={c.id} className="border-t">
                <td className="p-3 font-mono text-xs"><Link className="text-brand-700 underline" to={`/admin/complaints/${c.id}`}>{c.public_id}</Link></td>
                <td className="p-3">{c.category_name}</td><td className="p-3 text-xs">{c.department}</td>
                <td className="p-3"><PriorityBadge priority={c.priority} /></td>
                <td className="p-3"><StatusBadge status={c.status} />{c.is_overdue && <span className="ml-1 text-[10px] font-bold text-rose-600">OVERDUE L{c.escalation_level}</span>}</td>
                <td className="p-3 text-xs">{c.group_id ?? "—"}</td><td className="p-3 text-xs">{fmtDate(c.created_at)}</td>
              </tr>))}
            </tbody>
          </table>
        </div>
      )}</Wrap>
    </div>
  );
}

interface ReviewItem { analysis_id: number; complaint_id: number; public_id: string; text: string; language: string; category_pred: string; category_confidence: number; category_method: string; priority_pred: string; priority_reasons: string[]; needs_human_review: boolean; current_category: string; current_priority: string }

function AIReview() {
  const s = useLoad<ReviewItem[]>("/api/admin/ai-review");
  const cats = useLoad<{ code: string; name: string }[]>("/api/admin/categories");
  const act = async (id: number, body: object) => { await api(`/api/admin/ai-review/${id}`, { method: "POST", json: body }); s.reload(); };
  return (
    <Wrap s={s}>{(rows) => rows.length === 0 ? <Empty>No AI predictions waiting for review.</Empty> : (
      <div className="space-y-3">
        <p className="text-sm text-slate-600">Emergency suggestions and low-confidence classifications need a human decision. Corrections are stored and can be used as new training data.</p>
        {rows.map((r) => (
          <ReviewCard key={r.analysis_id} r={r} cats={cats.data ?? []} onAct={act} />
        ))}
      </div>
    )}</Wrap>
  );
}

function ReviewCard({ r, cats, onAct }: { r: ReviewItem; cats: { code: string; name: string }[]; onAct: (id: number, b: object) => void }) {
  const [cat, setCat] = useState(r.current_category);
  const [prio, setPrio] = useState(r.current_priority);
  return (
    <div className={`card p-4 ${r.needs_human_review ? "border-rose-300" : ""}`}>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Link to={`/admin/complaints/${r.complaint_id}`} className="font-mono font-semibold text-brand-700">{r.public_id}</Link>
        <PriorityBadge priority={r.priority_pred} />
        <span className="text-xs text-slate-500">{r.language} · {r.category_pred} ({Math.round((r.category_confidence ?? 0) * 100)}%) · {r.category_method}</span>
      </div>
      <p className="mt-2 text-sm">“{r.text}”</p>
      {r.priority_reasons.length > 0 && <ul className="mt-1 list-disc pl-5 text-xs text-slate-600">{r.priority_reasons.map((x) => <li key={x}>{x}</li>)}</ul>}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button className="btn-primary !py-1" onClick={() => onAct(r.analysis_id, { action: "accept" })}>Accept AI suggestion</button>
        <select className="input !w-48 !py-1" value={cat} onChange={(e) => setCat(e.target.value)}>{cats.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}</select>
        <select className="input !w-36 !py-1" value={prio} onChange={(e) => setPrio(e.target.value)}>{["normal", "high", "emergency"].map((p) => <option key={p}>{p}</option>)}</select>
        <button className="btn-secondary !py-1" onClick={() => onAct(r.analysis_id, { action: "correct", category: cat, priority: prio })}>Save correction</button>
      </div>
    </div>
  );
}

interface Group { id: number; label: string; category: string; method: string; report_count: number; centroid: { lat: number | null; lng: number | null }; complaints: { id: number; public_id: string; status: string; priority: string; text: string; language: string; created_at: string }[] }

function Groups() {
  const s = useLoad<Group[]>("/api/admin/groups");
  const [msg, setMsg] = useState<string | null>(null);
  const recluster = async () => {
    setMsg("Running DBSCAN…");
    const r = await api<{ complaints_considered: number; groups: unknown[]; embedding: string }>("/api/admin/groups/recluster", { method: "POST" });
    setMsg(`Re-clustered ${r.complaints_considered} complaints into ${r.groups.length} groups (embeddings: ${r.embedding}).`);
    s.reload();
  };
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3"><button className="btn-secondary" onClick={recluster}>Re-cluster last 30 days (DBSCAN)</button>{msg && <span className="text-sm text-slate-600">{msg}</span>}</div>
      <Wrap s={s}>{(rows) => rows.length === 0 ? <Empty>No community-level issues detected yet. They appear when several citizens report the same problem nearby.</Empty> : (
        <div className="grid gap-3 md:grid-cols-2">{rows.map((g) => (
          <div key={g.id} className="card p-4">
            <div className="flex items-center justify-between"><div className="font-semibold">{g.label}</div><span className="rounded-full bg-sky-100 px-2 py-0.5 text-xs font-bold text-sky-800">{g.report_count} reports</span></div>
            <div className="text-xs text-slate-500">{g.category} · linked by {g.method}</div>
            <ul className="mt-2 space-y-1 text-sm">{g.complaints.map((c) => (
              <li key={c.id} className="flex gap-2"><Link className="font-mono text-xs text-brand-700" to={`/admin/complaints/${c.id}`}>{c.public_id}</Link><span className="text-xs text-slate-400">[{c.language}]</span><span className="line-clamp-1 text-xs">{c.text}</span></li>
            ))}</ul>
          </div>))}
        </div>
      )}</Wrap>
    </div>
  );
}

function Escalations() {
  const s = useLoad<{ id: number; complaint_id: number; public_id: string; level: number; trigger: string; reason: string; to: string | null; at: string; status: string }[]>("/api/admin/escalations");
  const [msg, setMsg] = useState<string | null>(null);
  const run = async () => {
    const r = await api<{ escalations: unknown[] }>("/api/admin/escalations/run", { method: "POST" });
    setMsg(`${r.escalations.length} new escalation(s).`);
    s.reload();
  };
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3"><button className="btn-secondary" onClick={run}>Run deadline check now</button>{msg && <span className="text-sm">{msg}</span>}
        <span className="text-xs text-slate-500">The scheduler also runs automatically. Deadlines: backend/config/escalation.json</span></div>
      <Wrap s={s}>{(rows) => rows.length === 0 ? <Empty>No escalations.</Empty> : (
        <div className="card overflow-x-auto"><table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs text-slate-500 uppercase"><tr><th className="p-3">Complaint</th><th className="p-3">Level</th><th className="p-3">Reason</th><th className="p-3">Escalated to</th><th className="p-3">When</th><th className="p-3">Status</th></tr></thead>
          <tbody>{rows.map((e) => (
            <tr key={e.id} className="border-t"><td className="p-3 font-mono text-xs"><Link className="text-brand-700" to={`/admin/complaints/${e.complaint_id}`}>{e.public_id}</Link></td>
              <td className="p-3">L{e.level}</td><td className="p-3">{e.reason}</td><td className="p-3">{e.to}</td><td className="p-3 text-xs">{fmtDate(e.at)}</td><td className="p-3"><StatusBadge status={e.status} /></td></tr>))}
          </tbody></table></div>
      )}</Wrap>
    </div>
  );
}

interface Hotspot { category: string; center: { lat: number; lng: number }; report_count: number; months_active: number; last_90_days: number; trend_ratio: number; risk_score: number; risk_level: string; localities: string[]; interpretation: string }

function Hotspots() {
  const s = useLoad<{ hotspots: Hotspot[]; points_used: number; synthetic_points: number; disclaimer: string }>("/api/admin/analytics/hotspots");
  const pts = useLoad<{ lat: number; lng: number; category: string }[]>("/api/admin/analytics/points");
  return (
    <div className="space-y-4">
      <Section title="Complaint map (all historical complaints)">
        <Wrap s={pts}>{(p) => (
          <MapView height={420} center={[13.03, 80.22]} zoom={11} points={[
            ...p.map((x) => ({ lat: x.lat, lng: x.lng, color: CAT_COLORS[x.category] ?? "#64748b", radius: 4 })),
            ...(s.data?.hotspots ?? []).map((h) => ({ lat: h.center.lat, lng: h.center.lng, radius: 18, color: h.risk_level === "high" ? "#e11d48" : h.risk_level === "medium" ? "#f97316" : "#facc15",
              popup: <div><b>{h.category}</b><br />{h.report_count} reports · risk {h.risk_level}</div> })),
          ]} />
        )}</Wrap>
        <div className="mt-2 flex flex-wrap gap-3 text-xs">{Object.entries(CAT_COLORS).map(([k, c]) => <span key={k} className="flex items-center gap-1"><span className="h-3 w-3 rounded-full" style={{ background: c }} />{k}</span>)}</div>
      </Section>
      <Wrap s={s}>{(d) => (
        <Section title={`Recurring hotspots (${d.hotspots.length})`} right={<span className="text-xs text-slate-500">{d.points_used} points ({d.synthetic_points} synthetic)</span>}>
          <p className="mb-3 text-xs text-amber-700">{d.disclaimer}</p>
          <div className="grid gap-3 md:grid-cols-2">{d.hotspots.map((h, i) => (
            <div key={i} className="rounded-lg border p-3 text-sm">
              <div className="flex items-center justify-between"><b>{h.category.replace("_", " ")}</b>
                <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${h.risk_level === "high" ? "bg-rose-100 text-rose-700" : h.risk_level === "medium" ? "bg-orange-100 text-orange-700" : "bg-yellow-100 text-yellow-800"}`}>{h.risk_level} risk · {h.risk_score}</span></div>
              <div className="text-xs text-slate-500">{h.localities.join(", ")}</div>
              <div className="mt-1 text-xs">{h.report_count} reports · active in {h.months_active} months · {h.last_90_days} in last 90 days · trend ×{h.trend_ratio}</div>
            </div>))}
          </div>
        </Section>
      )}</Wrap>
    </div>
  );
}

function Setup() {
  const depts = useLoad<{ id: number; code: string; name: string; officers: number; is_simulated: boolean }[]>("/api/admin/departments");
  const cats = useLoad<{ id: number; code: string; name: string; department_id: number }[]>("/api/admin/categories");
  const offs = useLoad<{ id: number; name: string; email: string; designation: string; level: number; department: string; is_active: boolean }[]>("/api/admin/officers");
  const [f, setF] = useState({ full_name: "", email: "", password: "", department_id: "", designation: "Assistant Engineer", level: "1" });
  const [err, setErr] = useState<string | null>(null);
  const createOfficer = async () => {
    setErr(null);
    try {
      await api("/api/admin/officers", { method: "POST", json: { ...f, department_id: Number(f.department_id), level: Number(f.level) } });
      setF({ ...f, full_name: "", email: "", password: "" });
      offs.reload();
    } catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Section title="Category → department mapping (configurable)">
        <Wrap s={cats}>{(cs) => (
          <table className="w-full text-sm"><tbody>{cs.map((c) => (
            <tr key={c.id} className="border-t"><td className="py-2">{c.name}</td><td className="py-2">
              <select className="input !py-1" value={c.department_id} onChange={async (e) => { await api(`/api/admin/categories/${c.id}`, { method: "PATCH", json: { department_id: Number(e.target.value) } }); cats.reload(); }}>
                {(depts.data ?? []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select></td></tr>))}</tbody></table>
        )}</Wrap>
      </Section>
      <Section title="Departments (simulated)">
        <Wrap s={depts}>{(ds) => <ul className="space-y-1 text-sm">{ds.map((d) => <li key={d.id} className="flex justify-between"><span>{d.name} <span className="text-xs text-slate-400">{d.code}</span></span><span className="text-xs text-slate-500">{d.officers} officers{d.is_simulated ? " · simulated" : ""}</span></li>)}</ul>}</Wrap>
      </Section>
      <Section title="Officers">
        <Wrap s={offs}>{(os) => (
          <div className="max-h-96 overflow-y-auto"><table className="w-full text-sm"><tbody>{os.map((o) => (
            <tr key={o.id} className="border-t"><td className="py-1.5">{o.name}<div className="text-xs text-slate-400">{o.email}</div></td><td className="text-xs">{o.department}<div className="text-slate-400">{o.designation} · L{o.level}</div></td>
              <td><button className="text-xs text-brand-700" onClick={async () => { await api(`/api/admin/officers/${o.id}/toggle`, { method: "POST" }); offs.reload(); }}>{o.is_active ? "Deactivate" : "Activate"}</button></td></tr>))}</tbody></table></div>
        )}</Wrap>
      </Section>
      <Section title="Add officer">
        <div className="grid grid-cols-2 gap-2">
          <input className="input" placeholder="Full name" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} />
          <input className="input" placeholder="Email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
          <input className="input" placeholder="Temporary password" type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
          <select className="input" value={f.department_id} onChange={(e) => setF({ ...f, department_id: e.target.value })}><option value="">Department…</option>{(depts.data ?? []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
          <input className="input" placeholder="Designation" value={f.designation} onChange={(e) => setF({ ...f, designation: e.target.value })} />
          <select className="input" value={f.level} onChange={(e) => setF({ ...f, level: e.target.value })}><option value="1">Field officer</option><option value="2">Department head</option></select>
        </div>
        <ErrorBox error={err} />
        <button className="btn-primary mt-3" onClick={createOfficer}>Create officer</button>
      </Section>
    </div>
  );
}

function SystemTab() {
  const ai = useLoad<Record<string, { status: string; method: string }>>("/api/system/ai-status");
  const logs = useLoad<{ id: number; user: string; action: string; entity_type: string; entity_id: number | null; at: string; ip: string | null }[]>("/api/admin/audit-logs?limit=100");
  const tone = (s: string) => (s === "active" ? "bg-emerald-100 text-emerald-800" : s === "simulated" ? "bg-sky-100 text-sky-800" : "bg-amber-100 text-amber-800");
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Section title="AI component status (implemented / fallback / not installed)">
        <Wrap s={ai}>{(d) => <ul className="space-y-1.5 text-sm">{Object.entries(d).map(([k, v]) => (
          <li key={k} className="flex items-start justify-between gap-3"><span className="font-medium">{k.replaceAll("_", " ")}</span><span className="text-right"><span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${tone(v.status)}`}>{v.status}</span><div className="text-xs text-slate-500">{v.method}</div></span></li>))}</ul>}</Wrap>
      </Section>
      <Section title="Audit log (latest 100)">
        <Wrap s={logs}>{(rows) => <div className="max-h-[520px] overflow-y-auto"><table className="w-full text-xs"><tbody>{rows.map((r) => (
          <tr key={r.id} className="border-t"><td className="py-1 pr-2 text-slate-400">{fmtDate(r.at)}</td><td className="pr-2">{r.user}</td><td className="pr-2 font-medium">{r.action}</td><td>{r.entity_type} {r.entity_id ?? ""}</td></tr>))}</tbody></table></div>}</Wrap>
      </Section>
    </div>
  );
}

const TABS: [string, () => ReactNode][] = [
  ["Overview", () => <Overview />], ["Complaints", () => <Complaints />], ["AI review", () => <AIReview />],
  ["Community groups", () => <Groups />], ["Escalations", () => <Escalations />], ["Hotspots", () => <Hotspots />],
  ["Departments & officers", () => <Setup />], ["System & audit", () => <SystemTab />],
];

export default function AdminDashboard() {
  const [tab, setTab] = useState(0);
  return (
    <div className="space-y-5">
      <div><h1 className="text-xl font-bold">Administration</h1><p className="text-sm text-slate-500">City-wide monitoring, AI review and analytics</p></div>
      <div className="flex flex-wrap gap-1 border-b">
        {TABS.map(([t], i) => (
          <button key={t} onClick={() => setTab(i)} className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${i === tab ? "border-brand-700 text-brand-900" : "border-transparent text-slate-500 hover:text-slate-800"}`}>{t}</button>
        ))}
      </div>
      {TABS[tab][1]()}
    </div>
  );
}
