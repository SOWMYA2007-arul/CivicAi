"""Tanglish / Tamil / code-mixed text normalizer.

Goal: map very different surface forms of the same complaint to ONE canonical
(English-like) representation so that downstream models see the same signal:

    "Enga street la rendu naala garbage edukala"      (Tanglish)
    "எங்கள் தெருவில் இரண்டு நாட்களாக குப்பை எடுக்கவில்லை"  (Tamil)
    "Garbage has not been collected in our street for two days" (English)
        -> "our street two days garbage not collected" (approximately)

Techniques
----------
1. Unicode + case cleanup, repeated-character squashing ("romba" == "rombaaaa").
2. Multiword lexicon replacement ("work aagala" -> "not working").
3. Exact Tanglish lexicon lookup.
4. Phonetic-key lookup for spelling variants. Tanglish has no standard
   spelling (thanni / tanni / thani), so we compare a phonetic key that
   collapses th/t, dh/d, zh/l, doubled letters and long vowels.
5. Fuzzy fallback (difflib ratio >= 0.86) for typos.
6. English concept synonyms (trash/rubbish -> garbage, cattle -> cows).
7. Tamil-script stems matched by LONGEST PREFIX (handles agglutinative
   suffixes: தெருவில் -> தெரு -> "street").
8. Grammatical particles (la, ah, nu ...) are dropped.

English words pass through unchanged. The lexicon lives in
config/lexicon.json so it can be extended without code changes.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

from app.config import load_json_config

TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")
TOKEN_RE = re.compile(r"[\u0B80-\u0BFF]+|[A-Za-z][A-Za-z_]*(?:'[A-Za-z]+)?|\d+(?:\.\d+)?")


def phonetic_key(word: str) -> str:
    """A coarse phonetic key for Tanglish spelling variants."""
    w = word.lower()
    for a, b in (("zh", "l"), ("th", "t"), ("dh", "d"), ("sh", "s"), ("ch", "c"), ("ph", "f"),
                 ("bh", "b"), ("kh", "k"), ("gh", "g"), ("ee", "i"), ("oo", "u"), ("aa", "a"),
                 ("w", "v"), ("y", "i"), ("q", "k")):
        w = w.replace(a, b)
    w = re.sub(r"(.)\1+", r"\1", w)  # collapse doubled letters
    w = w.replace("g", "k").replace("d", "t").replace("b", "p")  # voiced/unvoiced merge
    w = re.sub(r"[aeiou]+$", "a", w)  # final vowel variation (naala/nala/naale)
    return w


@dataclass
class Lexicon:
    latin: dict[str, str]
    tamil: dict[str, str]
    multi_latin: dict[str, str]
    drop: set[str]
    english: dict[str, str] = field(default_factory=dict)
    phonetic: dict[str, str] = field(default_factory=dict)
    tamil_stems_sorted: list[str] = field(default_factory=list)


@lru_cache
def get_lexicon() -> Lexicon:
    raw = load_json_config("lexicon.json")
    latin = {k.lower(): v for k, v in raw["latin"].items() if " " not in k}
    multi = {k.lower(): v for k, v in raw["multiword_latin"].items()}
    multi.update({k.lower(): v for k, v in raw["latin"].items() if " " in k})
    lex = Lexicon(latin=latin, tamil=raw["tamil"], multi_latin=multi, drop=set(raw["drop"]),
                  english={k.lower(): v for k, v in raw.get("english_synonyms", {}).items()})
    for k, v in latin.items():
        lex.phonetic.setdefault(phonetic_key(k), v)
    lex.tamil_stems_sorted = sorted(lex.tamil.keys(), key=len, reverse=True)
    return lex


# Common English words must never be "corrected" into Tanglish lexicon entries.
ENGLISH_COMMON = set(
    """a an the is are was were be been being has have had do does did not no yes and or but of in on at to for
    from by with near our my your their this that these those there here it its very since days day week weeks
    month months year hours hour two three four five one ten many all some street road light lights water garbage
    pothole potholes drain drainage leak leaking leakage broken not working collected please fix tree fallen dog dogs
    cow cows wire wires pole poles school hospital big small open main lane area colony nagar opposite behind front
    for past since last still again also bus stop shelter park bench footpath sewage overflowing blocked blockage
    electric electricity current shock danger dangerous accident children kids people house houses smell mosquito
    stray animal animals damaged damage pipe burst flooding flood stagnant cleaned clean full corner side
    """.split()
)


@dataclass
class NormalizationResult:
    text: str
    tokens: list[str]
    replacements: list[dict]  # [{"from": "edukala", "to": "not collected", "how": "exact"}]

    def to_dict(self) -> dict:
        return {"text": self.text, "replacements": self.replacements}


def basic_clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    text = text.replace("‌", "").replace("‍", "")
    text = re.sub(r"([A-Za-z])\1{2,}", r"\1\1", text)  # "rombaaaa" -> "rombaa"
    return re.sub(r"\s+", " ", text).strip()


def _match_tamil(token: str, lex: Lexicon) -> str | None:
    for stem in lex.tamil_stems_sorted:
        if token.startswith(stem):
            return lex.tamil[stem]
    if token.endswith("வில்லை") or token.endswith("இல்லை"):
        return "not"
    return None


def _match_latin(token: str, lex: Lexicon) -> tuple[str | None, str]:
    low = token.lower()
    if low in lex.drop:
        return "", "drop"
    if low in lex.latin:
        return lex.latin[low], "exact"
    if low in lex.english:
        return lex.english[low], "synonym"
    if low in ENGLISH_COMMON or len(low) <= 2:
        return None, "english"
    key = phonetic_key(low)
    if key in lex.phonetic:
        return lex.phonetic[key], "phonetic"
    if len(low) >= 5:
        close = difflib.get_close_matches(low, lex.latin.keys(), n=1, cutoff=0.86)
        if close and close[0][0] == low[0]:  # typos rarely change the first letter
            return lex.latin[close[0]], "fuzzy"
    return None, "unknown"


def normalize(text: str) -> NormalizationResult:
    lex = get_lexicon()
    cleaned = basic_clean(text)
    low = cleaned.lower()
    replacements: list[dict] = []

    # 1) multiword replacements on Latin text (word-boundary safe)
    for phrase in sorted(lex.multi_latin, key=len, reverse=True):
        pattern = r"(?<![A-Za-z])" + re.escape(phrase) + r"(?![A-Za-z])"
        if re.search(pattern, low):
            target = lex.multi_latin[phrase]
            low = re.sub(pattern, f" {target.replace(' ', '_')} ", low)
            replacements.append({"from": phrase, "to": target, "how": "multiword"})

    out: list[str] = []
    for tok in TOKEN_RE.findall(low):
        if "_" in tok:
            out.append(tok.replace("_", " "))
            continue
        if TAMIL_RE.search(tok):
            mapped = _match_tamil(tok, lex)
            if mapped is not None:
                out.append(mapped)
                replacements.append({"from": tok, "to": mapped, "how": "tamil_stem"})
            # unknown Tamil words are dropped from the canonical text (kept in original_text)
            continue
        if tok.isdigit():
            out.append(tok)
            continue
        mapped, how = _match_latin(tok, lex)
        if mapped is None:
            out.append(tok)
        elif mapped == "":
            continue
        else:
            out.append(mapped)
            if mapped != tok:
                replacements.append({"from": tok, "to": mapped, "how": how})

    norm = " ".join(t for t in out if t)
    norm = re.sub(r"\s+", " ", norm).strip()
    return NormalizationResult(text=norm, tokens=norm.split(), replacements=replacements)
