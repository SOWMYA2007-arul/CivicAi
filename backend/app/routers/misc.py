"""Media streaming (access-controlled), notifications and system status."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.ai import classifier, llm, ner, priority, similarity, speech, vision
from app.config import get_settings
from app.database import get_db
from app.models import ChatSession, Complaint, ComplaintMedia, Notification, User
from app.security import get_current_user
from app.services import complaints as svc
from app.services.media import absolute_path

router = APIRouter(tags=["media, notifications, system"])


@router.get("/api/media/{mid}")
def get_media(mid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    m = db.get(ComplaintMedia, mid)
    if not m:
        raise HTTPException(404, "Not found")
    allowed = False
    if m.complaint_id:
        c = db.get(Complaint, m.complaint_id)
        allowed = bool(c and svc.can_view(db, user, c))
    elif m.session_id:
        s = db.get(ChatSession, m.session_id)
        allowed = bool(s and s.citizen_id == user.id)
    if not allowed:
        raise HTTPException(404, "Not found")
    path = absolute_path(m.file_path)
    if not path.exists():
        raise HTTPException(404, "File missing on server")
    return FileResponse(path, media_type=m.mime_type, headers={"Cache-Control": "private, max-age=3600"})


@router.get("/api/notifications")
def notifications(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Notification).filter_by(user_id=user.id).order_by(Notification.id.desc()).limit(100).all()
    return [{"id": n.id, "title": n.title, "body": n.body, "is_read": n.is_read, "complaint_id": n.complaint_id,
             "created_at": n.created_at} for n in rows]


@router.post("/api/notifications/{nid}/read")
def mark_read(nid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.get(Notification, nid)
    if not n or n.user_id != user.id:
        raise HTTPException(404, "Not found")
    n.is_read = True
    db.commit()
    return {"ok": True}


@router.post("/api/notifications/read-all")
def mark_all_read(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(Notification).filter_by(user_id=user.id, is_read=False).update({"is_read": True})
    db.commit()
    return {"ok": True}


@router.get("/api/health")
def health():
    return {"status": "ok", "app": get_settings().app_name}


@router.get("/api/system/ai-status")
def ai_status():
    """Honest report of which AI components are ACTIVE, FALLBACK or NOT AVAILABLE on this server."""
    s = get_settings()
    return {
        "language_detection": {"status": "active", "method": "rules_v1 (script + Tanglish lexicon)"},
        "tanglish_normalizer": {"status": "active", "method": "lexicon + phonetic key + fuzzy + Tamil stems"},
        "category_classifier": {"status": "active" if classifier.model_available() else "fallback",
                                "method": "TF-IDF + Logistic Regression" if classifier.model_available()
                                else "keyword baseline (run: python -m ml.scripts.train_all)"},
        "priority": {"status": "active" if priority.model_available() else "rules_only",
                     "method": "safety rules + ML classifier" if priority.model_available() else "safety rules only"},
        "ner": {"status": "active", "method": "rules + gazetteer" + (" + CRF" if ner.crf_available() else " (CRF not trained)")},
        "embeddings": {"status": "active", "method": similarity.embedding_method()},
        "speech_to_text": {"status": "active" if speech.speech_available() else "not_installed",
                           "method": f"faster-whisper {s.whisper_model}" if speech.speech_available() else "pip install faster-whisper"},
        "photo_quality_check": {"status": "active", "method": "OpenCV"},
        "photo_issue_detector": {"status": "active" if vision.detector_available() else "not_trained",
                                 "method": "YOLO (custom)" if vision.detector_available() else "train with ml/scripts/train_yolo_colab.py"},
        "resolution_comparison": {"status": "active", "method": "OpenCV ORB alignment + SSIM"},
        "llm": {"status": "active" if llm.llm_available(force=True) else "fallback_templates",
                "method": f"Ollama {s.ollama_model}" if llm.llm_available() else "Ollama not running -> deterministic templates"},
        "departments": {"status": "simulated", "method": "Simulated municipal departments and officers (seed data)"},
    }
