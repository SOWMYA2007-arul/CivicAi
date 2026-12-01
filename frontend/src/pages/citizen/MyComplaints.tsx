import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { Empty, ErrorBox, PriorityBadge, Spinner, StatusBadge, fmtDate } from "../../components/ui";
import type { ComplaintSummary } from "../../types";

export default function MyComplaints() {
  const [rows, setRows] = useState<ComplaintSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<ComplaintSummary[]>("/api/complaints/mine").then(setRows).catch((e) => setError(e.message));
  }, []);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-bold">My complaints</h1>
        <Link to="/citizen/new" className="btn-primary">+ Report a problem</Link>
      </div>
      <ErrorBox error={error} />
      {!rows && !error && <Spinner label="Loading…" />}
      {rows && rows.length === 0 && <Empty>You have not reported any problems yet.</Empty>}
      <div className="grid gap-3">
        {rows?.map((c) => (
          <Link key={c.id} to={`/citizen/complaints/${c.id}`} className="card block p-4 hover:border-brand-500">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-sm font-semibold">{c.public_id}</span>
              <StatusBadge status={c.status} />
              <PriorityBadge priority={c.priority} />
              {c.is_overdue && <span className="text-xs font-semibold text-rose-600">overdue</span>}
              {c.status === "resolved" && <span className="text-xs font-semibold text-emerald-700">please confirm resolution</span>}
              <span className="ml-auto text-xs text-slate-500">{fmtDate(c.created_at)}</span>
            </div>
            <div className="mt-2 text-sm text-slate-700">{c.formal_text}</div>
            <div className="mt-1 text-xs text-slate-500">{c.category_name} · {c.department}</div>
          </Link>
        ))}
      </div>
    </div>
  );
}
