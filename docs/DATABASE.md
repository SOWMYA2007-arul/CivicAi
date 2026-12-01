# Database design (PostgreSQL 16, SQLAlchemy 2.0)

All tables are defined in `backend/app/models.py` and created by `init_db()`, which runs at startup and when
you seed. For schema changes after v1, add Alembic migrations (planned).

```mermaid
erDiagram
  USERS ||--o| OFFICERS : "has profile"
  DEPARTMENTS ||--o{ OFFICERS : employs
  DEPARTMENTS ||--o{ CATEGORIES : "handles (configurable)"
  USERS ||--o{ COMPLAINTS : files
  CATEGORIES ||--o{ COMPLAINTS : classifies
  DEPARTMENTS ||--o{ COMPLAINTS : "responsible for"
  COMPLAINT_GROUPS ||--o{ COMPLAINTS : "links (never merges)"
  COMPLAINTS ||--|| COMPLAINT_LOCATIONS : "located at"
  COMPLAINTS ||--o{ COMPLAINT_MEDIA : evidence
  COMPLAINTS ||--o{ AI_ANALYSIS : "AI outputs"
  COMPLAINTS ||--o{ COMPLAINT_ASSIGNMENTS : "assignment history"
  OFFICERS ||--o{ COMPLAINT_ASSIGNMENTS : assigned
  COMPLAINTS ||--o{ COMPLAINT_UPDATES : "officer updates"
  COMPLAINTS ||--o{ COMPLAINT_STATUS_HISTORY : "status log"
  COMPLAINTS ||--o{ ESCALATION_HISTORY : escalations
  COMPLAINTS ||--o{ RESOLUTION_EVIDENCE : "before/after"
  COMPLAINTS ||--o{ FEEDBACK : "citizen confirmation"
  USERS ||--o{ CHAT_SESSIONS : "intake chats"
  CHAT_SESSIONS ||--o{ CHAT_HISTORY : messages
  CHAT_SESSIONS ||--o{ COMPLAINT_MEDIA : "uploads before submit"
  USERS ||--o{ NOTIFICATIONS : receives
  USERS ||--o{ AUDIT_LOGS : performs
```

| Table | Purpose | Key columns / notes |
|---|---|---|
| users | every account | `role` ∈ citizen/officer/dept_head/admin, bcrypt `password_hash` |
| departments | simulated departments | `code`, `is_simulated` |
| officers | officer profile | `user_id` (1-1), `department_id`, `level` (1 field, 2 head) |
| categories | configurable category → department | `code`, `department_id` |
| complaints | one row per citizen complaint | `public_id` (CIV-YYYY-NNNNNN), original + normalized + formal text, `priority`, `status`, deadlines, `escalation_level`, `group_id`, `is_synthetic` |
| complaint_locations | fused location | GPS or gazetteer coordinates, `coord_source`, street / landmark / locality / citizen's words |
| complaint_media | photos, voice, completion photos | private relative path, SHA-256, MIME, analysis JSON; linked to a session before submit |
| ai_analysis | every AI output, reviewable | language scores, category probs + method, entities, priority details, image analysis, model versions, `review_status`, corrections |
| complaint_assignments | assignment history | `is_current`, reason, assigned_by (NULL = system) |
| complaint_updates | ACTUAL officer updates | message + citizen-friendly `simplified_message` (+ source), expected date |
| complaint_status_history | append-only status log | from → to, who, note |
| chat_sessions / chat_history | clarification dialogue and complaint Q&A | JSON dialogue state; messages with metadata (sources, intent) |
| complaint_groups | community-level issue | centroid, report_count, method (online / dbscan) |
| resolution_evidence | before/after comparison | SSIM, changed area, same-scene confidence, hint |
| feedback | citizen resolution confirmation | is_resolved, rating, comment |
| escalation_history | every escalation | level, trigger, reason, escalated_to |
| notifications | in-app notifications | user, complaint, read flag |
| audit_logs | security audit trail | user, action, entity, details, IP |

**Normalisation.** Departments, categories, officers and users are separate entities. Locations, media, AI
outputs, assignments, updates, statuses and escalations are child tables of `complaints` with 1-1 or 1-N
relationships. Nothing that has a history is overwritten: status, assignment and AI review are all append-only
or flagged as current.

**Privacy.** Officers see only the citizen's name, never their email or phone. Citizens see only their own
complaints. Media files are streamed only after an access check.

**Backup & recovery (Docker, PowerShell):**
```powershell
# backup (the dump is written inside the container, then copied out - avoids PowerShell text redirection)
docker exec civicai-db pg_dump -U civicai -Fc -f /tmp/civicai.dump civicai
docker cp civicai-db:/tmp/civicai.dump .\civicai.dump
# restore
docker cp .\civicai.dump civicai-db:/tmp/civicai.dump
docker exec civicai-db pg_restore -U civicai -d civicai --clean /tmp/civicai.dump
```
Back up `backend/media/` together with the database dump.
