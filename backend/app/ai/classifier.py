"""Complaint category classifier.

Model (v1, trained by ml/scripts/train_classifier.py):
    features = word TF-IDF (1-2 grams) on the NORMALIZED text
             + character TF-IDF (3-5 grams) on the NORMALIZED text (robust to typos)
             + character TF-IDF (3-5 grams) on the ORIGINAL text (keeps Tamil words the
               lexicon does not know yet)
    model    = Logistic Regression (class_weight="balanced")
The ablation in ml/scripts/evaluate.py compares this against simpler variants.

Why this design: the normalized view lets Tamil/Tanglish/English share
vocabulary, while character n-grams on the raw text are robust to spelling
mistakes and words missing from the lexicon. It trains in seconds on a CPU
laptop and is a strong, explainable baseline. A fine-tuned transformer
(MuRIL / IndicBERT, ml/scripts/train_transformer_colab.py) can be compared
against it on Google Colab.

If no trained model exists yet, a keyword baseline is used (and reported
as such in the API response, so nothing is hidden).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.config import get_settings

KEYWORDS = {
    "garbage": ["garbage", "trash", "waste", "dustbin", "bin", "rubbish", "not collected", "garbage truck", "litter"],
    "road_damage": ["pothole", "potholes", "road damaged", "damaged road", "road broken", "crack", "uneven road", "road"],
    "streetlight": ["streetlight", "streetlights", "light", "lights", "lamp", "dark"],
    "water_leakage": ["water leak", "leak", "pipe", "drinking water", "pipeline", "water wasted", "burst"],
    "drainage": ["drainage", "drain", "sewage", "blockage", "blocked", "manhole", "overflow", "stagnant"],
    "fallen_tree": ["tree", "trees", "branch", "fallen tree"],
    "stray_animals": ["dog", "dogs", "stray", "cow", "cows", "cattle", "bite", "monkey", "pig"],
    "public_infrastructure": ["bus shelter", "bench", "footpath", "park", "toilet", "wall", "railing", "signboard"],
}


def keyword_baseline(normalized: str) -> dict:
    low = f" {normalized.lower()} "
    scores = {c: 0.0 for c in KEYWORDS}
    for cat, kws in KEYWORDS.items():
        for kw in kws:
            if f" {kw} " in low:
                scores[cat] += 2.0 if " " in kw else 1.0
    total = sum(scores.values())
    if total == 0:
        return {"category": "other", "confidence": 0.2, "probs": {"other": 1.0}, "method": "keyword_baseline"}
    probs = {c: round(s / total, 4) for c, s in scores.items() if s > 0}
    best = max(probs, key=probs.get)
    return {"category": best, "confidence": round(min(0.9, probs[best]), 4), "probs": probs, "method": "keyword_baseline"}


def build_pipeline():
    """The exact sklearn pipeline used for training (imported by the training script)."""
    from sklearn.compose import ColumnTransformer
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline

    features = ColumnTransformer(
        [
            ("norm_words", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True), "normalized"),
            ("norm_chars", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True), "normalized"),
            ("raw_chars", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3, sublinear_tf=True,
                                          max_features=20000), "text"),
        ]
    )
    return Pipeline([("features", features), ("clf", LogisticRegression(max_iter=2000, C=5.0, class_weight="balanced"))])


@lru_cache
def _load(name: str):
    path = Path(get_settings().models_dir) / name
    if not path.exists():
        return None
    import joblib

    return joblib.load(path)


def model_available() -> bool:
    return _load("classifier.joblib") is not None


def reload_models() -> None:
    _load.cache_clear()


def classify(text: str, normalized: str) -> dict:
    bundle = _load("classifier.joblib")
    if bundle is None:
        return keyword_baseline(normalized)
    import pandas as pd

    model = bundle["model"]
    proba = model.predict_proba(pd.DataFrame({"text": [text], "normalized": [normalized]}))[0]
    classes = list(model.classes_)
    probs = {c: round(float(p), 4) for c, p in zip(classes, proba)}
    best = max(probs, key=probs.get)
    return {
        "category": best,
        "confidence": probs[best],
        "probs": dict(sorted(probs.items(), key=lambda kv: -kv[1])[:4]),
        "method": f"tfidf_logreg@{bundle.get('version', 'v1')}",
    }
