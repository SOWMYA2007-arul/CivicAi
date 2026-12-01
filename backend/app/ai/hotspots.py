"""Predictive civic hotspot analysis.

For each category, historical complaint coordinates are clustered with
DBSCAN using the haversine metric (eps ~ 250 m). For each spatial cluster we
compute time-based features:

* total reports, months in which it was reported (recurrence),
* recent activity (last 90 days) vs. the cluster's long-run 90-day average (trend).

risk_score = 0.4 * size_score + 0.35 * recurrence + 0.25 * trend_score
This is a RISK INDICATOR ("this spot keeps coming back"), not a guaranteed
prediction of future failures.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

import numpy as np

EARTH_R = 6371000.0


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def find_hotspots(points: list[dict], eps_m: float = 250.0, min_samples: int = 4, now: datetime | None = None) -> list[dict]:
    from sklearn.cluster import DBSCAN

    now = _aware(now or datetime.now(timezone.utc))
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for p in points:
        if p.get("lat") is not None and p.get("lng") is not None:
            by_cat[p["category"]].append(p)

    hotspots = []
    for cat, pts in by_cat.items():
        if len(pts) < min_samples:
            continue
        coords = np.radians([[p["lat"], p["lng"]] for p in pts])
        labels = DBSCAN(eps=eps_m / EARTH_R, min_samples=min_samples, metric="haversine").fit_predict(coords)
        for lab in set(labels) - {-1}:
            members = [p for p, l in zip(pts, labels) if l == lab]
            dates = sorted(_aware(m["created_at"]) for m in members)
            months = {(d.year, d.month) for d in dates}
            span_months = max(1, (dates[-1].year - dates[0].year) * 12 + dates[-1].month - dates[0].month + 1)
            last_90 = sum(1 for d in dates if d >= now - timedelta(days=90))
            total_days = max(90, (now - dates[0]).days)
            avg_90 = len(dates) / (total_days / 90)
            trend = last_90 / avg_90 if avg_90 else 0.0
            size_score = min(1.0, len(members) / 50)
            recurrence = len(months) / span_months
            risk = 0.4 * size_score + 0.35 * recurrence + 0.25 * min(1.0, trend / 2)
            level = "high" if risk >= 0.7 else "medium" if risk >= 0.45 else "low"
            hotspots.append({
                "category": cat,
                "center": {"lat": round(float(np.mean([m["lat"] for m in members])), 6),
                           "lng": round(float(np.mean([m["lng"] for m in members])), 6)},
                "report_count": len(members),
                "months_active": len(months),
                "span_months": span_months,
                "first_report": dates[0].isoformat(),
                "last_report": dates[-1].isoformat(),
                "last_90_days": last_90,
                "trend_ratio": round(trend, 2),
                "recurrence": round(recurrence, 2),
                "risk_score": round(risk, 3),
                "risk_level": level,
                "localities": [n for n, _ in Counter(m.get("locality") for m in members if m.get("locality")).most_common(2)],
                "interpretation": f"Recurring {cat.replace('_', ' ')} reports: {len(members)} reports over {len(months)} "
                                  f"different months. Risk indicator only - not a guaranteed future event.",
            })
    return sorted(hotspots, key=lambda h: -h["risk_score"])


def monthly_series(points: list[dict], months: int = 12, now: datetime | None = None) -> dict:
    now = _aware(now or datetime.now(timezone.utc))
    keys = []
    y, m = now.year, now.month
    for _ in range(months):
        keys.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    keys.reverse()
    series: dict[str, dict[str, int]] = {k: defaultdict(int) for k in keys}
    for p in points:
        d = _aware(p["created_at"])
        k = f"{d.year:04d}-{d.month:02d}"
        if k in series:
            series[k][p["category"]] += 1
    return {"months": keys, "data": [{"month": k, **dict(v)} for k, v in series.items()]}
