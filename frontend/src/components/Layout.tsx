import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import type { Notification } from "../types";
import { fmtDate } from "./ui";

const NAV: Record<string, { to: string; label: string }[]> = {
  citizen: [
    { to: "/citizen/new", label: "Report a problem" },
    { to: "/citizen", label: "My complaints" },
  ],
  officer: [{ to: "/officer", label: "Assigned complaints" }],
  dept_head: [{ to: "/officer", label: "Department complaints" }],
  admin: [{ to: "/admin", label: "Admin dashboard" }],
};

function Bell() {
  const [items, setItems] = useState<Notification[]>([]);
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const { user } = useAuth();

  useEffect(() => {
    const load = () => api<Notification[]>("/api/notifications").then(setItems).catch(() => undefined);
    load();
    const t = setInterval(load, 20000);
    return () => clearInterval(t);
  }, []);

  const unread = items.filter((n) => !n.is_read).length;
  const openItem = async (n: Notification) => {
    if (!n.is_read) await api(`/api/notifications/${n.id}/read`, { method: "POST" }).catch(() => undefined);
    setItems((xs) => xs.map((x) => (x.id === n.id ? { ...x, is_read: true } : x)));
    setOpen(false);
    if (n.complaint_id) {
      const base = user?.role === "citizen" ? "/citizen/complaints" : user?.role === "admin" ? "/admin/complaints" : "/officer/complaints";
      navigate(`${base}/${n.complaint_id}`);
    }
  };

  return (
    <div className="relative">
      <button className="btn-secondary relative !px-3" onClick={() => setOpen((o) => !o)} aria-label="Notifications">
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0" />
        </svg>
        {unread > 0 && (
          <span className="absolute -top-1 -right-1 grid h-5 min-w-5 place-items-center rounded-full bg-rose-600 px-1 text-[10px] font-bold text-white">
            {unread}
          </span>
        )}
      </button>
      {open && (
        <div className="absolute right-0 z-[1000] mt-2 max-h-[70vh] w-96 overflow-y-auto rounded-xl border border-slate-200 bg-white shadow-xl">
          <div className="flex items-center justify-between border-b px-4 py-2 text-sm font-semibold">
            Notifications
            <button
              className="text-xs font-medium text-brand-700"
              onClick={async () => {
                await api("/api/notifications/read-all", { method: "POST" });
                setItems((xs) => xs.map((x) => ({ ...x, is_read: true })));
              }}
            >
              Mark all read
            </button>
          </div>
          {items.length === 0 && <div className="p-4 text-sm text-slate-500">No notifications yet.</div>}
          {items.map((n) => (
            <button key={n.id} onClick={() => openItem(n)} className={`block w-full border-b px-4 py-3 text-left text-sm hover:bg-slate-50 ${n.is_read ? "" : "bg-brand-50"}`}>
              <div className="font-medium text-slate-900">{n.title}</div>
              <div className="mt-0.5 text-slate-600">{n.body}</div>
              <div className="mt-1 text-xs text-slate-400">{fmtDate(n.created_at)}</div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export default function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  if (!user) return null;
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-[999] border-b border-slate-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center gap-6 px-4 py-3">
          <Link to="/" className="flex items-center gap-2 font-bold text-brand-900">
            <img src="/favicon.svg" className="h-8 w-8" alt="" />
            CivicAI
          </Link>
          <nav className="flex gap-1">
            {(NAV[user.role] ?? []).map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                end
                className={({ isActive }) =>
                  `rounded-lg px-3 py-2 text-sm font-medium ${isActive ? "bg-brand-50 text-brand-900" : "text-slate-600 hover:bg-slate-100"}`
                }
              >
                {n.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            <div className="hidden text-right text-xs sm:block">
              <div className="font-semibold text-slate-800">{user.full_name}</div>
              <div className="text-slate-500">{user.department ?? user.role}</div>
            </div>
            <Bell />
            <button
              className="btn-secondary"
              onClick={() => {
                logout();
                navigate("/login");
              }}
            >
              Log out
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  );
}
