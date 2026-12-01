"""Citizen complaint tracking, the RAG assistant and resolution feedback. Also shared detail access."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.ai import assistant
from app.database import get_db
from app.models import ChatHistory, Complaint, Feedback, Role, Status, User
from app.schemas import FeedbackIn, QuestionIn
from app.security import audit, get_current_user, require_roles
from app.services import complaints as svc
from app.services import workflow

router = APIRouter(prefix="/api/complaints", tags=["complaints"])
citizen_only = require_roles(Role.CITIZEN)


def load_complaint(db: Session, cid: int, user: User) -> Complaint:
    c = db.get(Complaint, cid)
    if not c or not svc.can_view(db, user, c):
        raise HTTPException(404, "Complaint not found")
    return c


@router.get("/mine")
def mine(user: User = Depends(citizen_only), db: Session = Depends(get_db)):
    rows = db.query(Complaint).filter_by(citizen_id=user.id).order_by(Complaint.id.desc()).all()
    return [svc.complaint_summary(c) for c in rows]


@router.get("/{cid}")
def detail(cid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.complaint_detail(db, load_complaint(db, cid, user), user)


@router.get("/{cid}/assistant")
def assistant_history(cid: int, user: User = Depends(citizen_only), db: Session = Depends(get_db)):
    load_complaint(db, cid, user)
    rows = db.query(ChatHistory).filter_by(complaint_id=cid).order_by(ChatHistory.id).all()
    return [{"role": h.role, "content": h.content, "meta": h.meta, "at": h.created_at} for h in rows]


@router.post("/{cid}/ask")
async def ask(cid: int, body: QuestionIn, user: User = Depends(citizen_only), db: Session = Depends(get_db)):
    """Ask the department communication assistant about this complaint (grounded in real records only)."""
    c = load_complaint(db, cid, user)
    record = svc.assistant_record(db, c)
    lang = c.original_language or user.preferred_language
    result = await run_in_threadpool(assistant.answer_question, body.question, record, lang)
    db.add(ChatHistory(complaint_id=c.id, user_id=user.id, role="citizen", content=body.question))
    db.add(ChatHistory(complaint_id=c.id, user_id=user.id, role="assistant", content=result["answer"],
                       meta={"intent": result["intent"], "method": result["method"], "sources": result["sources"]}))
    db.commit()
    return result


@router.post("/{cid}/feedback")
def feedback(cid: int, body: FeedbackIn, request: Request, user: User = Depends(citizen_only), db: Session = Depends(get_db)):
    """Citizen confirms (or rejects) the department's resolution."""
    c = load_complaint(db, cid, user)
    if c.status != Status.RESOLVED:
        raise HTTPException(400, "Feedback can be given only after the department marks the complaint as resolved")
    db.add(Feedback(complaint_id=c.id, citizen_id=user.id, is_resolved=body.is_resolved, rating=body.rating, comment=body.comment))
    if body.is_resolved:
        workflow.change_status(db, c, Status.CLOSED, user, "Citizen confirmed the issue is resolved")
        c.closed_at = workflow.now_utc()
    else:
        workflow.change_status(db, c, Status.REOPENED, user, f"Citizen reports the issue still exists: {body.comment or ''}".strip())
        c.resolved_at = None
        c.is_overdue = False
        workflow.set_deadlines(c)
        a = workflow.current_assignment(db, c)
        if a and a.officer:
            workflow.notify(db, a.officer.user_id, f"Complaint {c.public_id} reopened",
                            "The citizen says the problem is not resolved. Please review.", c.id)
        for admin in db.query(User).filter_by(role=Role.ADMIN, is_active=True):
            workflow.notify(db, admin.id, f"Resolution disputed: {c.public_id}", "Flagged for review: citizen disagrees with resolution.", c.id)
    audit(db, user, "resolution_feedback", "complaint", c.id, body.model_dump(), request)
    db.commit()
    return {"status": c.status}
