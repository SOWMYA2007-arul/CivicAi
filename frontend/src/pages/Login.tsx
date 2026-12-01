import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { homeFor, useAuth } from "../auth";
import { ErrorBox } from "../components/ui";

const DEMO = [
  { label: "Citizen", email: "citizen@civicai.demo", password: "Citizen@123" },
  { label: "Roads officer", email: "road.officer@civicai.demo", password: "Officer@123" },
  { label: "Water officer", email: "water.officer@civicai.demo", password: "Officer@123" },
  { label: "Admin", email: "admin@civicai.demo", password: "Admin@123" },
];

export function AuthShell({ children, title, subtitle }: { children: React.ReactNode; title: string; subtitle: string }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="hidden flex-col justify-between bg-brand-900 p-12 text-white lg:flex">
        <div className="flex items-center gap-2 text-lg font-bold">
          <img src="/favicon.svg" className="h-9 w-9" alt="" /> CivicAI
        </div>
        <div>
          <h1 className="text-4xl leading-tight font-bold">Report civic problems in Tamil, English or Tanglish.</h1>
          <p className="mt-4 max-w-md text-brand-100">
            CivicAI understands your complaint, asks only what is missing, routes it to the right department and keeps you
            informed until it is fixed.
          </p>
          <p className="mt-6 font-medium text-brand-100">“Enga street la rendu naala garbage edukala.”</p>
        </div>
        <p className="text-xs text-brand-100/70">Demo build · departments and officers are simulated.</p>
      </div>
      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-md">
          <h2 className="text-2xl font-bold text-slate-900">{title}</h2>
          <p className="mt-1 mb-6 text-sm text-slate-500">{subtitle}</p>
          {children}
        </div>
      </div>
    </div>
  );
}

export default function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const u = await login(email, password);
      navigate(homeFor(u));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title="Sign in" subtitle="Citizens, department officers and administrators use the same login.">
      <form onSubmit={submit} className="space-y-4">
        <div>
          <label className="label">Email</label>
          <input className="input" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus />
        </div>
        <div>
          <label className="label">Password</label>
          <input className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </div>
        <ErrorBox error={error} />
        <button className="btn-primary w-full" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      </form>
      <p className="mt-4 text-sm text-slate-600">
        New citizen? <Link to="/register" className="font-medium text-brand-700">Create an account</Link>
      </p>
      <div className="mt-8 rounded-xl border border-slate-200 bg-white p-4">
        <div className="label">Demo accounts (seeded)</div>
        <div className="mt-2 grid grid-cols-2 gap-2">
          {DEMO.map((d) => (
            <button key={d.email} type="button" className="btn-secondary !justify-start text-left"
              onClick={() => { setEmail(d.email); setPassword(d.password); }}>
              {d.label}
            </button>
          ))}
        </div>
      </div>
    </AuthShell>
  );
}
