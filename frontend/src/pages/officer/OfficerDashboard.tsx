import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { useAuth } from "../../auth";
import { Empty, ErrorBox, PriorityBadge, Spinner, Stat, StatusBadge, fmtDate } from "../../components/ui";
import type { ComplaintSummary } from "../../types";

interface Stats { department: string; total: number; by_status: Record<string, number>; overdue: number; emergency_open: number }

const FILTERS = [
  { label: "Open", q: "" },
  { label: "New", q: "status=assigned" },
  { label: "In progress", q: "status=in_progress" },
  { label: "Overdue", q: "overdue=true" },
  { label: "Emergency", q: "priority=emergency" },
  { label: "Resolved", q: "status=resolved" },
  { label: "Closed", q: "status=closed" },
];

export default function OfficerDashboard() {
  const { user } = useAuth();
  const [rows, setRows] = useState<ComplaintSummary[] | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [filter, setFilter] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Stats>("/api/officer/stats").then(setStats).catch(() => undefined);
  }, []);
  useEffect(() => {
    setRows(null);
    api<ComplaintSummary[]>(`/api/officer/complaints?${FILTERS[filter].q}`)
      .then((r) => setRows(filter === 0 ? r.filter((c) => !["closed", "resolved"].includes(c.status)) : r))
      .catch((e) => setError(e.message));
  }, [filter]);

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold">{user?.department}</h1>
        <p className="text-sm text-slate-500">Simulated department dashboard · {user?.role === "dept_head" ? "Department head" : "Field officer"}</p>
      </div>
      {stats && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          <Stat label="Total complaints" value={stats.total} />
          <Stat label="Awaiting acknowledgement" value={stats.by_status.assigned ?? 0} />
          <Stat label="In progress" value={stats.by_status.in_progress ?? 0} />
          <Stat label="Overdue" value={stats.overdue} tone="text-rose-600" />
          <Stat label="Open emergencies" value={stats.emergency_open} tone="text-rose-600" />
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {FILTERS.map((f, i) => (
          <button key={f.label} onClick={() => setFilter(i)} className={`rounded-full px-3 py-1 text-sm ${i === filter ? "bg-brand-700 text-white" : "bg-white border border-slate-300"}`}>{f.label}</button>
        ))}
      </div>
      <ErrorBox error={error} />
      {!rows && <Spinner label="Loading…" />}
      {rows?.length === 0 && <Empty>No complaints in this view.</Empty>}
      {rows && rows.length > 0 && (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs text-slate-500 uppercase">
              <tr><th className="p-3">ID</th><th className="p-3">Problem</th><th className="p-3">Area</th><th className="p-3">Priority</th><th className="p-3">Status</th><th className="p-3">Reported</th><th className="p-3" /></tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className={`border-t ${c.is_overdue ? "bg-rose-50/60" : ""}`}>
                  <td className="p-3 font-mono text-xs">{c.public_id}{c.assigned_to_me && <div className="text-[10px] text-brand-700">assigned to me</div>}</td>
                  <td className="max-w-md p-3"><div className="font-medium">{c.category_name}</div><div className="line-clamp-2 text-xs text-slate-500">{c.formal_text}</div></td>
                  <td className="p-3 text-xs">{c.locality ?? "—"}</td>
                  <td className="p-3"><PriorityBadge priority={c.priority} />{c.needs_human_review && <div className="mt-1 text-[10px] text-rose-600">awaiting review</div>}</td>
                  <td className="p-3"><StatusBadge status={c.status} />{c.is_overdue && <div className="mt-1 text-[10px] font-semibold text-rose-600">OVERDUE</div>}</td>
                  <td className="p-3 text-xs text-slate-500">{fmtDate(c.created_at)}</td>
                  <td className="p-3"><Link className="btn-secondary !py-1" to={`/officer/complaints/${c.id}`}>Open</Link></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
