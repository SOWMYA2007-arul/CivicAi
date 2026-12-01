import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { ErrorBox } from "../components/ui";
import { AuthShell } from "./Login";

export default function Register() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [form, setForm] = useState({ full_name: "", email: "", phone: "", password: "", preferred_language: "en" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await register(form);
      navigate("/citizen/new");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title="Create a citizen account" subtitle="Your contact details are never shown to department officers.">
      <form onSubmit={submit} className="space-y-4">
        <div><label className="label">Full name</label><input className="input" value={form.full_name} onChange={set("full_name")} required minLength={2} /></div>
        <div><label className="label">Email</label><input className="input" type="email" value={form.email} onChange={set("email")} required /></div>
        <div><label className="label">Mobile (optional)</label><input className="input" value={form.phone} onChange={set("phone")} pattern="[0-9+\- ]{7,20}" /></div>
        <div>
          <label className="label">Password</label>
          <input className="input" type="password" value={form.password} onChange={set("password")} required minLength={8} />
          <p className="mt-1 text-xs text-slate-500">At least 8 characters with letters and numbers.</p>
        </div>
        <div>
          <label className="label">Preferred language</label>
          <select className="input" value={form.preferred_language} onChange={set("preferred_language")}>
            <option value="en">English</option>
            <option value="ta">தமிழ் (Tamil)</option>
            <option value="tanglish">Tanglish</option>
          </select>
        </div>
        <ErrorBox error={error} />
        <button className="btn-primary w-full" disabled={busy}>{busy ? "Creating…" : "Create account"}</button>
      </form>
      <p className="mt-4 text-sm text-slate-600">Already registered? <Link to="/login" className="font-medium text-brand-700">Sign in</Link></p>
    </AuthShell>
  );
}
