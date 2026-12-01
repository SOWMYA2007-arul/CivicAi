# API reference and how to test it

Interactive documentation is available at **http://localhost:8000/docs** (Swagger) and `/redoc`. In Swagger, click
**Authorize** and enter a demo email as the *username* plus its password. To use Postman, go to Import → Link and
enter `http://localhost:8000/openapi.json`. Every endpoint is then imported automatically.
All endpoints except register, login, health and ai-status need `Authorization: Bearer <token>`.

## Auth
| Method | Path | Role | Notes |
|---|---|---|---|
| POST | /api/auth/register | public | creates a **citizen** (`full_name, email, password, phone?, preferred_language`) |
| POST | /api/auth/login | public | JSON `{email,password}` → `{access_token, user}` |
| POST | /api/auth/token | public | OAuth2 form (used by Swagger Authorize) |
| GET / PATCH | /api/auth/me | any | profile |

## Complaint intake (AI clarification chat) – citizen
| Method | Path | Body |
|---|---|---|
| POST | /api/intake/sessions | – starts a session, returns the first question |
| GET | /api/intake/sessions/{sid} | – current state + messages |
| POST | /api/intake/sessions/{sid}/message | `{text}` (replying "yes" to the summary submits) |
| POST | /api/intake/sessions/{sid}/voice | multipart `file` (webm/ogg/wav/mp3/m4a) → Whisper |
| POST | /api/intake/sessions/{sid}/photo | multipart `file` (jpg/png/webp) → quality + detection |
| POST | /api/intake/sessions/{sid}/location | `{lat, lng, accuracy?}` |
| POST | /api/intake/sessions/{sid}/submit | – only allowed when `pending == "confirm_submit"` |

Every response contains `assistant_message`, `quick_replies`, `pending` (the slot being asked), `ready_to_submit`
and `understanding` (language, category, department, entities, GPS, priority, normalized text).

## Citizen complaints
| Method | Path | Notes |
|---|---|---|
| GET | /api/complaints/mine | my complaints |
| GET | /api/complaints/{id} | detail (citizen: own only; officer: own department; admin: all) |
| POST | /api/complaints/{id}/ask | `{question}` → grounded RAG answer + sources |
| GET | /api/complaints/{id}/assistant | Q&A history |
| POST | /api/complaints/{id}/feedback | `{is_resolved, rating?, comment?}` (only when status = resolved; "no" reopens) |

## Department dashboard – officer / dept_head
| Method | Path | Notes |
|---|---|---|
| GET | /api/officer/complaints?status=&priority=&overdue= | department queue |
| GET | /api/officer/stats | counts |
| POST | /api/officer/complaints/{id}/acknowledge | |
| POST | /api/officer/complaints/{id}/updates | `{update_type: progress|delay|expected_date|note, message, expected_completion_date?}` |
| POST | /api/officer/complaints/{id}/completion-photo | multipart `file` → before/after comparison |
| POST | /api/officer/complaints/{id}/resolve | form field `message` (completion photo required) |

## Admin
| Method | Path | Notes |
|---|---|---|
| GET | /api/admin/stats?include_synthetic= | overview |
| GET/POST/PATCH | /api/admin/departments | department management |
| GET/POST | /api/admin/officers, POST /api/admin/officers/{id}/toggle | officer management |
| GET/PATCH | /api/admin/categories/{id} | change category → department mapping |
| GET | /api/admin/complaints?status=&priority=&overdue=&group_id= | monitoring |
| POST | /api/admin/complaints/{id}/reassign | `{department_id, reason}` |
| GET | /api/admin/escalations; POST /api/admin/escalations/run | escalation list / run deadline check now |
| GET | /api/admin/ai-review; POST /api/admin/ai-review/{analysis_id} | `{action: accept|correct, category?, priority?}` |
| GET | /api/admin/groups; POST /api/admin/groups/recluster?days=30 | community groups, DBSCAN |
| GET | /api/admin/analytics/hotspots, /points, /timeseries | analytics |
| GET | /api/admin/audit-logs | audit trail |

## Shared
`GET /api/media/{id}` (access-checked file stream), `GET /api/notifications`, `POST /api/notifications/{id}/read`,
`POST /api/notifications/read-all`, `GET /api/health`, `GET /api/system/ai-status`.

## Manual test script (PowerShell, backend running)
```powershell
$base = "http://localhost:8000"
$tok = (Invoke-RestMethod "$base/api/auth/login" -Method Post -ContentType "application/json" `
        -Body '{"email":"citizen@civicai.demo","password":"Citizen@123"}').access_token
$h = @{ Authorization = "Bearer $tok" }
$s = Invoke-RestMethod "$base/api/intake/sessions" -Method Post -Headers $h
$r = Invoke-RestMethod "$base/api/intake/sessions/$($s.session_id)/message" -Method Post -Headers $h `
       -ContentType "application/json; charset=utf-8" -Body '{"text":"The streetlight is not working."}'
$r.assistant_message          # -> "Could you provide your street name or a nearby landmark?"
$r = Invoke-RestMethod "$base/api/intake/sessions/$($s.session_id)/message" -Method Post -Headers $h `
       -ContentType "application/json; charset=utf-8" -Body '{"text":"Gandhi Street near Murugan Temple, Adyar"}'
$r.pending                    # -> confirm_submit
Invoke-RestMethod "$base/api/intake/sessions/$($s.session_id)/submit" -Method Post -Headers $h
```
For Tamil text in PowerShell, prefer Swagger or Postman. Older PowerShell versions can mangle Unicode bodies.

## Automated tests
```powershell
cd backend
pytest -q                       # 9 tests: NLP units + full workflow (SQLite, isolated temp DB)
$env:TEST_DATABASE_URL="postgresql+psycopg://civicai:civicai_dev_password@localhost:5432/civicai_test"; pytest -q
```
(Create the `civicai_test` database first if you want to run the tests against PostgreSQL.)
