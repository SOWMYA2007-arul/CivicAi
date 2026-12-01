import { useEffect, useState, type ReactNode } from "react";
import { fetchMediaUrl } from "../api";

export const STATUS_STYLE: Record<string, string> = {
  submitted: "bg-slate-100 text-slate-700",
  assigned: "bg-sky-100 text-sky-800",
  acknowledged: "bg-indigo-100 text-indigo-800",
  in_progress: "bg-amber-100 text-amber-800",
  resolved: "bg-emerald-100 text-emerald-800",
  closed: "bg-emerald-600 text-white",
  reopened: "bg-rose-100 text-rose-800",
};

export const PRIORITY_STYLE: Record<string, string> = {
  normal: "bg-slate-100 text-slate-700",
  high: "bg-orange-100 text-orange-800",
  emergency: "bg-rose-600 text-white",
};

export function Badge({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${className}`}>{children}</span>;
}

export function StatusBadge({ status }: { status: string }) {
  return <Badge className={STATUS_STYLE[status] ?? "bg-slate-100"}>{status.replace("_", " ")}</Badge>;
}

export function PriorityBadge({ priority }: { priority: string }) {
  return <Badge className={PRIORITY_STYLE[priority] ?? "bg-slate-100"}>{priority}</Badge>;
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 text-sm text-slate-500">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-brand-600 border-t-transparent" />
      {label}
    </div>
  );
}

export function ErrorBox({ error }: { error: string | null }) {
  if (!error) return null;
  return <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</div>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-xl border border-dashed border-slate-300 p-8 text-center text-sm text-slate-500">{children}</div>;
}

export function fmtDate(s: string | null | undefined, withTime = true): string {
  if (!s) return "—";
  const d = new Date(s);
  return withTime
    ? d.toLocaleString(undefined, { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
}

/** Image that is fetched with the auth token (media is never public). */
export function AuthedImage({ url, alt, className = "" }: { url: string; alt: string; className?: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let revoke: string | null = null;
    fetchMediaUrl(url)
      .then((u) => {
        revoke = u;
        setSrc(u);
      })
      .catch(() => setFailed(true));
    return () => {
      if (revoke) URL.revokeObjectURL(revoke);
    };
  }, [url]);
  if (failed) return <div className={`grid place-items-center bg-slate-100 text-xs text-slate-400 ${className}`}>image unavailable</div>;
  if (!src) return <div className={`animate-pulse bg-slate-100 ${className}`} />;
  return <img src={src} alt={alt} className={`object-cover ${className}`} />;
}

export function AuthedAudio({ url }: { url: string }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let revoke: string | null = null;
    fetchMediaUrl(url).then((u) => {
      revoke = u;
      setSrc(u);
    }).catch(() => undefined);
    return () => {
      if (revoke) URL.revokeObjectURL(revoke);
    };
  }, [url]);
  return src ? <audio controls src={src} className="w-full" /> : null;
}

export function Section({ title, children, right }: { title: string; children: ReactNode; right?: ReactNode }) {
  return (
    <section className="card p-5">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
        {right}
      </div>
      {children}
    </section>
  );
}

export function Stat({ label, value, tone = "" }: { label: string; value: ReactNode; tone?: string }) {
  return (
    <div className="card p-4">
      <div className="text-xs font-medium text-slate-500">{label}</div>
      <div className={`mt-1 text-2xl font-semibold ${tone}`}>{value}</div>
    </div>
  );
}
