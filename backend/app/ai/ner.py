"""Complaint information extraction (Named Entity Recognition).

Entities: STREET, LANDMARK, LOCALITY, DURATION (+ count / safety indicators).

Hybrid design (each part is evaluated separately in ml/scripts/evaluate.py):
1. Rule + gazetteer extractor  - high precision, works with zero training data,
   understands English, Tanglish ("Saravana Stores kitta") and Tamil
   ("பேருந்து நிலையம் அருகில்") patterns.
2. CRF sequence tagger (sklearn-crfsuite) trained on BIO-annotated data
   (ml/scripts/train_ner.py) - learns patterns the rules miss. Used only if a
   trained model exists in models/ner_crf.joblib.
3. Merge: rule entities win; the CRF fills slots the rules left empty.

Important: STREET/LANDMARK text is always copied from the citizen's ORIGINAL
words - the system never invents a location.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from app.ai.normalizer import TAMIL_RE, get_lexicon
from app.config import get_settings, load_json_config

TOKEN_OFFSET_RE = re.compile(
    r"(?:St|Dr|Mt|Rd|No|Opp)\.|(?:[A-Za-z]\.){2,}|[\u0B80-\u0BFF]+(?:\.[\u0B80-\u0BFF]+)*|[A-Za-z0-9](?:[A-Za-z0-9'&-]|\.(?=[A-Za-z0-9]))*|[^\sA-Za-z0-9\u0B80-\u0BFF]"
)

STREET_SUFFIXES = {"street", "st", "road", "rd", "salai", "avenue", "lane", "theru", "veedhi", "cross"}
AREA_SUFFIXES = {"nagar", "colony", "layout", "extension", "puram", "pettai", "kuppam"}
TAMIL_STREET_STEMS = ("தெரு", "சாலை", "வீதி")
TAMIL_NEAR_STEMS = ("அருகில்", "அருகே", "பக்கத்தில்", "எதிரில்", "எதிரே", "முன்பு", "பின்புறம்")
TAMIL_PRONOUNS = {"எங்கள்", "எங்க", "இந்த", "அந்த", "எனது", "என்", "நம்ம"}

LATIN_NEAR_BEFORE = {"near", "opposite", "beside", "behind", "next", "facing", "nearby"}  # "near X"
LATIN_NEAR_AFTER = {"kitta", "kita", "pakkathula", "pakkathil", "pakkam", "opposite", "munnadi", "pinnadi", "near"}

FUNCTION_WORDS = set(
    """a an the is are was were be been has have had do does did not no and or but of in on at to for from by with
    our my your their this that these those there here it its very since la le ah nu um dhan than ku enga unga
    engal naanga neenga inga anga romba illa irukku iruku please pls sir madam also still again past last for
    near kitta pakkathula opposite behind beside next facing front in-front side corner area street road lane
    """.split()
)
ISSUE_WORDS = set(
    """garbage kuppai waste trash light lights streetlight streetlights water thanni leak leaking leakage pipe
    pothole potholes pallam damage damaged broken drain drainage sewage sakkadai tree maram fallen dog dogs naai
    cow cows maadu working collected days day naala week weeks month months wire pole current electricity
    overflowing blocked blockage problem issue complaint flowing stagnant smell mosquito
    """.split()
)
GENERIC_STREET_WORDS = {"whole", "entire", "full", "main", "this", "that", "same", "big", "small", "every", "all", "our",
                        "my", "the", "a", "next", "nearby", "cross", "one", "each"}
TA_LANDMARK_OK = {"school", "hospital", "park", "bus shelter", "house"}
GENERIC_LANDMARKS = {"school", "temple", "church", "mosque", "shop", "house", "home", "hospital", "park", "signal",
                     "junction", "market", "bus stop", "busstop", "office", "bank", "kovil", "veedu", "kadai"}

NUM_WORDS = {
    "one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "couple": 2, "few": None, "several": None, "many": None,
}
UNIT_DAYS = {"day": 1, "days": 1, "week": 7, "weeks": 7, "month": 30, "months": 30, "hour": 1 / 24, "hours": 1 / 24}


def tokenize_with_offsets(text: str) -> list[tuple[str, int, int]]:
    return [(m.group(0), m.start(), m.end()) for m in TOKEN_OFFSET_RE.finditer(text)]


def _is_boundary(word: str) -> bool:
    lw = word.lower().strip(".,")
    if not lw or not re.match(r"[a-z0-9]", lw):
        return True
    return lw in FUNCTION_WORDS or lw in ISSUE_WORDS or lw in get_lexicon().latin


def _span(label: str, text: str, start: int, end: int, source: str) -> dict:
    return {"label": label, "text": text[start:end], "start": start, "end": end, "source": source}


# ------------------------------------------------------------------ rule extractor


def _gazetteer_localities(text: str) -> list[dict]:
    city = load_json_config("city.json")
    low = text.lower()
    found = []
    for loc in city["localities"]:
        for alias in [loc["name"].lower(), *[a.lower() for a in loc["aliases"]]]:
            if TAMIL_RE.search(alias):
                idx = text.find(alias)
            else:
                m = re.search(r"(?<![a-z])" + re.escape(alias) + r"(?![a-z])", low)
                idx = m.start() if m else -1
            if idx >= 0:
                found.append({**_span("LOCALITY", text, idx, idx + len(alias), "gazetteer"),
                              "canonical": loc["name"], "lat": loc["lat"], "lng": loc["lng"]})
                break
    return found


def _tamil_lexicon_word(tok: str) -> str | None:
    """Return the lexicon meaning if the token is (mostly) a known Tamil word."""
    for stem, meaning in get_lexicon().tamil.items():
        if tok.startswith(stem) and len(stem) >= 0.7 * len(tok):
            return meaning
    return None


def _longest_tamil_meaning(tok: str) -> str | None:
    lex = get_lexicon()
    for stem in lex.tamil_stems_sorted:
        if tok.startswith(stem):
            return lex.tamil[stem]
    return None


def _rule_streets(text: str, toks: list[tuple[str, int, int]], blocked: list[tuple[int, int]]) -> list[dict]:
    spans = []

    def in_blocked(pos: int) -> bool:
        return any(a <= pos < b for a, b in blocked)

    for i, (tok, s, e) in enumerate(toks):
        low = tok.lower().strip(".")
        # Latin: "<Name ...> street/road/salai"
        if low in STREET_SUFFIXES or low in AREA_SUFFIXES:
            if in_blocked(s):
                continue
            j = i - 1
            name_start = None
            name_words = []
            while j >= 0 and i - j <= 3:
                w = toks[j][0]
                if (_is_boundary(w) and not re.match(r"\d", w)) or in_blocked(toks[j][1]):
                    break
                name_start = toks[j][1]
                name_words.append(w.lower())
                j -= 1
            if name_start is None or all(w in GENERIC_STREET_WORDS for w in name_words):
                continue  # "enga street la" / "whole street" -> no street NAME given
            end = e
            # include "main road" / "cross street" second word
            if i + 1 < len(toks) and toks[i + 1][0].lower() in {"road", "street"} and low in {"main", "cross"}:
                end = toks[i + 1][2]
            label = "LOCALITY" if low in AREA_SUFFIXES else "STREET"
            spans.append(_span(label, text, name_start, end, "rules"))
        # Tamil: "<Name> தெருவில்"
        elif TAMIL_RE.search(tok) and tok.startswith(TAMIL_STREET_STEMS) and i > 0 \
                and _longest_tamil_meaning(tok) in ("street", "road", None):
            prev = toks[i - 1][0]
            if TAMIL_RE.search(prev) and prev not in TAMIL_PRONOUNS and not _tamil_lexicon_word(prev) \
                    and not in_blocked(toks[i - 1][1]):
                stem = next(st for st in TAMIL_STREET_STEMS if tok.startswith(st))
                spans.append(_span("STREET", text, toks[i - 1][1], s + len(stem), "rules"))
    return spans


def _rule_landmarks(text: str, toks: list[tuple[str, int, int]]) -> list[dict]:
    spans = []
    n = len(toks)
    for i, (tok, s, e) in enumerate(toks):
        low = tok.lower()
        # "near X", "opposite (to) X", "next to X", "in front of X"
        if low in LATIN_NEAR_BEFORE:
            j = i + 1
            if j < n and toks[j][0].lower() in {"a", "an", "some"}:
                continue  # "near a school" is not a specific landmark
            while j < n and toks[j][0].lower() in {"to", "the", "of", "our"}:
                j += 1
            start, end, k = None, None, j
            while k < n and k - j < 4:
                w = toks[k][0]
                if _is_boundary(w) and w.lower() not in GENERIC_LANDMARKS:
                    break
                start = start if start is not None else toks[k][1]
                end = toks[k][2]
                k += 1
            if start is not None:
                spans.append(_span("LANDMARK", text, start, end, "rules"))
        # Tanglish postposition: "Saravana Stores kitta", "school pakkathula"
        followed_by_boundary = i + 1 >= n or (
            _is_boundary(toks[i + 1][0]) and toks[i + 1][0].lower() not in GENERIC_LANDMARKS
        )
        is_postposition = (low in LATIN_NEAR_AFTER and low not in LATIN_NEAR_BEFORE) or (
            low in LATIN_NEAR_BEFORE and followed_by_boundary
        )
        if is_postposition and i > 0:
            j = i - 1
            start = None
            while j >= 0 and i - j <= 3:
                w = toks[j][0]
                if _is_boundary(w) and w.lower() not in GENERIC_LANDMARKS:
                    break
                start = toks[j][1]
                j -= 1
            if start is not None:
                spans.append(_span("LANDMARK", text, start, toks[i - 1][2], "rules"))
        # Tamil: "பேருந்து நிலையம் அருகில்"
        if TAMIL_RE.search(tok) and tok.startswith(TAMIL_NEAR_STEMS) and i > 0:
            j = i - 1
            start = None
            while j >= 0 and i - j <= 3:
                w = toks[j][0]
                if not TAMIL_RE.search(w) and not re.match(r"[A-Za-z]", w):
                    break
                meaning = _tamil_lexicon_word(w) if TAMIL_RE.search(w) else None
                if w in TAMIL_PRONOUNS or (meaning and meaning not in TA_LANDMARK_OK):
                    break
                start = toks[j][1]
                j -= 1
            if start is not None:
                spans.append(_span("LANDMARK", text, start, toks[i - 1][2], "rules"))
    return spans


def parse_duration(normalized: str) -> dict | None:
    """Parse duration from NORMALIZED text (works for all three languages)."""
    low = normalized.lower()
    m = re.search(r"\b(\d+|one|a|an|two|three|four|five|six|seven|eight|nine|ten|couple|few|several|many)\s+(?:of\s+)?(days?|weeks?|months?|hours?)\b", low)
    if m:
        num_raw, unit = m.group(1), m.group(2)
        value = int(num_raw) if num_raw.isdigit() else NUM_WORDS.get(num_raw)
        days = round(value * UNIT_DAYS[unit], 2) if value is not None else None
        if value is None:
            text = f"several {unit if unit.endswith('s') else unit + 's'}"
        else:
            unit_txt = unit.rstrip("s") + ("s" if value != 1 else "")
            text = f"{value} {unit_txt}" if num_raw.isdigit() else f"{num_raw if num_raw not in ('a', 'an') else 'one'} {unit_txt}"
        return {"text": text, "value": value, "unit": unit.rstrip("s"), "days": days}
    m = re.search(r"\b(days|weeks|months)\b", low)  # "romba naala" -> "very days"
    if m:
        return {"text": f"several {m.group(1)}", "value": None, "unit": m.group(1)[:-1], "days": None}
    m = re.search(r"\b(week|month)\b", low)  # "vaarama" alone -> one week
    if m:
        return {"text": f"one {m.group(1)}", "value": 1, "unit": m.group(1), "days": UNIT_DAYS[m.group(1)]}
    if "yesterday" in low:
        return {"text": "since yesterday", "value": 1, "unit": "day", "days": 1}
    if "morning" in low or "today" in low:
        return {"text": "since today", "value": None, "unit": "hour", "days": 0.5}
    return None


def _dedupe(spans: list[dict]) -> list[dict]:
    spans = sorted(spans, key=lambda x: (x["start"], -(x["end"] - x["start"])))
    out: list[dict] = []
    for sp in spans:
        if any(not (sp["end"] <= o["start"] or sp["start"] >= o["end"]) for o in out):
            continue
        out.append(sp)
    return out


def rule_spans(text: str) -> list[dict]:
    toks = tokenize_with_offsets(text)
    localities = _gazetteer_localities(text)
    blocked = [(sp["start"], sp["end"]) for sp in localities]
    spans = localities + _rule_streets(text, toks, blocked) + _rule_landmarks(text, toks)
    return _dedupe(spans)


# ------------------------------------------------------------------ CRF tagger


def token_features(tokens: list[str], i: int) -> dict:
    lex = get_lexicon()
    w = tokens[i]
    lw = w.lower()
    f = {
        "bias": 1.0,
        "lower": lw,
        "suf3": lw[-3:],
        "pre3": lw[:3],
        "is_title": w[:1].isupper(),
        "is_digit": w.isdigit(),
        "is_tamil": bool(TAMIL_RE.search(w)),
        "is_punct": not re.match(r"[\w\u0B80-\u0BFF]", w),
        "is_function": lw in FUNCTION_WORDS,
        "is_issue": lw in ISSUE_WORDS,
        "in_lexicon": lw in lex.latin,
        "street_suffix": lw in STREET_SUFFIXES or w.startswith(TAMIL_STREET_STEMS),
        "near_word": lw in LATIN_NEAR_BEFORE or lw in LATIN_NEAR_AFTER or w.startswith(TAMIL_NEAR_STEMS),
    }
    for off in (-2, -1, 1, 2):
        j = i + off
        if 0 <= j < len(tokens):
            o = tokens[j].lower()
            f[f"{off}:lower"] = o
            f[f"{off}:street_suffix"] = o in STREET_SUFFIXES or tokens[j].startswith(TAMIL_STREET_STEMS)
            f[f"{off}:near_word"] = o in LATIN_NEAR_BEFORE or o in LATIN_NEAR_AFTER or tokens[j].startswith(TAMIL_NEAR_STEMS)
            f[f"{off}:is_title"] = tokens[j][:1].isupper()
        else:
            f[f"{off}:pad"] = True
    return f


def sent_features(tokens: list[str]) -> list[dict]:
    return [token_features(tokens, i) for i in range(len(tokens))]


@lru_cache
def _load_crf():
    path = Path(get_settings().models_dir) / "ner_crf.joblib"
    if not path.exists():
        return None
    try:
        import joblib

        return joblib.load(path)
    except Exception:  # pragma: no cover - corrupt model / missing lib
        return None


def crf_available() -> bool:
    return _load_crf() is not None


def crf_spans(text: str) -> list[dict]:
    crf = _load_crf()
    if crf is None:
        return []
    toks = tokenize_with_offsets(text)
    if not toks:
        return []
    labels = crf.predict_single(sent_features([t[0] for t in toks]))
    spans, cur = [], None
    for (tok, s, e), lab in zip(toks, labels):
        if lab.startswith("B-") or (lab.startswith("I-") and (cur is None or cur["label"] != lab[2:])):
            if cur:
                spans.append(cur)
            cur = {"label": lab[2:], "start": s, "end": e}
        elif lab.startswith("I-") and cur:
            cur["end"] = e
        else:
            if cur:
                spans.append(cur)
            cur = None
    if cur:
        spans.append(cur)
    return [_span(sp["label"], text, sp["start"], sp["end"], "crf") for sp in spans]


# ------------------------------------------------------------------ public API


def extract_entities(text: str, normalized: str, use_crf: bool = True) -> dict:
    rules = rule_spans(text)
    spans = list(rules)
    if use_crf:
        have = {s["label"] for s in rules}
        for sp in crf_spans(text):
            if sp["label"] in {"STREET", "LANDMARK", "LOCALITY"} and sp["label"] not in have:
                spans.append(sp)
        spans = _dedupe(spans)

    def first(label: str) -> dict | None:
        for sp in spans:
            if sp["label"] == label:
                return sp
        return None

    street = first("STREET")
    landmark = first("LANDMARK")
    locality = next((s for s in spans if s["label"] == "LOCALITY" and s.get("canonical")), None) or first("LOCALITY")
    duration = parse_duration(normalized)

    low = normalized.lower()
    count_indicator = None
    m = re.search(r"\b(\d+|two|three|four|five|many|multiple|all)\s+(streetlights?|lights?|poles?|potholes?|trees?|dogs?|cows?)\b", low)
    if m:
        count_indicator = m.group(0)
    elif re.search(r"\b(entire|whole|full) (street|area|road)\b", low):
        count_indicator = re.search(r"\b(entire|whole|full) (street|area|road)\b", low).group(0)

    landmark_generic = bool(landmark and landmark["text"].lower().strip() in GENERIC_LANDMARKS)
    return {
        "street": {"text": street["text"].strip(), "source": street["source"]} if street else None,
        "landmark": {"text": landmark["text"].strip(), "source": landmark["source"], "generic": landmark_generic}
        if landmark else None,
        "locality": {
            "text": locality.get("canonical", locality["text"]).strip(),
            "source": locality["source"],
            "lat": locality.get("lat"),
            "lng": locality.get("lng"),
        } if locality else None,
        "duration": duration,
        "count_indicator": count_indicator,
        "spans": spans,
        "crf_used": use_crf and crf_available(),
    }
