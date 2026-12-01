# CivicAI architecture

## 1. Recommended architecture (and why)

CivicAI is a **modular monolith**: a single FastAPI service that contains clearly separated AI modules, with
PostgreSQL as the single source of truth and a React single-page app with three role-based interfaces. A future
Expo mobile app will use the same REST API.

Why not microservices? For a student team on a 16 GB CPU laptop, one deployable backend is far easier to run,
debug and demonstrate. Each AI module (`app/ai/*.py`) has a narrow, pure-function interface, so a heavy component
(Whisper, YOLO, an LLM) can later be moved into its own worker service without rewriting callers.

```mermaid
flowchart LR
  subgraph Clients
    W[React web app<br/>Citizen · Officer · Admin]
    M[Expo mobile app<br/>planned]
  end
  W & M -->|REST + JWT| API

  subgraph Backend[FastAPI backend]
    API[Routers<br/>auth · intake · complaints · officer · admin]
    SVC[Services<br/>evidence fusion · workflow · media]
    SCH[APScheduler<br/>deadline & escalation job]
    subgraph AI[AI modules]
      LID[Language ID]
      NORM[Tanglish/Tamil<br/>normalizer]
      CLS[Category classifier]
      NER[NER rules+CRF]
      CLAR[Clarification<br/>dialogue manager]
      PRI[Priority<br/>rules+ML]
      SIM[Embeddings + geo + time<br/>grouping / DBSCAN]
      GEN[Formal complaint<br/>generator]
      RAG[RAG assistant]
      ASR[Whisper ASR]
      CV[OpenCV / YOLO]
      HOT[Hotspot analysis]
    end
    API --> SVC --> AI
    SCH --> SVC
  end

  SVC --> DB[(PostgreSQL)]
  SVC --> FS[(Private media storage)]
  GEN & RAG -.optional.-> OLL[Ollama local LLM]
  CFG[config/*.json<br/>city · categories · SLA · rules · lexicon · KB] --> AI & SVC
```

## 2. End-to-end data flow

```mermaid
sequenceDiagram
  actor C as Citizen
  participant UI as Web app
  participant I as Intake API
  participant AI as AI pipeline
  participant DB as PostgreSQL
  actor O as Officer
  C->>UI: text / voice / photo / GPS
  UI->>I: POST /intake/sessions/{id}/message|voice|photo|location
  I->>AI: ASR (voice) → language ID → normalize → classify → NER → priority
  AI-->>I: updated slots + next question (only missing info, or conflict check)
  I-->>UI: assistant message + live "what I understood" panel
  C->>UI: confirm
  UI->>I: POST /submit
  I->>AI: fuse evidence → link to community group → final priority → formal text
  I->>DB: complaint, location, media, ai_analysis, status history, assignment, deadlines
  I->>O: notification
  O->>DB: acknowledge / updates / completion photo / resolve (all audited)
  Note over DB: scheduler checks deadlines → overdue → escalation + notifications
  C->>UI: "Why is it delayed?"
  UI->>AI: RAG over complaint records + knowledge base
  C->>UI: confirm resolution or reopen
```

## 3. Module responsibilities

| Module | Input → Output | Technique |
|---|---|---|
| `language.py` | text → en / ta / tanglish / mixed | Tamil-script ratio + Tanglish lexicon ratio |
| `normalizer.py` | any text → canonical English concepts | multiword lexicon, exact, phonetic key, fuzzy, English synonyms, Tamil longest-prefix stems |
| `classifier.py` | raw + normalized → category + probabilities | 3-view TF-IDF + Logistic Regression; keyword fallback |
| `ner.py` | text → street, landmark, locality(+coords), duration | rules + city gazetteer + CRF; spans copied from the citizen's words |
| `clarification.py` | state + new input → next question | slot filling, conflict detection (photo vs text, GPS vs typed area) |
| `priority.py` | text, duration, related reports → priority | config safety rules ∨ ML (conf ≥ 0.6) ∨ duration ∨ community impact |
| `similarity.py` | complaints → links / clusters | multilingual embeddings on normalized text, haversine, time decay, DBSCAN |
| `generation.py` | extracted facts → formal complaint | template; optional Ollama JSON output + numeric hallucination guard |
| `assistant.py` | question + records → grounded answer | intent detection, TF-IDF retrieval, template answer, optional LLM rewrite with guard |
| `speech.py` | audio → transcript | faster-whisper (CPU int8) |
| `vision.py` | photo(s) → quality, detections, change evidence | OpenCV Laplacian, ORB+RANSAC homography, SSIM; YOLO when trained |
| `hotspots.py` | history → risk-ranked hotspots | haversine DBSCAN per category + recurrence/trend features |
| `services/workflow.py` | status, assignment, SLA, escalation | least-loaded officer, config-driven escalation ladder |

## 4. Key design rules
- **Never invent facts.** Locations are copied from the citizen's text. Generated text and answers can only use
  numbers and dates that exist in the records (this is checked in code).
- **Never merge citizens' complaints.** Grouping only sets `complaints.group_id`, and each complaint keeps its
  own public ID.
- **Humans decide safety-critical outcomes.** An emergency priority requires admin review, and the citizen's
  confirmation decides whether a complaint is resolved.
- **Configuration, not code.** Categories, department mapping, SLA hours, escalation ladder, safety rules,
  lexicon, city gazetteer and knowledge base all live in `backend/config/*.json`. The category → department
  mapping can also be edited in the admin UI.
- **Graceful degradation.** Each optional component has an honest fallback, and its status is reported by
  `/api/system/ai-status`.

## 5. Technical challenges and limitations (be ready to discuss these)
1. **No standard Tanglish spelling.** One word can be spelled many ways (thanni/tanni/thani). The phonetic key
   and fuzzy matching handle common variants, and you grow the lexicon from real data.
2. **Synthetic data bias.** Template-generated data makes evaluation optimistic. The random split scores 100%,
   while the template-held-out split is harder. Real complaints are required for credible numbers.
3. **Tamil morphology.** Agglutinative suffixes (தெருவில் = தெரு + இல்) are handled with longest-prefix stems,
   which is a simple approach. A proper Tamil morphological analyser would do better.
4. **Location ambiguity.** Typed areas map to approximate locality centres (gazetteer). GPS is preferred. Real
   deployment needs an official ward/street gazetteer or a geocoder.
5. **Photo understanding needs labelled data.** COCO-pretrained YOLO models have no pothole or garbage classes.
6. **LLM size vs laptop.** A 3B model on CPU is slow and imperfect in Tamil, so templates remain the trusted
   path and the LLM output is accepted only after it passes validation.
7. **Duplicate vs nearby-but-different issues.** Two separate potholes 100 m apart look similar. The radius and
   threshold are configurable, and the admin can re-cluster.
8. **Real government integration** is out of scope for v1. The departments are simulated.
