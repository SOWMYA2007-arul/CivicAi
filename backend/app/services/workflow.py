"""Complaint workflow: status changes, notifications, assignment, deadlines and escalation."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import load_json_config
from app.models import (
    Complaint,
    ComplaintAssignment,
    ComplaintStatusHistory,
    EscalationHistory,
    Notification,
    Officer,
    Role,
    Status,
    User,
)

log = logging.getLogger(__name__)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def notify(db: Session, user_id: int, title: str, body: str, complaint_id: int | None = None) -> None:
    db.add(Notification(user_id=user_id, title=title, body=body, complaint_id=complaint_id))


def change_status(db: Session, c: Complaint, to_status: str, by: User | None, note: str | None = None) -> None:
    if c.status == to_status:
        return
    db.add(ComplaintStatusHistory(complaint_id=c.id, from_status=c.status, to_status=to_status,
                                  changed_by=by.id if by else None, note=note))
    c.status = to_status
    c.updated_at = now_utc()


def set_deadlines(c: Complaint, start: datetime | None = None) -> None:
    sla = load_json_config("escalation.json")["sla_hours"][c.priority]
    start = start or now_utc()
    c.due_ack_at = start + timedelta(hours=sla["ack_hours"])
    c.due_resolve_at = start + timedelta(hours=sla["resolve_hours"])


def pick_officer(db: Session, department_id: int, level: int = 1) -> Officer | None:
    """Least-loaded active officer of the given level in the department."""
    officers = db.query(Officer).filter(Officer.department_id == department_id, Officer.level == level,
                                        Officer.is_active.is_(True)).all()
    if not officers:
        return None
    loads = dict(
        db.query(ComplaintAssignment.officer_id, func.count(ComplaintAssignment.id))
        .join(Complaint, Complaint.id == ComplaintAssignment.complaint_id)
        .filter(ComplaintAssignment.is_current.is_(True), Complaint.status.in_(Status.ACTIVE))
        .group_by(ComplaintAssignment.officer_id).all()
    )
    return min(officers, key=lambda o: (loads.get(o.id, 0), o.id))


def assign(db: Session, c: Complaint, department_id: int, by: User | None, reason: str) -> ComplaintAssignment:
    for a in db.query(ComplaintAssignment).filter_by(complaint_id=c.id, is_current=True):
        a.is_current = False
    officer = pick_officer(db, department_id) or pick_officer(db, department_id, level=2)
    a = ComplaintAssignment(complaint_id=c.id, department_id=department_id, officer_id=officer.id if officer else None,
                            assigned_by=by.id if by else None, reason=reason)
    db.add(a)
    c.department_id = department_id
    change_status(db, c, Status.ASSIGNED, by, reason)
    if officer:
        notify(db, officer.user_id, f"New complaint {c.public_id}",
               f"A {c.priority} priority complaint has been assigned to you.", c.id)
    return a


def current_assignment(db: Session, c: Complaint) -> ComplaintAssignment | None:
    return db.query(ComplaintAssignment).filter_by(complaint_id=c.id, is_current=True).first()


def _escalation_target(db: Session, c: Complaint, target_role: str) -> User | None:
    if target_role == "dept_head" and c.department_id:
        head = db.query(Officer).filter_by(department_id=c.department_id, level=2, is_active=True).first()
        if head:
            return head.user
    return db.query(User).filter_by(role=Role.ADMIN, is_active=True).order_by(User.id).first()


def run_escalation_check(db: Session, now: datetime | None = None) -> list[dict]:
    """Mark overdue complaints and escalate them according to config/escalation.json."""
    now = now or now_utc()
    rules = load_json_config("escalation.json")["rules"]
    actions = []
    active = db.query(Complaint).filter(Complaint.status.in_(Status.ACTIVE), Complaint.is_synthetic.is_(False)).all()
    for c in active:
        ack_due, res_due = aware(c.due_ack_at), aware(c.due_resolve_at)
        overdue = bool((ack_due and not c.acknowledged_at and now > ack_due) or (res_due and now > res_due))
        if overdue and not c.is_overdue:
            c.is_overdue = True
            a = current_assignment(db, c)
            if a and a.officer:
                notify(db, a.officer.user_id, f"Complaint {c.public_id} is overdue",
                       "This complaint has passed its deadline. Please acknowledge or update it.", c.id)
        for rule in rules:
            if c.escalation_level >= rule["level"]:
                continue
            due = ack_due if rule["trigger"] == "ack_overdue" else res_due
            if rule["trigger"] == "ack_overdue" and c.acknowledged_at:
                continue
            if not due or now <= due + timedelta(hours=rule.get("grace_hours", 0)):
                continue
            target = _escalation_target(db, c, rule["escalate_to"])
            reason = rule["description"]
            db.add(EscalationHistory(complaint_id=c.id, level=rule["level"], trigger=rule["trigger"], reason=reason,
                                     escalated_to_user_id=target.id if target else None))
            c.escalation_level = rule["level"]
            c.updated_at = now
            if target:
                notify(db, target.id, f"Escalation: complaint {c.public_id}",
                       f"Escalated to you (level {rule['level']}): {reason}.", c.id)
            notify(db, c.citizen_id, f"Your complaint {c.public_id} was escalated",
                   f"Because: {reason}. It has been escalated to a higher-level officer.", c.id)
            actions.append({"complaint": c.public_id, "level": rule["level"], "reason": reason,
                            "to": target.full_name if target else None})
    db.commit()
    if actions:
        log.info("Escalation check: %d escalations", len(actions))
    return actions
