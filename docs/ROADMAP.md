# Development roadmap

Your original plan asked for phases. The codebase already contains Phases 1–6 in working form. Treat each phase
below as **"verify, understand, then improve"**: run its checks, read its code, and don't move on until the
checks pass on your laptop.

| Phase | Contents | Status in this codebase | Your verification checklist |
|---|---|---|---|
| 1 Planning | architecture, folders, DB, API, wireframes | ✅ docs/ + code | Read ARCHITECTURE.md, DATABASE.md; open /docs |
| 2 Basic app | auth, submission, DB, 3 dashboards | ✅ | `pytest -q`; log in as each demo role |
| 3 Core NLP | dataset, language ID, normalization, classifier, NER, clarification | ✅ trained on synthetic | `train_all`; try 10 of your own Tanglish sentences in the chat |
| 4 Advanced AI | priority, voice, photo, duplicates, grouping | ✅ / ⚙️ voice + embeddings optional / 🧪 YOLO needs training | install requirements-ml; record a voice complaint; two citizens report the same spot |
| 5 Dept intelligence | formal text, RAG assistant, tracking, deadlines, escalation | ✅ | set `ack_hours` to 0.02 in escalation.json, restart, wait 1 minute (or press "Run deadline check now") |
| 6 Research novelty | fusion, resolution verification, hotspots, analytics | ✅ | completion-photo flow; Hotspots tab |
| 7 Final | mobile app, push notifications, security testing, integration tests, real-data evaluation, deployment | 📅 next | see below |

## What to do next (in order)
1. **Weeks 1–2: real data.** Collect 500+ real complaints (DATASET.md §3) and annotate them with 2 annotators.
   Retrain and report real-test metrics next to the synthetic ones.
2. **Week 3: embeddings + voice.** Install `requirements-ml.txt`, re-run the duplicate evaluation with
   multilingual MiniLM, and record 50 voice clips for WER.
3. **Week 4: transformer comparison.** Run `train_transformer_colab.py` with MuRIL and with IndicBERTv2, and
   compare them against the TF-IDF model on the **real** test set.
4. **Weeks 5–6: photo detector.** Label images and train YOLO on Colab, drop `civic_yolo.pt` into
   `models/vision/`, and measure mAP.
5. **Weeks 7–8: mobile app (Expo).** Build citizen screens only (login, report with camera/GPS/mic, track, ask,
   confirm) against the same API, and add Expo push notifications.
6. **Week 9: hardening.** Add Alembic migrations, login rate limiting, refresh tokens, HTTPS reverse proxy (Caddy),
   OWASP ZAP baseline scan, an integration test pass, and a backup cron job.
7. **Week 10: deployment + report.** Use a free tier or campus server: Docker image for the backend, static
   build for the frontend, and a managed Postgres. Then write the final evaluation report.

## Ideas for extra credit
- Active learning: send low-confidence predictions to annotators first.
- An officer workload dashboard and SLA compliance per department.
- Tamil text-to-speech of assistant answers, for accessibility.
