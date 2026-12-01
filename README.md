# CivicAI – Intelligent Multilingual Public Grievance Management and Department Coordination System

CivicAI lets citizens report civic problems such as garbage, potholes, streetlights, water leaks and drainage.
They can report in **Tamil, English, Tanglish or code-mixed text**, by **voice**, with **photos** and with **GPS**.
The AI understands the complaint and asks only for missing details. It routes the complaint to the right
department, suggests a priority and links reports of the same public issue from different citizens. It also
explains department updates to the citizen, escalates overdue complaints and helps verify resolution. Historical
complaints feed a hotspot risk dashboard.

> **Status:** v1 is a working, tested codebase (backend + web dashboards for citizens, officers and admins).
> Departments and officers are **simulated**. The models are trained on a **synthetic** starter dataset. You need
> to collect and evaluate real data before you can claim real-world accuracy (see `docs/DATASET.md`).

---

## 1. What is implemented, simulated or planned

| Feature | Status | How |
|---|---|---|
| Citizen / officer / admin login, RBAC | ✅ Implemented | JWT, bcrypt, role checks on every endpoint |
| Tamil / English / Tanglish / code-mixed language detection | ✅ Implemented | Script ratio + Tanglish lexicon (`app/ai/language.py`) |
| Tanglish & Tamil normalization | ✅ Implemented | Lexicon + phonetic key + fuzzy + Tamil stem matching (`normalizer.py`) |
| Complaint classification → department | ✅ Implemented, trained | TF-IDF (normalized + raw) + Logistic Regression (`classifier.py`) |
| Entity extraction (street, landmark, area, duration) | ✅ Implemented, trained | Rules + gazetteer + CRF hybrid (`ner.py`) |
| Context-aware clarification chat | ✅ Implemented | Slot-filling dialogue manager (`clarification.py`) |
| Priority (normal/high/emergency) + human review | ✅ Implemented, trained | Safety rules + ML + duration + community impact (`priority.py`) |
| Community-level duplicate linking | ✅ Implemented | Embeddings + haversine + time, online + DBSCAN (`similarity.py`) |
| Multilingual sentence embeddings | ⚙️ Optional | `sentence-transformers` (falls back to char n-gram hashing) |
| Voice complaints | ⚙️ Optional | faster-whisper (`pip install faster-whisper`) |
| Photo quality check + before/after comparison | ✅ Implemented | OpenCV: Laplacian blur, ORB + RANSAC alignment, SSIM |
| Photo issue detection (pothole/garbage) | 🧪 Needs training | YOLO training script for Colab, used once `models/vision/civic_yolo.pt` exists |
| Formal complaint generation | ✅ Implemented | Template (always) + local LLM via Ollama with a hallucination guard |
| Citizen Q&A assistant (RAG) | ✅ Implemented | TF-IDF retrieval over the complaint's own records + knowledge base |
| Deadlines, overdue, escalation, notifications | ✅ Implemented | APScheduler + configurable rules (`config/escalation.json`) |
| Resolution verification + reopen | ✅ Implemented | Completion photo required, image comparison, citizen confirms |
| Hotspot risk analysis + maps + charts | ✅ Implemented | Haversine DBSCAN + temporal features, Leaflet + Recharts |
| Departments / officers | 🎭 Simulated | Seeded by `python -m app.seed` |
| Mobile app (React Native / Expo) | 📅 Planned (Phase 7) | Will reuse the same REST API |
| Fine-tuned MuRIL / IndicBERT classifier | 📅 Script ready | `ml/scripts/train_transformer_colab.py` (run on Colab) |

You can check the live status of each AI component at `GET /api/system/ai-status` or in Admin → System & audit.

---

## 2. Project structure

```
civicai/
├── docker-compose.yml          PostgreSQL 16 + pgAdmin for development
├── backend/                    FastAPI + SQLAlchemy + AI modules
│   ├── app/
│   │   ├── main.py             app entry point, CORS, security headers, scheduler
│   │   ├── config.py           settings from .env
│   │   ├── database.py         engine / session
│   │   ├── models.py           17 database tables
│   │   ├── constants.py        roles, statuses, priorities
│   │   ├── schemas.py          request validation (Pydantic)
│   │   ├── security.py         bcrypt, JWT, RBAC, audit log helper
│   │   ├── seed.py             departments, simulated officers, demo users, synthetic history
│   │   ├── routers/            auth, intake (AI chat), complaints, officer, admin, misc
│   │   ├── services/           complaint fusion, workflow/escalation, secure media storage
│   │   └── ai/                 language, normalizer, ner, classifier, priority, clarification,
│   │                           similarity, generation, assistant (RAG), llm, speech, vision, hotspots
│   ├── config/                 city.json, categories.json, escalation.json, priority_rules.json,
│   │                           lexicon.json, knowledge_base.json   ← all configurable, no code change
│   ├── ml/
│   │   ├── data/               synthetic_complaints.csv, synthetic_ner.jsonl, real/ (your data)
│   │   └── scripts/            generate_synthetic, train_classifier, train_ner, evaluate, train_all,
│   │                           train_transformer_colab, train_yolo_colab, evaluate_asr
│   ├── models/                 trained model files (created by training)
│   ├── media/                  uploaded photos / audio (private, never served statically)
│   ├── tests/                  pytest: NLP unit tests + full end-to-end workflow test
│   ├── requirements.txt        core dependencies
│   └── requirements-ml.txt     optional heavy AI (sentence-transformers, faster-whisper)
├── frontend/                   React + TypeScript + Tailwind (Vite)
│   └── src/pages/              citizen/, officer/, admin/
└── docs/                       architecture, database, API, dataset, evaluation, roadmap, novelty, demo
```

---

## 3. Setup on Windows (step by step)

You need Python 3.11, Node.js 22, Docker Desktop and Git. Run every command in the **VS Code terminal (PowerShell)**
unless the step says otherwise.

### 3.1 Start PostgreSQL (Docker)
```powershell
cd civicai
docker compose up -d
docker compose ps          # "civicai-db" should show (healthy)
```
pgAdmin is available at http://localhost:5050 (admin@civicai.demo / admin123). To connect it to the database,
use host `db`, user `civicai` and password `civicai_dev_password`.

### 3.2 Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
# If PowerShell blocks scripts, run once:  Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env          # then edit JWT_SECRET in .env
```

Train the CPU models. This takes about 30 seconds and writes `models/*.joblib` and `ml/reports/*.json`:
```powershell
python -m ml.scripts.train_all
```

Create the tables, departments, simulated officers and demo users, plus 400 synthetic historical complaints for the hotspot dashboard:
```powershell
python -m app.seed --history 400
```

Run the tests and start the API:
```powershell
pytest -q
uvicorn app.main:app --reload
```
Open http://localhost:8000/docs (Swagger UI). Use **Authorize** with a demo email and password.

### 3.3 Frontend (second terminal)
```powershell
cd civicai\frontend
npm install
npm run dev
```
Open http://localhost:5173. The dev server forwards `/api` to the backend on port 8000.

### 3.4 Demo accounts
| Role | Email | Password |
|---|---|---|
| Citizen | citizen@civicai.demo | Citizen@123 |
| Admin | admin@civicai.demo | Admin@123 |
| Officer | `<dept>.officer@civicai.demo` (`san`, `road`, `elec`, `water`, `drain`, `parks`, `vet`, `works`) | Officer@123 |
| Department head | `<dept>.head@civicai.demo` | Officer@123 |

### 3.5 Optional AI components
```powershell
# Local LLM (free) for more natural formal complaints and answers: install Ollama from https://ollama.com, then
ollama pull qwen2.5:3b
# Multilingual embeddings + voice (CPU builds)
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-ml.txt
```
Restart the backend after installing. Everything still works without these components; the system falls back to
templates or char n-gram embeddings, and `/api/system/ai-status` shows which mode is active.

---

## 4. Ten-minute demo
See `docs/DEMO.md`. In short:
1. Log in as the citizen, go to **Report a problem** and type `Enga area la rendu naala water pipe odanju thanni leak aaguthu`.
2. The AI detects Tanglish, Water leakage and two days, then asks **only** for the location. Reply `Mylapore, Kutchery Road, Saravana Stores kitta`.
3. Submit. A formal complaint is generated and routed to the Water Supply Department.
4. Log in as `water.officer@civicai.demo`, acknowledge the complaint and post a delay update ("…after the material arrives").
5. As the citizen, ask "Why is my complaint delayed?". The answer is grounded in the officer's update.
6. As the officer, upload a completion photo (the image comparison runs), then resolve. As the citizen, confirm or reopen.
7. As the admin, look at the community groups, escalations ("Run deadline check now"), AI review and Hotspots.

---

## 5. Documentation
- `docs/ARCHITECTURE.md` – architecture diagram, data flow, module responsibilities, technical challenges
- `docs/DATABASE.md` – ER diagram and table relationships
- `docs/API.md` – every endpoint and how to test it (Swagger / Postman)
- `docs/DATASET.md` – dataset design, annotation guide, collecting real data, image dataset plan
- `docs/EVALUATION.md` – metrics, baselines, ablations and the results of the development run (synthetic)
- `docs/NOVELTY.md` – how to explain and defend the research contributions
- `docs/ROADMAP.md` – phase-by-phase plan and what to build next
- `docs/DEMO.md` – the full demonstration script


---

---

---

## 📸 Website Screenshots

### 1. Admin Dashboard
![Admin Dashboard](screenshots/admin_dashboard.jpeg)

### 2. Citizen Complaint Dashboard
![Citizen Complaint Dashboard](screenshots/citizen_complaint_dashboard.jpeg)

### 3. Citizen Information
![Citizen Information](screenshots/citizen_info.jpeg)

### 4. Citizens Agent LLM
![Citizens Agent LLM](screenshots/citizens_agent_llm.jpeg)

### 5. Department Dashboard
![Department Dashboard](screenshots/department_dashboard.jpeg)

### 6. Department Issue Box
![Department Issue Box](screenshots/department_issue_box.jpeg)

### 7. Issue Statistics
![Issue Statistics](screenshots/issue_statistics.jpeg)
