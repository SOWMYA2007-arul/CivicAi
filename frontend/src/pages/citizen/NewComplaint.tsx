import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, upload } from "../../api";
import { ErrorBox, PriorityBadge, Spinner } from "../../components/ui";
import type { IntakeSession, SubmitResult } from "../../types";

const LANG_NAME: Record<string, string> = { en: "English", ta: "Tamil", tanglish: "Tanglish", mixed: "Tamil + English (code-mixed)" };

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-4 border-b border-slate-100 py-1.5 text-sm last:border-0">
      <span className="text-slate-500">{k}</span>
      <span className="text-right font-medium text-slate-800">{v ?? <span className="text-slate-300">—</span>}</span>
    </div>
  );
}

export default function NewComplaint() {
  const [session, setSession] = useState<IntakeSession | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<SubmitResult | null>(null);
  const [recording, setRecording] = useState(false);
  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const bottom = useRef<HTMLDivElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const start = () => {
    setDone(null);
    setError(null);
    api<IntakeSession>("/api/intake/sessions", { method: "POST" }).then(setSession).catch((e) => setError(e.message));
  };
  useEffect(() => {
    start();
  }, []);
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" }); // newer browsers return a Promise here, so no implicit return
  }, [session?.messages.length]);

  const run = async (label: string, fn: () => Promise<IntakeSession | SubmitResult>) => {
    setBusy(label);
    setError(null);
    try {
      const r = await fn();
      if ("session_id" in r) {
        setSession(r);
        if (r.submitted) setDone(r.submitted);
      } else setDone(r);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const sid = session?.session_id;
  const send = (msg: string) => {
    if (!msg.trim() || !sid) return;
    setText("");
    run("Understanding your message…", () => api(`/api/intake/sessions/${sid}/message`, { method: "POST", json: { text: msg } }));
  };

  const shareGps = () => {
    if (!navigator.geolocation) return setError("Your browser does not support GPS location.");
    setBusy("Getting your location…");
    navigator.geolocation.getCurrentPosition(
      (pos) =>
        run("Saving location…", () =>
          api(`/api/intake/sessions/${sid}/location`, {
            method: "POST",
            json: { lat: pos.coords.latitude, lng: pos.coords.longitude, accuracy: pos.coords.accuracy },
          }),
        ),
      (err) => {
        setBusy(null);
        setError(`Could not get GPS location (${err.message}). Please type your street or landmark instead.`);
      },
      { enableHighAccuracy: true, timeout: 15000 },
    );
  };

  const submit = () => run("Submitting…", () => api(`/api/intake/sessions/${sid}/submit`, { method: "POST" }));

  const onQuick = (q: string) => {
    if (q === "Share GPS location") return shareGps();
    if (q.startsWith("Yes, submit")) return submit();
    send(q);
  };

  const toggleRecording = async () => {
    if (recording) {
      recorder.current?.stop();
      setRecording(false);
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mime = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "audio/mp4";
      const rec = new MediaRecorder(stream, { mimeType: mime });
      chunks.current = [];
      rec.ondataavailable = (e) => e.data.size && chunks.current.push(e.data);
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunks.current, { type: mime });
        run("Transcribing your voice (Whisper)…", () => upload(`/api/intake/sessions/${sid}/voice`, blob, mime === "audio/webm" ? "voice.webm" : "voice.m4a"));
      };
      rec.start();
      recorder.current = rec;
      setRecording(true);
    } catch (e) {
      setError(`Microphone not available: ${(e as Error).message}`);
    }
  };

  const onPhoto = (f: File | undefined) => {
    if (!f || !sid) return;
    run("Analysing photo…", () => upload(`/api/intake/sessions/${sid}/photo`, f, f.name));
    if (fileInput.current) fileInput.current.value = "";
  };

  if (done)
    return (
      <div className="mx-auto max-w-2xl">
        <div className="card p-8 text-center">
          <div className="mx-auto grid h-14 w-14 place-items-center rounded-full bg-emerald-100 text-2xl">✓</div>
          <h1 className="mt-4 text-xl font-bold">Complaint registered</h1>
          <p className="mt-1 text-slate-600">Your complaint ID is <span className="font-mono font-semibold text-slate-900">{done.public_id}</span></p>
          <div className="mt-6 rounded-xl bg-slate-50 p-4 text-left text-sm">
            <div className="label">Formal complaint sent to the {done.department}</div>
            <p className="text-slate-800">{done.formal_text}</p>
            <div className="mt-3 flex items-center gap-2 text-xs text-slate-500">Suggested priority <PriorityBadge priority={done.priority} /></div>
            {done.group_id && (
              <p className="mt-2 text-xs text-slate-500">Other citizens have reported a similar issue nearby. Your complaint keeps its own ID and is linked to that community issue.</p>
            )}
          </div>
          <div className="mt-6 flex justify-center gap-3">
            <Link className="btn-primary" to={`/citizen/complaints/${done.complaint_id}`}>Track this complaint</Link>
            <button className="btn-secondary" onClick={start}>Report another problem</button>
          </div>
        </div>
      </div>
    );

  if (!session) return error ? <ErrorBox error={error} /> : <Spinner label="Starting the assistant…" />;
  const u = session.understanding;

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
      <div className="card flex h-[calc(100vh-150px)] min-h-[520px] flex-col">
        <div className="border-b px-5 py-3">
          <h1 className="font-semibold">Report a problem</h1>
          <p className="text-xs text-slate-500">Type, speak or send a photo – in Tamil, English or Tanglish. The assistant asks only for what is missing.</p>
        </div>
        <div className="flex-1 space-y-3 overflow-y-auto px-5 py-4">
          {session.messages.map((m, i) => (
            <div key={i} className={`flex ${m.role === "citizen" ? "justify-end" : "justify-start"}`}>
              <div className={`max-w-[80%] rounded-2xl px-4 py-2.5 text-sm whitespace-pre-line ${m.role === "citizen" ? "rounded-br-sm bg-brand-700 text-white" : "rounded-bl-sm bg-slate-100 text-slate-800"}`}>
                {m.content}
              </div>
            </div>
          ))}
          {busy && <Spinner label={busy} />}
          <div ref={bottom} />
        </div>
        {session.quick_replies.length > 0 && !busy && (
          <div className="flex flex-wrap gap-2 px-5 pb-2">
            {session.quick_replies.map((q) => (
              <button key={q} className="rounded-full border border-brand-500 px-3 py-1 text-xs font-medium text-brand-700 hover:bg-brand-50" onClick={() => onQuick(q)}>
                {q}
              </button>
            ))}
          </div>
        )}
        <div className="border-t p-3">
          <ErrorBox error={error} />
          <form className="mt-2 flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); send(text); }}>
            <button type="button" title="Voice" onClick={toggleRecording} disabled={!!busy && !recording}
              className={`btn !px-3 ${recording ? "animate-pulse bg-rose-600 text-white" : "btn-secondary"}`}>
              {recording ? "■ Stop" : "🎤"}
            </button>
            <button type="button" title="Photo" className="btn-secondary !px-3" onClick={() => fileInput.current?.click()} disabled={!!busy}>📷</button>
            <input ref={fileInput} type="file" accept="image/jpeg,image/png,image/webp" capture="environment" hidden onChange={(e) => onPhoto(e.target.files?.[0])} />
            <button type="button" title="GPS" className="btn-secondary !px-3" onClick={shareGps} disabled={!!busy}>📍</button>
            <input className="input flex-1" placeholder="e.g. Enga street la rendu naala garbage edukala" value={text} onChange={(e) => setText(e.target.value)} disabled={!!busy} />
            <button className="btn-primary" disabled={!!busy || !text.trim()}>Send</button>
          </form>
        </div>
      </div>

      <aside className="space-y-4">
        <div className="card p-5">
          <h2 className="text-sm font-semibold">What CivicAI understood</h2>
          <p className="mb-3 text-xs text-slate-500">Live output of the AI pipeline</p>
          <Row k="Language" v={u.language ? LANG_NAME[u.language] ?? u.language : null} />
          <Row k="Problem" v={u.category_name && (
            <span>{u.category_name} <span className="text-xs text-slate-400">{u.category_confirmed ? "(confirmed)" : `(${Math.round((u.category_confidence || 0) * 100)}%)`}</span></span>
          )} />
          <Row k="Department" v={u.department} />
          <Row k="Street" v={u.entities?.street?.text} />
          <Row k="Landmark" v={u.entities?.landmark?.text} />
          <Row k="Area" v={u.entities?.locality?.text ?? u.manual_location} />
          <Row k="Duration" v={u.entities?.duration?.text} />
          <Row k="GPS" v={u.gps ? `${u.gps.lat.toFixed(5)}, ${u.gps.lng.toFixed(5)}${u.use_gps ? "" : " (not used)"}` : null} />
          <Row k="Photos / voice" v={`${u.photos} / ${u.voice_notes}`} />
          <Row k="Suggested priority" v={u.priority && <PriorityBadge priority={u.priority} />} />
          {u.priority_reasons?.length > 0 && <ul className="mt-2 list-disc pl-5 text-xs text-slate-600">{u.priority_reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
          {u.normalized_text && (
            <div className="mt-3 rounded-lg bg-slate-50 p-2 text-xs text-slate-600">
              <span className="font-semibold">Normalized:</span> {u.normalized_text}
            </div>
          )}
          {u.priority === "emergency" && (
            <p className="mt-3 rounded-lg bg-rose-50 p-2 text-xs text-rose-700">
              Marked for urgent human review. CivicAI does not contact emergency services – if anyone is in danger, call 112.
            </p>
          )}
        </div>
        <button className="btn-primary w-full" disabled={!session.ready_to_submit || !!busy} onClick={submit}>
          Submit complaint
        </button>
        {!session.ready_to_submit && <p className="text-center text-xs text-slate-500">Submit unlocks once the essential details are known.</p>}
      </aside>
    </div>
  );
}
