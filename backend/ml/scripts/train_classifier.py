"""Train the complaint CATEGORY classifier (and the PRIORITY classifier with --task priority).

Usage (inside backend/, venv active):
    python -m ml.scripts.train_classifier                 # category model
    python -m ml.scripts.train_classifier --task priority # priority model

Steps: load data -> normalize -> held-out evaluation (random AND template
split) -> refit on all data -> save models/<name>.joblib with metrics.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone

import joblib
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score

from app.ai.classifier import build_pipeline
from ml.scripts.common import MODELS_DIR, add_normalized, data_summary, load_complaints, save_report, split

TASKS = {"category": ("complaint_category", "classifier.joblib"), "priority": ("priority", "priority.joblib")}


def evaluate_split(df, label: str, mode: str) -> dict:
    tr, te = split(df, mode, label)
    model = build_pipeline().fit(tr[["text", "normalized"]], tr[label])
    pred = model.predict(te[["text", "normalized"]])
    labels = sorted(df[label].unique())
    res = {
        "split": mode, "train_rows": len(tr), "test_rows": len(te),
        "accuracy": round(accuracy_score(te[label], pred), 4),
        "macro_f1": round(f1_score(te[label], pred, average="macro"), 4),
        "per_class": classification_report(te[label], pred, output_dict=True, zero_division=0),
        "labels": labels,
        "confusion_matrix": confusion_matrix(te[label], pred, labels=labels).tolist(),
    }
    if label == "priority":
        from sklearn.metrics import recall_score

        res["emergency_recall"] = round(recall_score(te[label], pred, labels=["emergency"], average="macro", zero_division=0), 4)
    by_lang = {}
    for lang in sorted(te["language"].unique()):
        m = te["language"] == lang
        by_lang[lang] = round(f1_score(te[label][m], pred[m.values], average="macro", labels=sorted(set(te[label][m]))), 4)
    res["macro_f1_by_language"] = by_lang
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", choices=list(TASKS), default="category")
    args = ap.parse_args()
    label, filename = TASKS[args.task]

    df = add_normalized(load_complaints())
    print(f"Training {args.task} model on {len(df)} rows ({data_summary(df)['by_source']})")
    evals = [evaluate_split(df, label, "random"), evaluate_split(df, label, "template")]
    for e in evals:
        extra = f", emergency recall={e['emergency_recall']}" if "emergency_recall" in e else ""
        print(f"  [{e['split']:8s} split] accuracy={e['accuracy']} macro-F1={e['macro_f1']}{extra}  by language={e['macro_f1_by_language']}")

    model = build_pipeline().fit(df[["text", "normalized"]], df[label])
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    version = datetime.now(timezone.utc).strftime("v%Y%m%d%H%M")
    joblib.dump({"model": model, "version": version, "task": args.task, "data": data_summary(df), "eval": evals},
                MODELS_DIR / filename)
    path = save_report(f"train_{args.task}", {"task": args.task, "version": version, "data": data_summary(df), "evaluations": evals,
                                              "note": "Trained on synthetic data unless real data is in ml/data/real. "
                                                      "Synthetic scores are optimistic; report real-data results separately."})
    print(f"Saved model -> {MODELS_DIR / filename}\nReport -> {path}")


if __name__ == "__main__":
    main()
