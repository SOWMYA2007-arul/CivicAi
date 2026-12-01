"""Intelligent priority recommendation = rule-based safety checks + ML classifier.

final priority = max(
    safety rules (config/priority_rules.json, matched on normalized text),
    duration rule (issue open longer than a category threshold -> High),
    community impact (>= N related citizen reports -> High),
    ML classifier prediction (only if its confidence >= 0.6),
)

Rules guarantee that known dangerous situations (exposed wires, open
manholes ...) are never missed by an under-confident model; the ML model
catches phrasings the rules do not list. Every "emergency" result sets
needs_human_review=True - CivicAI never auto-dispatches emergency services.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from app.config import get_settings, load_json_config
from app.constants import Priority


def _has(low: str, phrase: str) -> bool:
    return re.search(r"(?<![a-z])" + re.escape(phrase.lower()) + r"(?![a-z])", low) is not None


def _rule_matches(rule: dict, low: str) -> bool:
    if "all" in rule and not all(_has(low, w) for w in rule["all"]):
        return False
    if "any" in rule and not any(_has(low, w) for w in rule["any"]):
        return False
    if "any_phrase" in rule and not any(_has(low, w) for w in rule["any_phrase"]):
        return False
    return True


def rule_priority(normalized: str, original: str = "") -> tuple[str, list[dict]]:
    cfg = load_json_config("priority_rules.json")
    low = f"{normalized} {original}".lower()
    hits = []
    level = Priority.NORMAL
    for rule in cfg["emergency"]:
        if _rule_matches(rule, low):
            hits.append({"id": rule["id"], "level": Priority.EMERGENCY, "reason": rule["reason"]})
            level = Priority.EMERGENCY
    for rule in cfg["high"]:
        if _rule_matches(rule, low):
            hits.append({"id": rule["id"], "level": Priority.HIGH, "reason": rule["reason"]})
            if level == Priority.NORMAL:
                level = Priority.HIGH
    return level, hits


@lru_cache
def _load_model():
    path = Path(get_settings().models_dir) / "priority.joblib"
    if not path.exists():
        return None
    import joblib

    return joblib.load(path)


def model_available() -> bool:
    return _load_model() is not None


def reload_model() -> None:
    _load_model.cache_clear()


def ml_priority(text: str, normalized: str) -> dict | None:
    bundle = _load_model()
    if bundle is None:
        return None
    import pandas as pd

    model = bundle["model"]
    proba = model.predict_proba(pd.DataFrame({"text": [text], "normalized": [normalized]}))[0]
    probs = {c: round(float(p), 4) for c, p in zip(model.classes_, proba)}
    best = max(probs, key=probs.get)
    return {"prediction": best, "confidence": probs[best], "probs": probs, "version": bundle.get("version", "v1")}


def _max(a: str, b: str) -> str:
    return a if Priority.ORDER[a] >= Priority.ORDER[b] else b


def assess_priority(text: str, normalized: str, category: str | None, duration_days: float | None,
                    related_reports: int = 1, use_ml: bool = True) -> dict:
    cfg = load_json_config("priority_rules.json")
    level, hits = rule_priority(normalized, text)
    reasons = [h["reason"] for h in hits]

    thresholds = cfg["duration_high_days"]
    limit = thresholds.get(category or "", thresholds["default"])
    if duration_days is not None and duration_days >= limit:
        level = _max(level, Priority.HIGH)
        reasons.append(f"Issue reported as ongoing for about {duration_days:g} days (threshold {limit} days)")

    if related_reports >= cfg["group_size_high"]:
        level = _max(level, Priority.HIGH)
        reasons.append(f"{related_reports} related citizen reports (community impact)")

    ml = ml_priority(text, normalized) if use_ml else None
    if ml and ml["confidence"] >= 0.6:
        if Priority.ORDER[ml["prediction"]] > Priority.ORDER[level]:
            reasons.append(f"ML model suggests {ml['prediction']} (confidence {ml['confidence']:.2f})")
        level = _max(level, ml["prediction"])

    return {
        "priority": level,
        "reasons": reasons,
        "rule_hits": hits,
        "ml": ml,
        "needs_human_review": level == Priority.EMERGENCY,
        "method": "rules+ml" if ml else "rules_only",
    }
