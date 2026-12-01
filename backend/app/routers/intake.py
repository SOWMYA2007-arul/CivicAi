"""Complaint intake: the AI clarification chat (text, voice, photo, GPS) -> submit."""
from __future__ import annotations

import copy

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.ai import clarification, speech, vision
from app.database import get_db
from app.models import ChatHistory, ChatSession, ComplaintMedia, Role, User
from app.schemas import GpsIn, MessageIn
from app.security import audit, require_roles
from app.services import complaints as svc
from app.services.media import save_upload

router = APIRouter(prefix="/api/intake", tags=["complaint intake (clarification chat)"])
citizen_only = require_roles(Role.CITIZEN)


def _get_session(db: Session, sid: int, user: User) -> ChatSession:
    s = db.get(ChatSession, sid)
    if not s or s.citizen_id != user.id:
        raise HTTPException(404, "Session not found")
    if s.status != "open":
        raise HTTPException(409, "This session has already been submitted")
    return s


def _log(db: Session, s: ChatSession, user: User, role: str, content: str, meta: dict | None = None) -> None:
    db.add(ChatHistory(session_id=s.id, user_id=user.id, role=role, content=content, meta=meta or {}))


def _respond(db: Session, s: ChatSession, user: User, prefix: str = "") -> dict:
    cats = svc.category_info(db)
    state, msg, quick = clarification.next_turn(copy.deepcopy(s.state), cats)
    msg = f"{prefix}{msg}"
    s.state = state  # reassign so SQLAlchemy detects the JSON change
    _log(db, s, user, "assistant", msg, {"pending": state["pending"], "quick_replies": quick})
    db.commit()
    return session_payload(db, s, msg, quick)


def session_payload(db: Session, s: ChatSession, msg: str | None = None, quick: list[str] | None = None) -> dict:
    st = s.state
    history = db.query(ChatHistory).filter_by(session_id=s.id).order_by(ChatHistory.id).all()
    cats = svc.category_info(db)
    cat = st.get("category")
    return {
        "session_id": s.id,
        "status": s.status,
        "assistant_message": msg,
        "quick_replies": quick or [],
        "pending": st.get("pending"),
        "ready_to_submit": st.get("pending") == "confirm_submit",
        "understanding": {
            "language": st.get("language"),
            "category": cat, "category_name": cats.get(cat, {}).get("name") if cat else None,
            "department": cats.get(cat, {}).get("department") if cat else None,
            "category_confidence": st.get("category_confidence"), "category_confirmed": st.get("category_confirmed"),
            "entities": st.get("entities"), "gps": st.get("gps"), "use_gps": st.get("use_gps"),
            "manual_location": st.get("manual_location"),
            "normalized_text": (st.get("analysis") or {}).get("normalized"),
            "priority": ((st.get("analysis") or {}).get("priority") or {}).get("priority"),
            "priority_reasons": ((st.get("analysis") or {}).get("priority") or {}).get("reasons", []),
            "photo_category": st.get("photo_category"),
            "photos": len(st.get("photo_media_ids", [])), "voice_notes": len(st.get("audio_media_ids", [])),
        },
        "messages": [{"role": h.role, "content": h.content, "meta": h.meta, "at": h.created_at} for h in history],
    }


@router.post("/sessions", status_code=201)
def start(user: User = Depends(citizen_only), db: Session = Depends(get_db)):
    s = ChatSession(citizen_id=user.id, state=clarification.new_state())
    s.state["language"] = user.preferred_language if user.preferred_language != "en" else None
    db.add(s)
    db.flush()
    return _respond(db, s, user)


@router.get("/sessions/{sid}")
def get(sid: int, user: User = Depends(citizen_only), db: Session = Depends(get_db)):
    s = db.get(ChatSession, sid)
    if not s or s.citizen_id != user.id:
        raise HTTPException(404, "Session not found")
    return session_payload(db, s)


@router.post("/sessions/{sid}/message")
def message(sid: int, body: MessageIn, user: User = Depends(citizen_only), db: Session = Depends(get_db)):
    s = _get_session(db, sid, user)
    _log(db, s, user, "citizen", body.text)
    s.state = clarification.handle_text(copy.deepcopy(s.state), body.text, list(svc.category_info(db).keys()))
    if s.state.get("ready") and s.state.get("pending") == "confirm_submit":
        # citizen typed "yes" to the summary -> submit directly
        result = _submit(db, s, user, None)
        payload = session_payload(db, s, f"Your complaint has been registered with ID {result['public_id']}.")
        payload["submitted"] = result
        return payload
    return _respond(db, s, user)


@router.post("/sessions/{sid}/voice")
async def voice(sid: int, file: UploadFile = File(...), user: User = Depends(citizen_only), db: Session = Depends(get_db)):
    s = _get_session(db, sid, user)
    saved = await save_upload(file, "audio")
    m = ComplaintMedia(session_id=s.id, kind="audio", file_path=saved["file_path"], mime_type=saved["mime_type"],
                       size_bytes=saved["size_bytes"], sha256=saved["sha256"], uploaded_by=user.id)
    db.add(m)
    db.flush()
    try:
        result = await run_in_threadpool(speech.transcribe, saved["abs_path"])
    except speech.SpeechUnavailable as exc:
        m.analysis = {"error": str(exc)}
        db.commit()
        raise HTTPException(503, f"Voice recognition is not available on this server: {exc}")
    except Exception as exc:  # corrupt audio etc.
        m.analysis = {"error": str(exc)}
        db.commit()
        raise HTTPException(422, f"Could not transcribe the recording: {exc}")
    m.analysis = result
    state = copy.deepcopy(s.state)
    state["audio_media_ids"].append(m.id)
    _log(db, s, user, "citizen", f"🎤 {result['text']}", {"voice_media_id": m.id, "asr": result})
    if result["text"]:
        state = clarification.handle_text(state, result["text"], list(svc.category_info(db).keys()), source="voice")
    s.state = state
    out = _respond(db, s, user)
    out["transcript"] = result
    return out


@router.post("/sessions/{sid}/photo")
async def photo(sid: int, file: UploadFile = File(...), user: User = Depends(citizen_only), db: Session = Depends(get_db)):
    s = _get_session(db, sid, user)
    saved = await save_upload(file, "photo")
    analysis = await run_in_threadpool(vision.analyze_photo, saved["abs_path"])
    m = ComplaintMedia(session_id=s.id, kind="photo", file_path=saved["file_path"], mime_type=saved["mime_type"],
                       size_bytes=saved["size_bytes"], sha256=saved["sha256"], uploaded_by=user.id, analysis=analysis)
    db.add(m)
    db.flush()
    _log(db, s, user, "citizen", "📷 Photo attached", {"photo_media_id": m.id, "analysis": analysis})
    s.state = clarification.handle_photo(copy.deepcopy(s.state), m.id, analysis)
    q = analysis.get("quality", {})
    prefix = "Photo received. "
    if q.get("issues"):
        prefix += f"({'; '.join(q['issues'])} - a clearer photo helps the department.) "
    out = _respond(db, s, user, prefix)
    out["photo_analysis"] = analysis
    return out


@router.post("/sessions/{sid}/location")
def location(sid: int, body: GpsIn, user: User = Depends(citizen_only), db: Session = Depends(get_db)):
    s = _get_session(db, sid, user)
    _log(db, s, user, "citizen", f"📍 Shared GPS location ({body.lat:.5f}, {body.lng:.5f})", body.model_dump())
    s.state = clarification.handle_gps(copy.deepcopy(s.state), body.lat, body.lng, body.accuracy)
    return _respond(db, s, user)


def _submit(db: Session, s: ChatSession, user: User, request: Request | None) -> dict:
    c = svc.create_from_session(db, s, user)
    _log(db, s, user, "assistant", f"Your complaint has been registered with ID {c.public_id}.", {"complaint_id": c.id})
    audit(db, user, "submit_complaint", "complaint", c.id, {"public_id": c.public_id}, request)
    db.commit()
    return {"complaint_id": c.id, "public_id": c.public_id, "department": c.department.name if c.department else None,
            "priority": c.priority, "formal_text": c.formal_text, "group_id": c.group_id}


@router.post("/sessions/{sid}/submit", status_code=201)
def submit(sid: int, request: Request, user: User = Depends(citizen_only), db: Session = Depends(get_db)):
    s = _get_session(db, sid, user)
    if s.state.get("pending") != "confirm_submit":
        raise HTTPException(400, "Essential information is still missing. Please answer the assistant's question first.")
    return _submit(db, s, user, request)
