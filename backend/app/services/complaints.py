"""Complaint creation (multimodal evidence fusion), grouping and serialization."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from app.ai import similarity
from app.ai.generation import build_facts, generate_formal_complaint
from app.ai.pipeline import analyze_text
from app.config import get_settings
from app.models import (
    AIAnalysis,
    Category,
    ChatSession,
    Complaint,
    ComplaintGroup,
    ComplaintLocation,
    ComplaintMedia,
    Role,
    Status,
    User,
)
from app.services import workflow

def category_info(db: Session) -> dict:
    out = {}
    for c in db.query(Category).filter_by(is_active=True).all():
        out[c.code] = {"name": c.name, "department": c.department.name if c.department else "Unassigned",
                       "department_id": c.department_id, "department_code": c.department.code if c.department else None,
                       "id": c.id}
    return out


def fuse_location(state: dict) -> dict:
    """Combine GPS + extracted entities + manual text into one location record."""
    e = state["entities"]
    loc = {
        "street": (e.get("street") or {}).get("text"),
        "landmark": (e.get("landmark") or {}).get("text"),
        "locality": (e.get("locality") or {}).get("text"),
        "manual_text": state.get("manual_location"),
        "latitude": None, "longitude": None, "accuracy_m": None, "coord_source": "none",
    }
    gps = state.get("gps")
    if gps and state.get("use_gps", True):
        loc.update(latitude=gps["lat"], longitude=gps["lng"], accuracy_m=gps.get("accuracy"), coord_source="gps")
    elif e.get("locality") and e["locality"].get("lat") is not None:
        loc.update(latitude=e["locality"]["lat"], longitude=e["locality"]["lng"], coord_source="gazetteer")
    return loc


def link_to_group(db: Session, c: Complaint) -> dict | None:
    """Online community-level grouping. Links (never merges) related complaints."""
    s = get_settings()
    since = c.created_at - timedelta(days=s.group_window_days)
    q = (db.query(Complaint).filter(Complaint.id != c.id, Complaint.category_id == c.category_id,
                                    Complaint.created_at >= since, Complaint.is_synthetic.is_(False),
                                    Complaint.status != Status.CLOSED).limit(300).all())
    if not q:
        return None

    def item(x: Complaint) -> dict:
        return {"id": x.id, "text": x.normalized_text or x.original_text, "category": x.category_id,
                "lat": x.location.latitude if x.location else None, "lng": x.location.longitude if x.location else None,
                "locality": x.location.locality if x.location else None, "created_at": workflow.aware(x.created_at)}

    match = similarity.find_best_match(item(c), [item(x) for x in q])
    if not match:
        return None
    other = db.get(Complaint, match["id"])
    group = other.group
    if group is None:
        group = ComplaintGroup(category_id=c.category_id, method="online",
                               label=f"{c.category.name if c.category else 'Issue'} near "
                                     f"{(other.location.landmark or other.location.street or other.location.locality or 'same location') if other.location else 'same location'}")
        db.add(group)
        db.flush()
        other.group_id = group.id
    c.group_id = group.id
    db.flush()
    members = db.query(Complaint).filter_by(group_id=group.id).all()
    group.report_count = len(members)
    pts = [(m.location.latitude, m.location.longitude) for m in members if m.location and m.location.latitude is not None]
    if pts:
        group.centroid_lat = sum(p[0] for p in pts) / len(pts)
        group.centroid_lng = sum(p[1] for p in pts) / len(pts)
    return {**match, "group_id": group.id, "report_count": group.report_count}


def create_from_session(db: Session, session: ChatSession, user: User) -> Complaint:
    state = session.state
    cats = category_info(db)
    text = " ".join(state["description_texts"]).strip()
    analysis = analyze_text(text) if text else None
    cat_code = state.get("category") or (analysis["classification"]["category"] if analysis else "other")
    if cat_code not in cats:
        cat_code = "other"
    cat = cats[cat_code]

    modes = []
    if len(state["description_texts"]) > len(state.get("transcripts", [])):
        modes.append("text")
    if state.get("audio_media_ids"):
        modes.append("voice")
    if state.get("photo_media_ids"):
        modes.append("photo")
    if state.get("gps") and state.get("use_gps", True):
        modes.append("gps")

    c = Complaint(
        citizen_id=user.id, category_id=cat["id"], department_id=cat["department_id"],
        original_text=text or "(photo-only complaint)",
        original_language=(analysis["language"]["language"] if analysis else state.get("language") or "en"),
        normalized_text=analysis["normalized"]["text"] if analysis else "",
        input_modes=modes,
    )
    db.add(c)
    db.flush()
    c.public_id = f"CIV-{c.created_at:%Y}-{c.id:06d}"

    loc = fuse_location(state)
    db.add(ComplaintLocation(complaint_id=c.id, **loc))
    db.flush()
    db.refresh(c)

    for mid in state.get("photo_media_ids", []) + state.get("audio_media_ids", []):
        m = db.get(ComplaintMedia, mid)
        if m and m.uploaded_by == user.id:
            m.complaint_id = c.id

    group_info = link_to_group(db, c)
    related = group_info["report_count"] if group_info else 1

    analysis = analysis or {"entities": state["entities"], "priority": None, "classification": {}, "language": {}, "normalized": {}}
    from app.ai.priority import assess_priority

    duration_days = (state["entities"].get("duration") or {}).get("days")
    prio = assess_priority(text, c.normalized_text, cat_code, duration_days, related)
    c.priority = prio["priority"]
    c.priority_reasons = prio["reasons"]
    c.needs_human_review = prio["needs_human_review"]

    gps = {"lat": loc["latitude"], "lng": loc["longitude"]} if loc["coord_source"] == "gps" else None
    ents_for_text = dict(state["entities"])
    if not any(ents_for_text.get(k) for k in ("street", "landmark", "locality")) and state.get("manual_location"):
        ents_for_text["landmark"] = {"text": state["manual_location"]}
    facts = build_facts(cat_code, cat["name"], cat["department"], ents_for_text, gps, prio, text)
    gen = generate_formal_complaint(facts)
    c.formal_text, c.formal_text_source = gen["text"], gen["source"]

    photo_analyses = [db.get(ComplaintMedia, m).analysis for m in state.get("photo_media_ids", []) if db.get(ComplaintMedia, m)]
    db.add(AIAnalysis(
        complaint_id=c.id,
        language=c.original_language,
        language_scores=(analysis.get("language") or {}).get("scores", {}),
        normalized_text=c.normalized_text,
        transcript=" ".join(state.get("transcripts", [])) or None,
        category_pred=(analysis.get("classification") or {}).get("category"),
        category_confidence=(analysis.get("classification") or {}).get("confidence"),
        category_probs=(analysis.get("classification") or {}).get("probs", {}),
        category_method=(analysis.get("classification") or {}).get("method", "") + (" (citizen-confirmed)" if state.get("category_confirmed") else ""),
        entities={k: v for k, v in state["entities"].items()},
        priority_pred=prio["priority"],
        priority_details={**prio, "community_group": group_info},
        image_analysis={"photos": photo_analyses, "photo_category": state.get("photo_category")},
        model_versions={"classifier": (analysis.get("classification") or {}).get("method"), "priority": prio["method"],
                        "embedding": similarity.embedding_method(), "formal_text": gen["source"]},
        review_status="pending" if (c.needs_human_review or (state.get("category_confidence") or 0) < 0.6) else "auto",
    ))

    workflow.change_status(db, c, Status.SUBMITTED, user, "Complaint submitted by citizen")
    workflow.set_deadlines(c)
    if cat["department_id"]:
        workflow.assign(db, c, cat["department_id"], None, f"Auto-routed by category '{cat['name']}'")
    if c.needs_human_review:
        for admin in db.query(User).filter_by(role=Role.ADMIN, is_active=True):
            workflow.notify(db, admin.id, f"Emergency review needed: {c.public_id}",
                            "AI suggested EMERGENCY priority. Please review. No emergency service has been contacted.", c.id)
    workflow.notify(db, user.id, f"Complaint {c.public_id} registered",
                    f"Your complaint has been sent to the {cat['department']}.", c.id)
    session.status = "submitted"
    session.complaint_id = c.id
    return c


# ----------------------------------------------------------------- serialization


def media_dict(m: ComplaintMedia) -> dict:
    return {"id": m.id, "kind": m.kind, "mime_type": m.mime_type, "url": f"/api/media/{m.id}",
            "analysis": m.analysis, "created_at": m.created_at}


def complaint_summary(c: Complaint) -> dict:
    return {
        "id": c.id, "public_id": c.public_id, "status": c.status, "priority": c.priority,
        "category": c.category.code if c.category else None, "category_name": c.category.name if c.category else None,
        "department": c.department.name if c.department else None, "created_at": c.created_at, "updated_at": c.updated_at,
        "is_overdue": c.is_overdue, "escalation_level": c.escalation_level, "group_id": c.group_id,
        "needs_human_review": c.needs_human_review, "formal_text": c.formal_text,
        "locality": c.location.locality if c.location else None,
        "lat": c.location.latitude if c.location else None, "lng": c.location.longitude if c.location else None,
    }


def complaint_detail(db: Session, c: Complaint, viewer: User) -> dict:
    d = complaint_summary(c)
    a = workflow.current_assignment(db, c)
    latest = c.analyses[-1] if c.analyses else None
    d.update({
        "original_text": c.original_text, "original_language": c.original_language, "normalized_text": c.normalized_text,
        "formal_text_source": c.formal_text_source, "input_modes": c.input_modes, "priority_reasons": c.priority_reasons,
        "acknowledged_at": c.acknowledged_at, "resolved_at": c.resolved_at, "closed_at": c.closed_at,
        "due_ack_at": c.due_ack_at, "due_resolve_at": c.due_resolve_at, "expected_completion_date": c.expected_completion_date,
        "location": None if not c.location else {
            "street": c.location.street, "landmark": c.location.landmark, "locality": c.location.locality,
            "manual_text": c.location.manual_text, "latitude": c.location.latitude, "longitude": c.location.longitude,
            "coord_source": c.location.coord_source},
        "media": [media_dict(m) for m in c.media],
        "assignment": None if not a else {"department": a.department.name, "officer": a.officer.user.full_name if a.officer else None,
                                          "designation": a.officer.designation if a.officer else None, "assigned_at": a.created_at},
        "updates": [{"id": u.id, "update_type": u.update_type, "message": u.message, "simplified_message": u.simplified_message,
                     "expected_completion_date": u.expected_completion_date, "created_at": u.created_at,
                     "author": u.author.full_name if viewer.role != Role.CITIZEN else (a.department.name if a else "Department")}
                    for u in c.updates],
        "status_history": [{"from": h.from_status, "to": h.to_status, "note": h.note, "at": h.created_at} for h in c.status_history],
        "escalations": [{"level": e.level, "reason": e.reason, "at": e.created_at,
                         "to": e.escalated_to.full_name if (e.escalated_to and viewer.role != Role.CITIZEN) else None}
                        for e in c.escalations],
        "group": None if not c.group else {"id": c.group.id, "label": c.group.label, "report_count": c.group.report_count},
    })
    if viewer.role != Role.CITIZEN:
        d["ai_analysis"] = None if not latest else {
            "language": latest.language, "language_scores": latest.language_scores, "category_pred": latest.category_pred,
            "category_confidence": latest.category_confidence, "category_probs": latest.category_probs,
            "category_method": latest.category_method, "entities": latest.entities, "priority_pred": latest.priority_pred,
            "priority_details": latest.priority_details, "image_analysis": latest.image_analysis,
            "model_versions": latest.model_versions, "review_status": latest.review_status, "transcript": latest.transcript}
        # Personal data minimisation: officers see the citizen's name only, never email/phone.
        d["citizen"] = {"name": c.citizen.full_name} if viewer.role != Role.ADMIN else {
            "name": c.citizen.full_name, "email": c.citizen.email, "phone": c.citizen.phone}
        from app.models import ResolutionEvidence

        d["resolution_evidence"] = [{"id": r.id, "comparison": r.comparison, "hint": r.hint, "change_score": r.change_score,
                                     "created_at": r.created_at}
                                    for r in db.query(ResolutionEvidence).filter_by(complaint_id=c.id).order_by(ResolutionEvidence.id)]
    return d


def assistant_record(db: Session, c: Complaint) -> dict:
    a = workflow.current_assignment(db, c)
    return {
        "public_id": c.public_id, "category_name": c.category.name if c.category else "civic issue",
        "department_name": c.department.name if c.department else "department", "department_code": c.department.code if c.department else None,
        "status": c.status, "priority": c.priority, "created_at": c.created_at, "is_overdue": c.is_overdue,
        "assigned_officer": (a.officer.designation if a and a.officer else None),
        "updates": [{"update_type": u.update_type, "message": u.message, "simplified_message": u.simplified_message,
                     "simplified_source": u.simplified_source, "expected_completion_date": u.expected_completion_date, "created_at": u.created_at} for u in c.updates],
        "escalations": [{"level": e.level, "reason": e.reason, "created_at": e.created_at} for e in c.escalations],
    }


def can_view(db: Session, user: User, c: Complaint) -> bool:
    if user.role == Role.ADMIN:
        return True
    if user.role == Role.CITIZEN:
        return c.citizen_id == user.id
    officer = user.officer_profile
    return bool(officer and officer.department_id == c.department_id)

