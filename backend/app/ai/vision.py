"""Photograph understanding and before/after resolution comparison.

1. Image quality checks (OpenCV, always available): blur (variance of the
   Laplacian), brightness, resolution. Lets the app ask for a better photo.
2. Civic issue detection (YOLO via ultralytics, OPTIONAL): pretrained COCO
   models do NOT know "pothole" or "garbage pile", so a custom model must be
   fine-tuned (ml/scripts/train_yolo_colab.py on Google Colab) and placed at
   models/vision/civic_yolo.pt. Until then detection reports
   available=False - the app does not pretend to detect anything.
3. Resolution comparison (OpenCV, always available):
     ORB features + RANSAC homography  -> are the two photos the same scene?
     align "after" onto "before"       -> SSIM + changed-area percentage
   This is SUPPORTING EVIDENCE ONLY. The citizen's confirmation decides.
"""
from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from app.config import get_settings

log = logging.getLogger(__name__)

# Map detector class names -> complaint categories (edit to match your trained model's classes)
CLASS_TO_CATEGORY = {
    "pothole": "road_damage",
    "garbage": "garbage",
    "garbage_pile": "garbage",
    "fallen_tree": "fallen_tree",
    "waterlogging": "drainage",
    "open_manhole": "drainage",
    "damaged_streetlight": "streetlight",
}


def _read(path: str) -> np.ndarray:
    img = cv2.imread(path)
    if img is None:
        raise ValueError("Could not read image file")
    return img


def quality_check(path: str) -> dict:
    img = _read(path)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(gray.mean())
    h, w = gray.shape
    issues = []
    if blur < 60:
        issues.append("Photo looks blurry")
    if brightness < 40:
        issues.append("Photo is too dark")
    if brightness > 230:
        issues.append("Photo is overexposed")
    if min(h, w) < 240:
        issues.append("Photo resolution is very low")
    return {"blur_score": round(blur, 1), "brightness": round(brightness, 1), "width": w, "height": h,
            "acceptable": not issues, "issues": issues}


@lru_cache
def _yolo():
    weights = Path(get_settings().models_dir) / "vision" / "civic_yolo.pt"
    if not weights.exists():
        return None
    try:
        from ultralytics import YOLO

        return YOLO(str(weights))
    except Exception as exc:
        log.warning("YOLO unavailable: %s", exc)
        return None


def detector_available() -> bool:
    return _yolo() is not None


def detect_issues(path: str, conf: float = 0.35) -> dict:
    model = _yolo()
    if model is None:
        return {"available": False,
                "reason": "No trained civic-issue detector found at models/vision/civic_yolo.pt (see docs/DATASET.md)."}
    res = model.predict(path, conf=conf, verbose=False)[0]
    dets = []
    for box, c, cls in zip(res.boxes.xyxy.tolist(), res.boxes.conf.tolist(), res.boxes.cls.tolist()):
        name = res.names[int(cls)]
        dets.append({"class": name, "confidence": round(float(c), 3), "box": [round(v, 1) for v in box],
                     "category": CLASS_TO_CATEGORY.get(name)})
    cats: dict[str, float] = {}
    for d in dets:
        if d["category"]:
            cats[d["category"]] = max(cats.get(d["category"], 0), d["confidence"])
    top = max(cats, key=cats.get) if cats else None
    return {"available": True, "detections": dets, "category": top, "confidence": cats.get(top) if top else None}


def analyze_photo(path: str) -> dict:
    return {"quality": quality_check(path), "detection": detect_issues(path)}


def _ssim(a: np.ndarray, b: np.ndarray) -> tuple[float, np.ndarray]:
    """Structural similarity (Wang et al. 2004) on grayscale images; returns mean and map."""
    a = a.astype(np.float64)
    b = b.astype(np.float64)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    k = (11, 11)
    mu_a, mu_b = cv2.GaussianBlur(a, k, 1.5), cv2.GaussianBlur(b, k, 1.5)
    s_aa = cv2.GaussianBlur(a * a, k, 1.5) - mu_a**2
    s_bb = cv2.GaussianBlur(b * b, k, 1.5) - mu_b**2
    s_ab = cv2.GaussianBlur(a * b, k, 1.5) - mu_a * mu_b
    m = ((2 * mu_a * mu_b + c1) * (2 * s_ab + c2)) / ((mu_a**2 + mu_b**2 + c1) * (s_aa + s_bb + c2))
    return float(m.mean()), m


def compare_before_after(before_path: str, after_path: str, size: int = 640) -> dict:
    a = cv2.cvtColor(_read(before_path), cv2.COLOR_BGR2GRAY)
    b = cv2.cvtColor(_read(after_path), cv2.COLOR_BGR2GRAY)
    a = cv2.resize(a, (size, int(size * a.shape[0] / a.shape[1])))
    b = cv2.resize(b, (size, int(size * b.shape[0] / b.shape[1])))

    orb = cv2.ORB_create(2000)
    ka, da = orb.detectAndCompute(a, None)
    kb, db = orb.detectAndCompute(b, None)
    inlier_ratio, aligned, good = 0.0, None, []
    if da is not None and db is not None and len(ka) > 10 and len(kb) > 10:
        matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
        pairs = matcher.knnMatch(db, da, k=2)
        good = [m for m, *rest in pairs if rest and m.distance < 0.75 * rest[0].distance]
        if len(good) >= 12:
            src = np.float32([kb[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
            dst = np.float32([ka[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
            H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
            if H is not None:
                inlier_ratio = float(mask.sum()) / len(good)
                aligned = cv2.warpPerspective(b, H, (a.shape[1], a.shape[0]))

    same_scene_conf = round(min(1.0, inlier_ratio * min(1.0, len(good) / 60)), 3) if good else 0.0
    if aligned is None:
        aligned = cv2.resize(b, (a.shape[1], a.shape[0]))
    ssim, smap = _ssim(a, aligned)
    changed = (smap < 0.5).astype(np.uint8)
    changed = cv2.morphologyEx(changed, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    changed_pct = round(100.0 * float(changed.mean()), 2)

    if same_scene_conf < 0.15:
        hint = "Photos may not show the same place - manual check recommended"
    elif changed_pct >= 8:
        hint = "Significant visible change between before and after photos"
    elif changed_pct >= 2:
        hint = "Some visible change between photos"
    else:
        hint = "Little visible change between photos"
    return {
        "same_scene_confidence": same_scene_conf,
        "feature_matches": len(good),
        "ssim": round(ssim, 4),
        "changed_area_pct": changed_pct,
        "change_score": round(min(1.0, changed_pct / 20.0), 3),
        "hint": hint,
        "disclaimer": "Image comparison is supporting evidence only; citizen confirmation decides resolution.",
    }
