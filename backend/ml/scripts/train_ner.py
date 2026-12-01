"""Train the CRF NER tagger (STREET / LANDMARK / LOCALITY / DURATION).

Usage:  python -m ml.scripts.train_ner
Requires: pip install sklearn-crfsuite
"""
from __future__ import annotations

import json
import random

import joblib

from app.ai.ner import sent_features
from ml.scripts.common import DATA_DIR, MODELS_DIR, REAL_DIR, save_report


def load_ner() -> list[dict]:
    rows = [json.loads(line) for line in open(DATA_DIR / "synthetic_ner.jsonl", encoding="utf-8")]
    if REAL_DIR.exists():
        for p in REAL_DIR.glob("*.jsonl"):
            rows += [{**json.loads(line), "template_id": f"real:{i}"} for i, line in enumerate(open(p, encoding="utf-8"))]
    return rows


def template_split(rows: list[dict], seed: int = 42, test_frac: float = 0.2):
    templates = sorted({r["template_id"] for r in rows})
    random.Random(seed).shuffle(templates)
    test_t = set(templates[: int(len(templates) * test_frac)])
    return [r for r in rows if r["template_id"] not in test_t], [r for r in rows if r["template_id"] in test_t]


def train(rows: list[dict]):
    import sklearn_crfsuite

    crf = sklearn_crfsuite.CRF(algorithm="lbfgs", c1=0.1, c2=0.05, max_iterations=150, all_possible_transitions=True)
    crf.fit([sent_features(r["tokens"]) for r in rows], [r["labels"] for r in rows])
    return crf


def main() -> None:
    from sklearn_crfsuite import metrics

    rows = load_ner()
    tr, te = template_split(rows)
    crf = train(tr)
    pred = crf.predict([sent_features(r["tokens"]) for r in te])
    labels = [l for l in crf.classes_ if l != "O"]
    f1 = metrics.flat_f1_score([r["labels"] for r in te], pred, average="weighted", labels=labels)
    print(f"CRF token-level weighted F1 on held-out templates: {f1:.4f}  (train={len(tr)}, test={len(te)})")
    final = train(rows)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(final, MODELS_DIR / "ner_crf.joblib")
    save_report("train_ner", {"token_weighted_f1_template_split": round(f1, 4), "train": len(tr), "test": len(te)})
    print(f"Saved -> {MODELS_DIR / 'ner_crf.joblib'}  (entity-level comparison: python -m ml.scripts.evaluate --task ner)")


if __name__ == "__main__":
    main()
