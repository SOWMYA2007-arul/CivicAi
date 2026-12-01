import type { ComplaintDetail } from "../types";
import MapView from "./MapView";
import { AuthedAudio, AuthedImage, Section, StatusBadge, fmtDate } from "./ui";

export function LocationCard({ c }: { c: ComplaintDetail }) {
  const l = c.location;
  return (
    <Section title="Location">
      <div className="space-y-1 text-sm">
        {l?.street && <div><span className="text-slate-500">Street:</span> {l.street}</div>}
        {l?.landmark && <div><span className="text-slate-500">Landmark:</span> {l.landmark}</div>}
        {l?.locality && <div><span className="text-slate-500">Area:</span> {l.locality}</div>}
        {l?.manual_text && <div><span className="text-slate-500">Citizen's words:</span> {l.manual_text}</div>}
        {l?.coord_source === "gazetteer" && <div className="text-xs text-slate-400">Map position is the approximate area centre (no GPS shared).</div>}
      </div>
      {l?.latitude != null && l?.longitude != null && (
        <div className="mt-3"><MapView points={[{ lat: l.latitude, lng: l.longitude, popup: c.public_id }]} zoom={15} height={220} /></div>
      )}
    </Section>
  );
}

export function EvidenceCard({ c }: { c: ComplaintDetail }) {
  if (!c.media.length) return null;
  return (
    <Section title="Evidence">
      <div className="grid grid-cols-2 gap-3">
        {c.media.filter((m) => m.kind !== "audio").map((m) => (
          <figure key={m.id}>
            <AuthedImage url={m.url} alt={m.kind} className="h-40 w-full rounded-lg" />
            <figcaption className="mt-1 text-xs text-slate-500">{m.kind === "completion_photo" ? "Completion photo (department)" : "Citizen photo"}</figcaption>
          </figure>
        ))}
      </div>
      {c.media.filter((m) => m.kind === "audio").map((m) => (
        <div key={m.id} className="mt-3">
          <div className="label">Voice note</div>
          <AuthedAudio url={m.url} />
          {"text" in m.analysis && <p className="mt-1 text-xs text-slate-600">Transcript: {String(m.analysis.text)}</p>}
        </div>
      ))}
    </Section>
  );
}

export function TimelineCard({ c, showOriginal = true }: { c: ComplaintDetail; showOriginal?: boolean }) {
  const events = [
    ...c.status_history.map((h) => ({ at: h.at, kind: "status" as const, h })),
    ...c.updates.map((u) => ({ at: u.created_at, kind: "update" as const, u })),
    ...c.escalations.map((e) => ({ at: e.at, kind: "escalation" as const, e })),
  ].sort((a, b) => new Date(a.at).getTime() - new Date(b.at).getTime());
  return (
    <Section title="Timeline">
      <ol className="relative space-y-4 border-l border-slate-200 pl-5">
        {events.map((ev, i) => (
          <li key={i} className="relative">
            <span className={`absolute -left-[26px] top-1 h-3 w-3 rounded-full ${ev.kind === "escalation" ? "bg-rose-500" : ev.kind === "update" ? "bg-brand-600" : "bg-slate-400"}`} />
            <div className="text-xs text-slate-400">{fmtDate(ev.at)}</div>
            {ev.kind === "status" && (
              <div className="text-sm">Status → <StatusBadge status={ev.h.to} /> {ev.h.note && <span className="text-slate-500">· {ev.h.note}</span>}</div>
            )}
            {ev.kind === "update" && (
              <div className="text-sm">
                <div className="font-medium text-slate-800">{ev.u.author} <span className="text-xs font-normal text-slate-400">({ev.u.update_type.replace("_", " ")})</span></div>
                {showOriginal && <div className="text-slate-700">“{ev.u.message}”</div>}
                {ev.u.simplified_message && !showOriginal && <div className="text-slate-700">{ev.u.simplified_message}</div>}
                {ev.u.expected_completion_date && <div className="text-xs text-slate-500">Expected completion: {fmtDate(ev.u.expected_completion_date, false)}</div>}
              </div>
            )}
            {ev.kind === "escalation" && (
              <div className="text-sm text-rose-700">Escalated (level {ev.e.level}): {ev.e.reason}{ev.e.to ? ` → ${ev.e.to}` : ""}</div>
            )}
          </li>
        ))}
      </ol>
    </Section>
  );
}
