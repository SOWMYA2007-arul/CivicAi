"""Admin dashboard API: statistics, departments, officers, categories, monitoring, AI review, groups, analytics."""
from __future__ import annotations

from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.ai import hotspots, similarity
from app.ai.priority import assess_priority
from app.database import get_db
from app.constants import Priority
from app.models import (
    AIAnalysis,
    AuditLog,
    Category,
    Complaint,
    ComplaintGroup,
    Department,
    EscalationHistory,
    Officer,
    Role,
    Status,
    User,
)
from app.schemas import CategoryPatch, DepartmentIn, DepartmentPatch, OfficerIn, ReassignIn, ReviewIn
from app.security import audit, hash_password, require_roles
from app.services import complaints as svc
from app.services import workflow

router = APIRouter(prefix="/api/admin", tags=["admin dashboard"])
admin_only = require_roles(Role.ADMIN)


@router.get("/stats")
def stats(include_synthetic: bool = False, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    q = db.query(Complaint)
    if not include_synthetic:
        q = q.filter(Complaint.is_synthetic.is_(False))
    rows = q.all()
    active = [c for c in rows if c.status in Status.ACTIVE]
    resolved = [c for c in rows if c.resolved_at]
    hrs = [(workflow.aware(c.resolved_at) - workflow.aware(c.created_at)).total_seconds() / 3600 for c in resolved]
    return {
        "total": len(rows), "active": len(active),
        "overdue": sum(1 for c in active if c.is_overdue),
        "emergency_pending_review": sum(1 for c in rows if c.needs_human_review and not c.priority_reviewed_by),
        "by_status": dict(Counter(c.status for c in rows)),
        "by_category": dict(Counter(c.category.name if c.category else "Unknown" for c in rows)),
        "by_department": dict(Counter(c.department.name if c.department else "Unassigned" for c in rows)),
        "by_priority": dict(Counter(c.priority for c in rows)),
        "by_language": dict(Counter(c.original_language for c in rows)),
        "avg_resolution_hours": round(sum(hrs) / len(hrs), 1) if hrs else None,
        "groups": db.query(ComplaintGroup).count(),
    }


# ------------------------------------------------------------- departments / officers / categories


@router.get("/departments")
def departments(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    return [{"id": d.id, "code": d.code, "name": d.name, "description": d.description, "is_active": d.is_active,
             "is_simulated": d.is_simulated, "officers": len(d.officers)} for d in db.query(Department).order_by(Department.id)]


@router.post("/departments", status_code=201)
def create_department(body: DepartmentIn, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    if db.query(Department).filter_by(code=body.code).first():
        raise HTTPException(409, "Department code already exists")
    d = Department(**body.model_dump())
    db.add(d)
    db.flush()
    audit(db, user, "create_department", "department", d.id, body.model_dump(), request)
    db.commit()
    return {"id": d.id}


@router.patch("/departments/{did}")
def patch_department(did: int, body: DepartmentPatch, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    d = db.get(Department, did)
    if not d:
        raise HTTPException(404, "Not found")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(d, k, v)
    audit(db, user, "update_department", "department", d.id, body.model_dump(exclude_none=True), request)
    db.commit()
    return {"ok": True}


@router.get("/officers")
def officers(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    return [{"id": o.id, "user_id": o.user_id, "name": o.user.full_name, "email": o.user.email, "designation": o.designation,
             "level": o.level, "department": o.department.name if o.department else None, "department_id": o.department_id,
             "is_active": o.is_active and o.user.is_active} for o in db.query(Officer).order_by(Officer.id)]


@router.post("/officers", status_code=201)
def create_officer(body: OfficerIn, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    if db.query(User).filter_by(email=body.email.lower()).first():
        raise HTTPException(409, "Email already used")
    if not db.get(Department, body.department_id):
        raise HTTPException(404, "Department not found")
    u = User(full_name=body.full_name, email=body.email.lower(), password_hash=hash_password(body.password),
             role=Role.DEPT_HEAD if body.level == 2 else Role.OFFICER)
    db.add(u)
    db.flush()
    o = Officer(user_id=u.id, department_id=body.department_id, designation=body.designation, level=body.level)
    db.add(o)
    db.flush()
    audit(db, user, "create_officer", "officer", o.id, {"email": u.email, "department_id": body.department_id}, request)
    db.commit()
    return {"id": o.id}


@router.post("/officers/{oid}/toggle")
def toggle_officer(oid: int, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    o = db.get(Officer, oid)
    if not o:
        raise HTTPException(404, "Not found")
    o.is_active = not o.is_active
    o.user.is_active = o.is_active
    audit(db, user, "toggle_officer", "officer", o.id, {"is_active": o.is_active}, request)
    db.commit()
    return {"is_active": o.is_active}


@router.get("/categories")
def categories(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    return [{"id": c.id, "code": c.code, "name": c.name, "department_id": c.department_id,
             "department": c.department.name if c.department else None, "is_active": c.is_active}
            for c in db.query(Category).order_by(Category.id)]


@router.patch("/categories/{cid}")
def patch_category(cid: int, body: CategoryPatch, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    c = db.get(Category, cid)
    if not c:
        raise HTTPException(404, "Not found")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(c, k, v)
    audit(db, user, "update_category_mapping", "category", c.id, body.model_dump(exclude_none=True), request)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------- monitoring


@router.get("/complaints")
def all_complaints(status: str | None = None, department_id: int | None = None, priority: str | None = None,
                   overdue: bool | None = None, group_id: int | None = None, include_synthetic: bool = False,
                   limit: int = Query(default=300, le=2000), user: User = Depends(admin_only), db: Session = Depends(get_db)):
    q = db.query(Complaint)
    if not include_synthetic:
        q = q.filter(Complaint.is_synthetic.is_(False))
    if status:
        q = q.filter(Complaint.status == status)
    if department_id:
        q = q.filter(Complaint.department_id == department_id)
    if priority:
        q = q.filter(Complaint.priority == priority)
    if overdue is not None:
        q = q.filter(Complaint.is_overdue.is_(overdue))
    if group_id:
        q = q.filter(Complaint.group_id == group_id)
    return [svc.complaint_summary(c) for c in q.order_by(Complaint.id.desc()).limit(limit)]


@router.post("/complaints/{cid}/reassign")
def reassign(cid: int, body: ReassignIn, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    c = db.get(Complaint, cid)
    if not c or not db.get(Department, body.department_id):
        raise HTTPException(404, "Not found")
    workflow.assign(db, c, body.department_id, user, f"Reassigned by admin: {body.reason}")
    audit(db, user, "reassign", "complaint", c.id, body.model_dump(), request)
    db.commit()
    return svc.complaint_detail(db, c, user)


@router.get("/escalations")
def escalations(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    rows = db.query(EscalationHistory).order_by(EscalationHistory.id.desc()).limit(300).all()
    return [{"id": e.id, "complaint_id": e.complaint_id, "public_id": e.complaint.public_id, "level": e.level,
             "trigger": e.trigger, "reason": e.reason, "to": e.escalated_to.full_name if e.escalated_to else None,
             "at": e.created_at, "status": e.complaint.status} for e in rows]


@router.post("/escalations/run")
def run_escalations(request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    """Run the escalation check now (the background scheduler also runs it periodically)."""
    actions = workflow.run_escalation_check(db)
    audit(db, user, "run_escalation_check", "system", None, {"escalations": len(actions)}, request)
    db.commit()
    return {"escalations": actions}


@router.get("/ai-review")
def ai_review(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    rows = (db.query(AIAnalysis).join(Complaint).filter(AIAnalysis.review_status == "pending", Complaint.is_synthetic.is_(False))
            .order_by(AIAnalysis.id.desc()).limit(200).all())
    return [{"analysis_id": a.id, "complaint_id": a.complaint_id, "public_id": a.complaint.public_id,
             "text": a.complaint.original_text, "language": a.language, "category_pred": a.category_pred,
             "category_confidence": a.category_confidence, "category_method": a.category_method,
             "priority_pred": a.priority_pred, "priority_reasons": a.priority_details.get("reasons", []),
             "needs_human_review": a.complaint.needs_human_review, "current_category": a.complaint.category.code if a.complaint.category else None,
             "current_priority": a.complaint.priority} for a in rows]


@router.post("/ai-review/{analysis_id}")
def review(analysis_id: int, body: ReviewIn, request: Request, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    a = db.get(AIAnalysis, analysis_id)
    if not a:
        raise HTTPException(404, "Not found")
    c = a.complaint
    a.reviewed_by = user.id
    c.priority_reviewed_by = user.id
    c.needs_human_review = False
    if body.action == "accept":
        a.review_status = "accepted"
    else:
        a.review_status = "corrected"
        if body.category:
            cat = db.query(Category).filter_by(code=body.category).first()
            if not cat:
                raise HTTPException(404, "Unknown category")
            a.corrected_category = cat.code
            if cat.id != c.category_id:
                c.category_id = cat.id
                if cat.department_id and cat.department_id != c.department_id:
                    workflow.assign(db, c, cat.department_id, user, "Category corrected during AI review")
        if body.priority and body.priority != c.priority:
            a.corrected_priority = body.priority
            c.priority = body.priority
            workflow.set_deadlines(c, workflow.aware(c.created_at))
    audit(db, user, "ai_review", "complaint", c.id, body.model_dump(), request)
    db.commit()
    return {"ok": True, "review_status": a.review_status}


# ------------------------------------------------------------- community groups


@router.get("/groups")
def groups(user: User = Depends(admin_only), db: Session = Depends(get_db)):
    out = []
    for g in db.query(ComplaintGroup).order_by(ComplaintGroup.report_count.desc(), ComplaintGroup.id.desc()).limit(200):
        members = [m for m in g.complaints if not m.is_synthetic]
        if not members:
            continue
        out.append({"id": g.id, "label": g.label, "category": g.category.name if g.category else None, "method": g.method,
                    "report_count": len(members), "centroid": {"lat": g.centroid_lat, "lng": g.centroid_lng},
                    "complaints": [{"id": m.id, "public_id": m.public_id, "status": m.status, "priority": m.priority,
                                    "text": m.original_text[:160], "language": m.original_language, "created_at": m.created_at}
                                   for m in members]})
    return out


@router.post("/groups/recluster")
async def recluster(request: Request, days: int = 30, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    """Batch DBSCAN over recent complaints. Rebuilds 'dbscan' groups; complaints are only linked, never merged."""
    since = workflow.now_utc() - timedelta(days=days)
    rows = (db.query(Complaint).filter(Complaint.created_at >= since, Complaint.is_synthetic.is_(False),
                                       Complaint.status != Status.CLOSED).all())
    items = [{"id": c.id, "text": c.normalized_text or c.original_text, "category": c.category_id,
              "lat": c.location.latitude if c.location else None, "lng": c.location.longitude if c.location else None,
              "locality": c.location.locality if c.location else None, "created_at": workflow.aware(c.created_at)} for c in rows]
    clusters = await run_in_threadpool(similarity.dbscan_groups, items)
    for c in rows:
        c.group_id = None
    for g in db.query(ComplaintGroup).all():
        if not [m for m in g.complaints if m.is_synthetic]:
            db.delete(g)
    db.flush()
    by_id = {c.id: c for c in rows}
    created = []
    for ids in clusters:
        members = [by_id[i] for i in ids]
        pts = [(m.location.latitude, m.location.longitude) for m in members if m.location and m.location.latitude is not None]
        first = members[0]
        g = ComplaintGroup(category_id=first.category_id, method="dbscan", report_count=len(members),
                           label=f"{first.category.name if first.category else 'Issue'} near "
                                 f"{(first.location.landmark or first.location.street or first.location.locality or 'same location') if first.location else 'same location'}",
                           centroid_lat=sum(p[0] for p in pts) / len(pts) if pts else None,
                           centroid_lng=sum(p[1] for p in pts) / len(pts) if pts else None)
        db.add(g)
        db.flush()
        for m in members:
            m.group_id = g.id
            # community impact feeds back into priority (never lowers an existing priority)
            p = assess_priority(m.original_text, m.normalized_text, m.category.code if m.category else None, None, len(members))
            if Priority.ORDER[p["priority"]] > Priority.ORDER[m.priority]:
                m.priority = p["priority"]
                m.priority_reasons = list(dict.fromkeys((m.priority_reasons or []) + p["reasons"]))
        created.append({"group_id": g.id, "size": len(members)})
    audit(db, user, "recluster", "system", None, {"groups": len(created), "complaints": len(items)}, request)
    db.commit()
    return {"complaints_considered": len(items), "groups": created, "embedding": similarity.embedding_method()}


# ------------------------------------------------------------- analytics


def _points(db: Session) -> list[dict]:
    rows = db.query(Complaint).all()
    return [{"lat": c.location.latitude if c.location else None, "lng": c.location.longitude if c.location else None,
             "category": c.category.code if c.category else "other", "created_at": c.created_at,
             "locality": c.location.locality if c.location else None, "synthetic": c.is_synthetic} for c in rows]


@router.get("/analytics/hotspots")
async def analytics_hotspots(eps_m: float = 250, min_samples: int = 4, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    pts = _points(db)
    spots = await run_in_threadpool(hotspots.find_hotspots, pts, eps_m, min_samples)
    return {"hotspots": spots, "points_used": sum(1 for p in pts if p["lat"] is not None),
            "synthetic_points": sum(1 for p in pts if p["synthetic"]),
            "disclaimer": "Risk indicators from historical patterns, not guaranteed future events."}


@router.get("/analytics/points")
def analytics_points(category: str | None = None, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    return [{"lat": p["lat"], "lng": p["lng"], "category": p["category"]} for p in _points(db)
            if p["lat"] is not None and (not category or p["category"] == category)]


@router.get("/analytics/timeseries")
def analytics_timeseries(months: int = 12, user: User = Depends(admin_only), db: Session = Depends(get_db)):
    return hotspots.monthly_series(_points(db), months)


@router.get("/audit-logs")
def audit_logs(limit: int = Query(default=200, le=1000), user: User = Depends(admin_only), db: Session = Depends(get_db)):
    rows = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(limit).all()
    names = {u.id: u.full_name for u in db.query(User).filter(User.id.in_({r.user_id for r in rows if r.user_id}))}
    return [{"id": r.id, "user": names.get(r.user_id, "system"), "action": r.action, "entity_type": r.entity_type,
             "entity_id": r.entity_id, "details": r.details, "ip": r.ip_address, "at": r.created_at} for r in rows]
