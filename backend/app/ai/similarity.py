"""Community-level complaint intelligence: semantic + geographic + temporal similarity.

combined_similarity = 0.6 * semantic + 0.3 * geographic + 0.1 * temporal
with HARD constraints: same category, distance <= radius, time gap <= window.

Semantic similarity uses multilingual sentence embeddings
(paraphrase-multilingual-MiniLM-L12-v2) computed on the NORMALIZED text when
sentence-transformers is installed. Without it, a character n-gram hashing
vectorizer is used (no training needed) - the active method is reported by
/api/system/ai-status.

Two modes:
* online  - when a complaint is submitted, link it to the best matching
            existing group (or start one with the best matching complaint).
* batch   - admin "re-cluster": DBSCAN on a precomputed distance matrix
            (1 - combined similarity) over recent complaints.
Individual complaints are NEVER merged or deleted - only linked.
"""
from __future__ import annotations

import logging
import math
from functools import lru_cache

import numpy as np

from app.config import get_settings

log = logging.getLogger(__name__)
W_SEM, W_GEO, W_TIME = 0.6, 0.3, 0.1


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


@lru_cache
def _st_model():
    s = get_settings()
    if not s.use_transformer_embeddings:
        return None
    try:
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(s.embedding_model)
    except Exception as exc:  # not installed / no internet for first download
        log.warning("Sentence-transformers unavailable (%s); using char n-gram hashing embeddings", exc)
        return None


@lru_cache
def _hasher():
    from sklearn.feature_extraction.text import HashingVectorizer

    return HashingVectorizer(analyzer="char_wb", ngram_range=(2, 4), n_features=2**16, alternate_sign=False, norm="l2")


def embedding_method() -> str:
    return f"sentence-transformers:{get_settings().embedding_model}" if _st_model() is not None else "char-ngram-hashing"


def embed(texts: list[str]) -> np.ndarray:
    model = _st_model()
    if model is not None:
        return np.asarray(model.encode(texts, normalize_embeddings=True, show_progress_bar=False))
    return _hasher().transform(texts).toarray()


def semantic_similarity(a: str, b: str) -> float:
    v = embed([a, b])
    return float(np.clip(np.dot(v[0], v[1]), 0.0, 1.0))


def combined_similarity(sem: float, dist_m: float | None, hours_apart: float, radius_m: float, window_h: float) -> float:
    geo = 0.5 if dist_m is None else max(0.0, 1.0 - dist_m / radius_m)
    temporal = max(0.0, 1.0 - hours_apart / window_h)
    return W_SEM * sem + W_GEO * geo + W_TIME * temporal


def find_best_match(new: dict, candidates: list[dict]) -> dict | None:
    """new/candidates: {"id","text","category","lat","lng","locality","created_at"}.

    Returns {"id","score","semantic","distance_m"} for the best candidate above threshold."""
    s = get_settings()
    if not candidates:
        return None
    radius, window_h = s.group_radius_m, s.group_window_days * 24
    vecs = embed([new["text"]] + [c["text"] for c in candidates])
    best = None
    for c, v in zip(candidates, vecs[1:]):
        if c["category"] != new["category"]:
            continue
        hours = abs((new["created_at"] - c["created_at"]).total_seconds()) / 3600
        if hours > window_h:
            continue
        dist = None
        if None not in (new.get("lat"), new.get("lng"), c.get("lat"), c.get("lng")):
            dist = haversine_m(new["lat"], new["lng"], c["lat"], c["lng"])
            if dist > radius:
                continue
        elif not (new.get("locality") and new.get("locality") == c.get("locality")):
            continue  # without coordinates we require the same named locality
        sem = float(np.clip(np.dot(vecs[0], v), 0.0, 1.0))
        score = combined_similarity(sem, dist, hours, radius, window_h)
        if score >= s.group_similarity_threshold and (best is None or score > best["score"]):
            best = {"id": c["id"], "score": round(score, 4), "semantic": round(sem, 4),
                    "distance_m": None if dist is None else round(dist, 1)}
    return best


def dbscan_groups(items: list[dict], eps: float | None = None, min_samples: int = 2) -> list[list[int]]:
    """Batch clustering. Returns lists of item ids (only clusters, noise excluded)."""
    from sklearn.cluster import DBSCAN

    s = get_settings()
    if len(items) < min_samples:
        return []
    radius, window_h = s.group_radius_m, s.group_window_days * 24
    eps = eps if eps is not None else 1.0 - s.group_similarity_threshold
    vecs = embed([i["text"] for i in items])
    sem = np.clip(vecs @ vecs.T, 0.0, 1.0)
    n = len(items)
    dist = np.ones((n, n))
    for i in range(n):
        dist[i, i] = 0.0
        for j in range(i + 1, n):
            a, b = items[i], items[j]
            if a["category"] != b["category"]:
                continue
            hours = abs((a["created_at"] - b["created_at"]).total_seconds()) / 3600
            if hours > window_h:
                continue
            d = None
            if None not in (a.get("lat"), a.get("lng"), b.get("lat"), b.get("lng")):
                d = haversine_m(a["lat"], a["lng"], b["lat"], b["lng"])
                if d > radius:
                    continue
            elif not (a.get("locality") and a.get("locality") == b.get("locality")):
                continue
            dist[i, j] = dist[j, i] = 1.0 - combined_similarity(float(sem[i, j]), d, hours, radius, window_h)
    labels = DBSCAN(eps=eps, min_samples=min_samples, metric="precomputed").fit_predict(dist)
    clusters: dict[int, list[int]] = {}
    for item, lab in zip(items, labels):
        if lab >= 0:
            clusters.setdefault(int(lab), []).append(item["id"])
    return list(clusters.values())
