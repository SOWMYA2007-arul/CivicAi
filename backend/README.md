# CivicAI backend (FastAPI)

See the root `README.md` for the full Windows setup. Quick reference (venv active, inside `backend/`):

```powershell
pip install -r requirements.txt
python -m ml.scripts.train_all          # synthetic data -> train classifier, priority, CRF NER -> evaluate
python -m app.seed --history 400        # tables, departments, simulated officers, demo users, synthetic history
pytest -q                               # tests
uvicorn app.main:app --reload           # http://localhost:8000/docs
```

Layout: `app/routers` (HTTP), `app/services` (business logic), `app/ai` (AI modules, each usable on its own),
`config/*.json` (everything configurable), `ml/scripts` (data, training, evaluation, Colab scripts).

Try an AI module on its own:
```powershell
python -c "from app.ai.pipeline import analyze_text; import json; print(json.dumps(analyze_text('Enga street la rendu naala garbage edukala'), indent=1, ensure_ascii=False))"
```
