"""Language identification for Tamil / English / Tanglish / code-mixed text.

Why not just fastText (lid.176)? fastText labels romanised Tamil (Tanglish)
as English or random languages because it was trained on native scripts.
Tanglish detection needs knowledge of Tamil words written in Latin script,
so we use a transparent, evaluable scoring method:

* Tamil-script character ratio  -> Tamil / code-mixed
* Fraction of Latin tokens that are Tanglish lexicon words (exact or
  phonetic match, excluding common English words) -> Tanglish vs English

Labels: "ta" (Tamil script), "en" (English), "tanglish" (Tamil written in
Latin script, possibly with English words), "mixed" (Tamil script + English
words in Latin script).

Evaluate with: python -m ml.scripts.evaluate --task language
"""
from __future__ import annotations

import re

from app.ai.normalizer import ENGLISH_COMMON, TAMIL_RE, get_lexicon, phonetic_key

LATIN_WORD_RE = re.compile(r"[A-Za-z]+")
TAMIL_WORD_RE = re.compile(r"[\u0B80-\u0BFF]+")

# Very frequent Tanglish function words (strong signal even in short text)
TANGLISH_MARKERS = {
    "la", "le", "ah", "illa", "irukku", "iruku", "enga", "unga", "romba", "naala", "aagala", "aaguthu",
    "aagudhu", "kitta", "pakkathula", "edukala", "edukkala", "pannunga", "eriyala", "thanni", "kuppai",
    "pallam", "nu", "dhan", "than", "inga", "anga", "rendu", "moonu", "naal", "vaaram", "nethu", "sakkadai",
}


def detect_language(text: str) -> dict:
    text = text or ""
    tamil_words = TAMIL_WORD_RE.findall(text)
    latin_words = [w.lower() for w in LATIN_WORD_RE.findall(text)]
    n_total = len(tamil_words) + len(latin_words)
    if n_total == 0:
        return {"language": "unknown", "scores": {}, "method": "rules_v1"}

    lex = get_lexicon()
    tanglish_hits = 0
    for w in latin_words:
        if w in TANGLISH_MARKERS:
            tanglish_hits += 1
        elif w not in ENGLISH_COMMON and len(w) > 2 and (w in lex.latin or phonetic_key(w) in lex.phonetic):
            tanglish_hits += 1

    tamil_ratio = len(tamil_words) / n_total
    tanglish_ratio = tanglish_hits / max(1, len(latin_words))
    english_ratio = 1.0 - tanglish_ratio if latin_words else 0.0

    if tamil_ratio >= 0.85:
        lang = "ta"
    elif tamil_ratio > 0:
        lang = "mixed"
    elif tanglish_hits >= 2 or tanglish_ratio >= 0.2:
        lang = "tanglish"
    elif tanglish_hits == 1 and len(latin_words) <= 4:
        lang = "tanglish"
    else:
        lang = "en"

    return {
        "language": lang,
        "scores": {
            "tamil_script_ratio": round(tamil_ratio, 3),
            "tanglish_token_ratio": round(tanglish_ratio, 3),
            "english_token_ratio": round(english_ratio, 3),
        },
        "method": "rules_v1",
    }


def reply_language(lang: str) -> str:
    """Language the assistant should reply in."""
    return {"ta": "ta", "mixed": "ta", "tanglish": "tanglish"}.get(lang, "en")


_ = TAMIL_RE  # re-exported for convenience
