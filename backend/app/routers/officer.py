"""Department dashboard API (officers and department heads)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.ai import assistant, vision
from app.database import get_db
from app.models import Complaint, ComplaintMedia, ComplaintUpdate, ResolutionEvidence, Role, Status, User
from app.schemas import OfficerUpdateIn
from app.security import audit, require_roles
from app.services import complaints as svc
from app.services import workflow
from app.services.media import save_upload

router = APIRouter(prefix="/api/officer", tags=["department dashboard"])
staff = require_roles(Role.OFFICER, Role.DEPT_HEAD)


def _officer_complaint(db: Session, cid: int, user: User) -> Complaint:
    c = db.get(Complaint, cid)
    if not c or not svc.can_view(db, user, c):
        raise HTTPException(404, "Complaint not found")
    return c


def _add_update(db: Session, c: Complaint, user: User, update_type: str, message: str, expected=None) -> ComplaintUpdate:
    if update_type == "acknowledged":
        simple = {"text": message, "source": "system"}
    else:
        simple = assistant.simplify_update(message, c.department.name if c.department else "department",
                                           c.department.code if c.department else None)
    u = ComplaintUpdate(complaint_id=c.id, author_id=user.id, update_type=update_type, message=message,
                        simplified_message=simple["text"], simplified_source=simple["source"], expected_completion_date=expected)
    db.add(u)
    if expected:
        c.expected_completion_date = expected
    workflow.notify(db, c.citizen_id, f"Update on complaint {c.public_id}", simple["text"], c.id)
    return u


@router.get("/complaints")
def list_assigned(status: str | None = Query(default=None), priority: str | None = None, overdue: bool | None = None,
                  user: User = Depends(staff), db: Session = Depends(get_db)):
    o = user.officer_profile
    if not o:
        raise HTTPException(403, "No officer profile")
    q = db.query(Complaint).filter(Complaint.department_id == o.department_id, Complaint.is_synthetic.is_(False))
    if status:
        q = q.filter(Complaint.status == status)
    if priority:
        q = q.filter(Complaint.priority == priority)
    if overdue is not None:
        q = q.filter(Complaint.is_overdue.is_(overdue))
    rows = q.order_by(Complaint.id.desc()).limit(500).all()
    order = {"emergency": 0, "high": 1, "normal": 2}
    rows.sort(key=lambda c: (c.status in (Status.CLOSED, Status.RESOLVED), order.get(c.priority, 3), -c.id))
    out = []
    for c in rows:
        s = svc.complaint_summary(c)
        a = workflow.current_assignment(db, c)
        s["assigned_to_me"] = bool(a and a.officer_id == o.id)
        out.append(s)
    return out


@router.get("/stats")
def stats(user: User = Depends(staff), db: Session = Depends(get_db)):
    o = user.officer_profile
    q = db.query(Complaint).filter(Complaint.department_id == o.department_id, Complaint.is_synthetic.is_(False))
    rows = q.all()
    by_status: dict[str, int] = {}
    for c in rows:
        by_status[c.status] = by_status.get(c.status, 0) + 1
    return {"department": o.department.name if o.department else None, "total": len(rows), "by_status": by_status,
            "overdue": sum(1 for c in rows if c.is_overdue and c.status in Status.ACTIVE),
            "emergency_open": sum(1 for c in rows if c.priority == "emergency" and c.status in Status.ACTIVE)}


@router.post("/complaints/{cid}/acknowledge")
def acknowledge(cid: int, request: Request, user: User = Depends(staff), db: Session = Depends(get_db)):
    c = _officer_complaint(db, cid, user)
    if c.status not in (Status.SUBMITTED, Status.ASSIGNED, Status.REOPENED):
        raise HTTPException(400, f"Cannot acknowledge a complaint in status '{c.status}'")
    c.acknowledged_at = workflow.now_utc()
    workflow.change_status(db, c, Status.ACKNOWLEDGED, user, "Acknowledged by department")
    _add_update(db, c, user, "acknowledged", "Your complaint has been received and acknowledged by the department.")
    audit(db, user, "acknowledge", "complaint", c.id, request=request)
    db.commit()
    return svc.complaint_detail(db, c, user)


@router.post("/complaints/{cid}/updates")
def add_update(cid: int, body: OfficerUpdateIn, request: Request, user: User = Depends(staff), db: Session = Depends(get_db)):
    c = _officer_complaint(db, cid, user)
    if c.status in (Status.CLOSED,):
        raise HTTPException(400, "Complaint is closed")
    if body.update_type == "expected_date" and not body.expected_completion_date:
        raise HTTPException(422, "expected_completion_date is required for this update type")
    if not c.acknowledged_at:
        c.acknowledged_at = workflow.now_utc()
    if c.status in (Status.ASSIGNED, Status.ACKNOWLEDGED, Status.SUBMITTED, Status.REOPENED) and body.update_type in ("progress", "expected_date"):
        workflow.change_status(db, c, Status.IN_PROGRESS, user, "Work in progress")
    _add_update(db, c, user, body.update_type, body.message, body.expected_completion_date)
    audit(db, user, f"update_{body.update_type}", "complaint", c.id, body.model_dump(mode="json"), request)
    db.commit()
    return svc.complaint_detail(db, c, user)


@router.post("/complaints/{cid}/completion-photo")
async def completion_photo(cid: int, request: Request, file: UploadFile = File(...), user: User = Depends(staff),
                           db: Session = Depends(get_db)):
    c = _officer_complaint(db, cid, user)
    saved = await save_upload(file, "photo")
    quality = await run_in_threadpool(vision.quality_check, saved["abs_path"])
    after = ComplaintMedia(complaint_id=c.id, kind="completion_photo", file_path=saved["file_path"], mime_type=saved["mime_type"],
                           size_bytes=saved["size_bytes"], sha256=saved["sha256"], uploaded_by=user.id, analysis={"quality": quality})
    db.add(after)
    db.flush()
    before = next((m for m in c.media if m.kind == "photo"), None)
    evidence = None
    if before:
        from app.services.media import absolute_path

        comparison = await run_in_threadpool(vision.compare_before_after, str(absolute_path(before.file_path)), saved["abs_path"])
        evidence = ResolutionEvidence(complaint_id=c.id, before_media_id=before.id, after_media_id=after.id,
                                      comparison=comparison, change_score=comparison["change_score"], hint=comparison["hint"])
        db.add(evidence)
    audit(db, user, "completion_photo", "complaint", c.id, {"media_id": after.id}, request)
    db.commit()
    return {"media_id": after.id, "quality": quality,
            "comparison": evidence.comparison if evidence else None,
            "note": None if before else "Citizen did not upload an original photo, so no before/after comparison is possible."}


@router.post("/complaints/{cid}/resolve")
def resolve(cid: int, request: Request, message: str = Form(...), user: User = Depends(staff), db: Session = Depends(get_db)):
    c = _officer_complaint(db, cid, user)
    if c.status in (Status.CLOSED, Status.RESOLVED):
        raise HTTPException(400, "Already resolved")
    if not any(m.kind == "completion_photo" for m in c.media):
        raise HTTPException(400, "Please upload a completion photograph before marking the complaint resolved")
    if len(message.strip()) < 3:
        raise HTTPException(422, "Please describe the work done")
    c.resolved_at = workflow.now_utc()
    if not c.acknowledged_at:
        c.acknowledged_at = c.resolved_at
    workflow.change_status(db, c, Status.RESOLVED, user, "Marked resolved by department - awaiting citizen confirmation")
    _add_update(db, c, user, "resolved", message.strip())
    workflow.notify(db, c.citizen_id, f"Please confirm: is complaint {c.public_id} resolved?",
                    "The department says the work is complete. Please confirm or report that the problem still exists.", c.id)
    audit(db, user, "resolve", "complaint", c.id, {"message": message}, request)
    db.commit()
    return svc.complaint_detail(db, c, user)
