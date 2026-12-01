"""Database models (SQLAlchemy 2.0 ORM).

Design notes
------------
* Every citizen complaint keeps its OWN row and public ID. Duplicate /
  community detection only LINKS complaints to a ComplaintGroup; nothing is
  ever merged or deleted.
* Status changes are appended to complaint_status_history (never overwritten).
* AI outputs are stored separately in ai_analysis so that model predictions
  can be reviewed and corrected by humans (admin "AI prediction review").
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.constants import Priority, Role, Status  # noqa: F401  (re-exported)
from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- users


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default=Role.CITIZEN, index=True)
    preferred_language: Mapped[str] = mapped_column(String(10), default="en")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    officer_profile: Mapped["Officer | None"] = relationship(back_populates="user", uselist=False)


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)

    officers: Mapped[list["Officer"]] = relationship(back_populates="department")


class Officer(Base):
    __tablename__ = "officers"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    designation: Mapped[str] = mapped_column(String(120), default="Assistant Engineer")
    # 1 = field officer, 2 = department head, 3 = city-level authority (admin)
    level: Mapped[int] = mapped_column(Integer, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    user: Mapped[User] = relationship(back_populates="officer_profile")
    department: Mapped[Department | None] = relationship(back_populates="officers")


class Category(Base):
    """Complaint category with a configurable department mapping."""

    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    department: Mapped[Department | None] = relationship()


# ---------------------------------------------------------------------- complaints


class ComplaintGroup(Base):
    """A community-level issue that links several citizens' complaints."""

    __tablename__ = "complaint_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))
    label: Mapped[str] = mapped_column(String(255), default="")
    centroid_lat: Mapped[float | None] = mapped_column(Float)
    centroid_lng: Mapped[float | None] = mapped_column(Float)
    report_count: Mapped[int] = mapped_column(Integer, default=1)
    method: Mapped[str] = mapped_column(String(40), default="online")  # online | dbscan
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    category: Mapped[Category | None] = relationship()
    complaints: Mapped[list["Complaint"]] = relationship(back_populates="group")


class Complaint(Base):
    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str | None] = mapped_column(String(30), unique=True, index=True)
    citizen_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), index=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("complaint_groups.id"), index=True)

    original_text: Mapped[str] = mapped_column(Text, default="")
    original_language: Mapped[str] = mapped_column(String(15), default="en")
    normalized_text: Mapped[str] = mapped_column(Text, default="")
    formal_text: Mapped[str] = mapped_column(Text, default="")
    formal_text_source: Mapped[str] = mapped_column(String(20), default="template")  # template | llm
    input_modes: Mapped[list] = mapped_column(JSON, default=list)  # ["text","voice","photo","gps"]

    priority: Mapped[str] = mapped_column(String(15), default=Priority.NORMAL, index=True)
    priority_reasons: Mapped[list] = mapped_column(JSON, default=list)
    needs_human_review: Mapped[bool] = mapped_column(Boolean, default=False)
    priority_reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    status: Mapped[str] = mapped_column(String(20), default=Status.SUBMITTED, index=True)
    escalation_level: Mapped[int] = mapped_column(Integer, default=0)
    is_overdue: Mapped[bool] = mapped_column(Boolean, default=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)  # demo/historical seed data

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_ack_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_resolve_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expected_completion_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    citizen: Mapped[User] = relationship(foreign_keys=[citizen_id])
    category: Mapped[Category | None] = relationship()
    department: Mapped[Department | None] = relationship()
    group: Mapped[ComplaintGroup | None] = relationship(back_populates="complaints")
    location: Mapped["ComplaintLocation | None"] = relationship(back_populates="complaint", uselist=False)
    media: Mapped[list["ComplaintMedia"]] = relationship(back_populates="complaint")
    analyses: Mapped[list["AIAnalysis"]] = relationship(back_populates="complaint", order_by="AIAnalysis.id")
    updates: Mapped[list["ComplaintUpdate"]] = relationship(back_populates="complaint", order_by="ComplaintUpdate.id")
    status_history: Mapped[list["ComplaintStatusHistory"]] = relationship(
        back_populates="complaint", order_by="ComplaintStatusHistory.id"
    )
    assignments: Mapped[list["ComplaintAssignment"]] = relationship(
        back_populates="complaint", order_by="ComplaintAssignment.id"
    )
    escalations: Mapped[list["EscalationHistory"]] = relationship(
        back_populates="complaint", order_by="EscalationHistory.id"
    )


class ComplaintStatusHistory(Base):
    __tablename__ = "complaint_status_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20))
    changed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))  # None = system
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    complaint: Mapped[Complaint] = relationship(back_populates="status_history")


class ComplaintLocation(Base):
    __tablename__ = "complaint_locations"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), unique=True)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    accuracy_m: Mapped[float | None] = mapped_column(Float)
    coord_source: Mapped[str | None] = mapped_column(String(20))  # gps | gazetteer | none
    street: Mapped[str | None] = mapped_column(String(255))
    landmark: Mapped[str | None] = mapped_column(String(255))
    locality: Mapped[str | None] = mapped_column(String(120))
    manual_text: Mapped[str | None] = mapped_column(Text)

    complaint: Mapped[Complaint] = relationship(back_populates="location")


class ComplaintMedia(Base):
    __tablename__ = "complaint_media"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int | None] = mapped_column(ForeignKey("complaints.id"), index=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("chat_sessions.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # photo | audio | completion_photo
    file_path: Mapped[str] = mapped_column(String(500))  # relative to MEDIA_DIR, never public
    mime_type: Mapped[str] = mapped_column(String(80))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    analysis: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    complaint: Mapped[Complaint | None] = relationship(back_populates="media")


class AIAnalysis(Base):
    __tablename__ = "ai_analysis"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), index=True)
    language: Mapped[str] = mapped_column(String(15))
    language_scores: Mapped[dict] = mapped_column(JSON, default=dict)
    normalized_text: Mapped[str] = mapped_column(Text, default="")
    transcript: Mapped[str | None] = mapped_column(Text)
    category_pred: Mapped[str | None] = mapped_column(String(40))
    category_confidence: Mapped[float | None] = mapped_column(Float)
    category_probs: Mapped[dict] = mapped_column(JSON, default=dict)
    category_method: Mapped[str] = mapped_column(String(40), default="")
    entities: Mapped[dict] = mapped_column(JSON, default=dict)
    priority_pred: Mapped[str | None] = mapped_column(String(15))
    priority_details: Mapped[dict] = mapped_column(JSON, default=dict)
    image_analysis: Mapped[dict] = mapped_column(JSON, default=dict)
    model_versions: Mapped[dict] = mapped_column(JSON, default=dict)
    review_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|accepted|corrected
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    corrected_category: Mapped[str | None] = mapped_column(String(40))
    corrected_priority: Mapped[str | None] = mapped_column(String(15))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    complaint: Mapped[Complaint] = relationship(back_populates="analyses")


class ComplaintAssignment(Base):
    __tablename__ = "complaint_assignments"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    officer_id: Mapped[int | None] = mapped_column(ForeignKey("officers.id"))
    assigned_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))  # None = system
    reason: Mapped[str] = mapped_column(String(255), default="")
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    complaint: Mapped[Complaint] = relationship(back_populates="assignments")
    officer: Mapped[Officer | None] = relationship()
    department: Mapped[Department] = relationship()


class ComplaintUpdate(Base):
    """An ACTUAL update written by a department officer (never generated)."""

    __tablename__ = "complaint_updates"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    update_type: Mapped[str] = mapped_column(String(30))  # acknowledged|progress|delay|expected_date|resolved|note
    message: Mapped[str] = mapped_column(Text)
    simplified_message: Mapped[str | None] = mapped_column(Text)  # citizen-friendly explanation
    simplified_source: Mapped[str | None] = mapped_column(String(20))
    expected_completion_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    complaint: Mapped[Complaint] = relationship(back_populates="updates")
    author: Mapped[User] = relationship()


class ChatSession(Base):
    """Clarification conversation used while a citizen is creating a complaint."""

    __tablename__ = "chat_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    citizen_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    state: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | submitted | abandoned
    complaint_id: Mapped[int | None] = mapped_column(ForeignKey("complaints.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ChatHistory(Base):
    __tablename__ = "chat_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey("chat_sessions.id"), index=True)
    complaint_id: Mapped[int | None] = mapped_column(ForeignKey("complaints.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(String(15))  # citizen | assistant
    content: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    complaint_id: Mapped[int | None] = mapped_column(ForeignKey("complaints.id"))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ResolutionEvidence(Base):
    __tablename__ = "resolution_evidence"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), index=True)
    before_media_id: Mapped[int | None] = mapped_column(ForeignKey("complaint_media.id"))
    after_media_id: Mapped[int] = mapped_column(ForeignKey("complaint_media.id"))
    comparison: Mapped[dict] = mapped_column(JSON, default=dict)
    change_score: Mapped[float | None] = mapped_column(Float)
    hint: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Feedback(Base):
    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), index=True)
    citizen_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    is_resolved: Mapped[bool] = mapped_column(Boolean)
    rating: Mapped[int | None] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EscalationHistory(Base):
    __tablename__ = "escalation_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[int] = mapped_column(ForeignKey("complaints.id"), index=True)
    level: Mapped[int] = mapped_column(Integer)
    trigger: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str] = mapped_column(Text)
    escalated_to_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    complaint: Mapped[Complaint] = relationship(back_populates="escalations")
    escalated_to: Mapped[User | None] = relationship()


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(80))
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
