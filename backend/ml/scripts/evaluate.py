"""Evaluation of every text AI component, with baselines and ablations.

Usage:
    python -m ml.scripts.evaluate --task all
    python -m ml.scripts.evaluate --task language|category|priority|ner|duplicates

All evaluations use the TEMPLATE-HELD-OUT split (test templates never seen
in training) unless noted, and reports are written to ml/reports/.
Results on synthetic data are optimistic - repeat on real data (ml/data/real).
"""
from __future__ import annotations

import argparse
import random

import numpy as np
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score

from ml.scripts.common import add_normalized, load_complaints, save_report, split


def eval_language(df) -> dict:
    from app.ai.language import detect_language

    pred = [detect_language(t)["language"] for t in df["complaint_text"]]
    labels = ["en", "tanglish", "ta", "mixed"]
    return {"method": "rules_v1 (script ratio + Tanglish lexicon)", "rows": len(df),
            "accuracy": round(accuracy_score(df["language"], pred), 4),
            "macro_f1": round(f1_score(df["language"], pred, average="macro", labels=labels), 4),
            "labels": labels, "confusion_matrix": confusion_matrix(df["language"], pred, labels=labels).tolist()}


def eval_category(df) -> dict:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline

    from app.ai.classifier import build_pipeline, keyword_baseline

    tr, te = split(df, "template", "complaint_category")
    y = te["complaint_category"]
    out = {"split": "template", "train_rows": len(tr), "test_rows": len(te), "systems": {}}

    kb = [keyword_baseline(n)["category"] for n in te["normalized"]]
    raw_word = make_pipeline(TfidfVectorizer(ngram_range=(1, 2)), LogisticRegression(max_iter=2000, class_weight="balanced"))
    raw_word.fit(tr["text"], tr["complaint_category"])
    norm_only = make_pipeline(TfidfVectorizer(ngram_range=(1, 2)), LogisticRegression(max_iter=2000, class_weight="balanced"))
    norm_only.fit(tr["normalized"], tr["complaint_category"])
    proposed = build_pipeline().fit(tr[["text", "normalized"]], tr["complaint_category"])

    preds = {
        "B0 keyword baseline (normalized text)": kb,
        "B1 TF-IDF words on RAW text (no normalization)": raw_word.predict(te["text"]),
        "B2 TF-IDF words on NORMALIZED text only": norm_only.predict(te["normalized"]),
        "PROPOSED normalized words+chars + raw chars": proposed.predict(te[["text", "normalized"]]),
    }
    for name, p in preds.items():
        p = np.asarray(p)
        out["systems"][name] = {
            "accuracy": round(accuracy_score(y, p), 4),
            "macro_f1": round(f1_score(y, p, average="macro"), 4),
            "macro_f1_by_language": {l: round(f1_score(y[te["language"] == l], p[(te["language"] == l).values], average="macro",
                                                       labels=sorted(set(y[te["language"] == l]))), 4)
                                     for l in sorted(te["language"].unique())},
        }
    return out


def eval_priority(df) -> dict:
    from app.ai.classifier import build_pipeline
    from app.ai.priority import rule_priority

    tr, te = split(df, "template", "priority")
    y = te["priority"].values
    model = build_pipeline().fit(tr[["text", "normalized"]], tr["priority"])
    ml_pred = model.predict(te[["text", "normalized"]])
    ml_conf = model.predict_proba(te[["text", "normalized"]]).max(axis=1)
    order = {"normal": 0, "high": 1, "emergency": 2}
    rules = []
    for t, n in zip(te["text"], te["normalized"]):
        lvl, _ = rule_priority(n, t)
        rules.append(lvl)
    rules = np.array(rules)
    combined = np.array([r if order[r] >= order[m] or conf < 0.6 else m for r, m, conf in zip(rules, ml_pred, ml_conf)])

    def m(p):
        return {"accuracy": round(accuracy_score(y, p), 4), "macro_f1": round(f1_score(y, p, average="macro"), 4),
                "emergency_recall": round(recall_score(y, p, labels=["emergency"], average="macro", zero_division=0), 4),
                "emergency_precision": round(precision_score(y, p, labels=["emergency"], average="macro", zero_division=0), 4)}

    return {"split": "template", "test_rows": len(te),
            "note": "Rules-only ignores duration/community factors (applied at runtime); emergency recall is the key safety metric.",
            "systems": {"rules only": m(rules), "ML only": m(ml_pred), "PROPOSED rules + ML": m(combined)}}


def _entities_from_bio(tokens, labels):
    ents, cur = set(), None
    for i, lab in enumerate(labels + ["O"]):
        if lab.startswith("B-") or lab == "O" or (lab.startswith("I-") and (cur is None or cur[0] != lab[2:])):
            if cur:
                ents.add((cur[0], " ".join(tokens[cur[1]:i])))
            cur = (lab[2:], i) if lab != "O" else None
    return ents


def eval_ner(_df) -> dict:
    from app.ai.ner import rule_spans, sent_features, tokenize_with_offsets
    from ml.scripts.train_ner import load_ner, template_split, train

    rows = load_ner()
    tr, te = template_split(rows)
    crf = train(tr)
    systems = {"rules+gazetteer": [], "CRF": [], "PROPOSED hybrid": []}
    gold_all = []
    for r in te:
        toks = r["tokens"]
        gold = {e for e in _entities_from_bio(toks, r["labels"]) if e[0] != "DURATION"}
        gold_all.append(gold)
        text = r.get("text") or " ".join(toks)
        offs = tokenize_with_offsets(text)
        rule = {(s["label"], " ".join(t for t, a, b in offs if a >= s["start"] and b <= s["end"])) for s in rule_spans(text)}
        crf_e = {e for e in _entities_from_bio(toks, list(crf.predict_single(sent_features(toks)))) if e[0] != "DURATION"}
        have = {l for l, _ in rule}
        hybrid = set(rule) | {e for e in crf_e if e[0] not in have}
        systems["rules+gazetteer"].append(rule)
        systems["CRF"].append(crf_e)
        systems["PROPOSED hybrid"].append(hybrid)
    out = {"split": "template", "test_sentences": len(te), "metric": "entity-level exact match (STREET, LANDMARK, LOCALITY)", "systems": {}}
    for name, preds in systems.items():
        tp = sum(len(p & g) for p, g in zip(preds, gold_all))
        fp = sum(len(p - g) for p, g in zip(preds, gold_all))
        fn = sum(len(g - p) for p, g in zip(preds, gold_all))
        prec = tp / (tp + fp) if tp + fp else 0
        rec = tp / (tp + fn) if tp + fn else 0
        out["systems"][name] = {"precision": round(prec, 4), "recall": round(rec, 4),
                                "f1": round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0.0}
    return out


def eval_duplicates(df, n_pairs: int = 600, seed: int = 7) -> dict:
    """Cross-lingual pair test: does semantic(+geo/time) similarity separate same-issue pairs from others?"""
    from datetime import datetime, timedelta, timezone

    from app.ai.similarity import combined_similarity, embed, embedding_method, haversine_m
    from app.config import get_settings

    rng = random.Random(seed)
    s = get_settings()
    by_cat = {c: g for c, g in df.groupby("complaint_category")}
    cats = [c for c in by_cat if c != "other"]
    pairs = []
    base = datetime(2026, 6, 1, tzinfo=timezone.utc)
    for _ in range(n_pairs):
        c = rng.choice(cats)
        a = by_cat[c].sample(1, random_state=rng.randrange(10**6)).iloc[0]
        kind = rng.choice(["same", "diff_category_nearby", "same_category_far"])
        if kind == "diff_category_nearby":
            b = by_cat[rng.choice([x for x in cats if x != c])].sample(1, random_state=rng.randrange(10**6)).iloc[0]
            dist = rng.uniform(0, 150)
        else:
            b = by_cat[c].sample(1, random_state=rng.randrange(10**6)).iloc[0]
            dist = rng.uniform(0, 120) if kind == "same" else rng.uniform(1500, 5000)
        pairs.append((a["normalized"], b["normalized"], dist, rng.uniform(0, 72), int(kind == "same"), a["language"] != b["language"]))
    va = embed([p[0] for p in pairs])
    vb = embed([p[1] for p in pairs])
    sem = np.clip((va * vb).sum(axis=1), 0, 1)
    y = np.array([p[4] for p in pairs])
    cross = np.array([p[5] for p in pairs])
    comb = np.array([combined_similarity(sv, p[2] if p[2] <= s.group_radius_m else None, p[3], s.group_radius_m, s.group_window_days * 24)
                     if p[2] <= s.group_radius_m else 0.0 for sv, p in zip(sem, pairs)])

    def pr(scores, thr, mask=None):
        mask = np.ones(len(y), bool) if mask is None else mask
        p, t = scores[mask] >= thr, y[mask]
        return {"threshold": float(thr), "pairs": int(mask.sum()), "precision": round(precision_score(t, p, zero_division=0), 4),
                "recall": round(recall_score(t, p, zero_division=0), 4), "f1": round(f1_score(t, p, zero_division=0), 4)}

    sem_thr = max((pr(sem, t) for t in np.arange(0.2, 0.95, 0.05).round(2)), key=lambda r: r["f1"])
    return {"pairs": len(pairs), "cross_language_pairs": int(cross.sum()), "embedding": embedding_method(),
            "semantic_only_best_threshold": sem_thr,
            "semantic_only_cross_language_pairs": pr(sem, sem_thr["threshold"], cross),
            "PROPOSED semantic+geo+time @configured threshold": pr(comb, s.group_similarity_threshold),
            "note": "Positive = same category within 120 m and 72 h. Synthetic pairs; validate on real grouped complaints."}


TASKS = {"language": eval_language, "category": eval_category, "priority": eval_priority, "ner": eval_ner, "duplicates": eval_duplicates}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", choices=["all", *TASKS], default="all")
    args = ap.parse_args()
    df = add_normalized(load_complaints())
    tasks = TASKS if args.task == "all" else {args.task: TASKS[args.task]}
    results = {}
    for name, fn in tasks.items():
        print(f"\n=== {name} ===")
        res = fn(df)
        results[name] = res
        if "systems" in res:
            for sys_name, m in res["systems"].items():
                print(f"  {sys_name:50s} {m}")
        else:
            print({k: v for k, v in res.items() if k not in ("confusion_matrix",)})
    path = save_report(f"evaluation_{args.task}", {"data_rows": len(df), "sources": df["source"].value_counts().to_dict(),
                                                   "results": results})
    print(f"\nReport written to {path}")


if __name__ == "__main__":
    main()
