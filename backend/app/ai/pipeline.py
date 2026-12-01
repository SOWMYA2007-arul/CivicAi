"""Text understanding pipeline: language -> normalization -> classification -> NER -> priority."""
from __future__ import annotations

from app.ai import classifier, ner, priority
from app.ai.language import detect_language
from app.ai.normalizer import normalize


def analyze_text(text: str, related_reports: int = 1, use_ml: bool = True) -> dict:
    lang = detect_language(text)
    norm = normalize(text)
    cls = classifier.classify(text, norm.text) if use_ml else classifier.keyword_baseline(norm.text)
    ents = ner.extract_entities(text, norm.text, use_crf=use_ml)
    duration_days = (ents.get("duration") or {}).get("days")
    prio = priority.assess_priority(text, norm.text, cls["category"], duration_days, related_reports, use_ml=use_ml)
    return {
        "language": lang,
        "normalized": norm.to_dict(),
        "classification": cls,
        "entities": ents,
        "priority": prio,
    }
