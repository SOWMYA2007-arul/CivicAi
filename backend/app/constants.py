"""Shared constants (kept free of database imports so AI modules can use them standalone)."""


class Role:
    CITIZEN = "citizen"
    OFFICER = "officer"
    DEPT_HEAD = "dept_head"
    ADMIN = "admin"
    ALL = {CITIZEN, OFFICER, DEPT_HEAD, ADMIN}
    STAFF = {OFFICER, DEPT_HEAD, ADMIN}


class Status:
    SUBMITTED = "submitted"
    ASSIGNED = "assigned"
    ACKNOWLEDGED = "acknowledged"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"  # resolved by department, awaiting citizen confirmation
    CLOSED = "closed"  # citizen confirmed
    REOPENED = "reopened"
    ACTIVE = {SUBMITTED, ASSIGNED, ACKNOWLEDGED, IN_PROGRESS, REOPENED}


class Priority:
    NORMAL = "normal"
    HIGH = "high"
    EMERGENCY = "emergency"
    ORDER = {NORMAL: 0, HIGH: 1, EMERGENCY: 2}
