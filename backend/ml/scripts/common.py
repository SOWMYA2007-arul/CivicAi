"""Shared helpers for training / evaluation scripts."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ML_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = ML_DIR / "data"
REAL_DIR = DATA_DIR / "real"
REPORTS_DIR = ML_DIR / "reports"
MODELS_DIR = ML_DIR.parent / "models"


def load_complaints(include_real: bool = True) -> pd.DataFrame:
    """Synthetic data + any real annotated CSVs placed in ml/data/real/ (same columns, source=real)."""
    frames = [pd.read_csv(DATA_DIR / "synthetic_complaints.csv", keep_default_na=False)]
    if include_real and REAL_DIR.exists():
        for p in sorted(REAL_DIR.glob("*.csv")):
            df = pd.read_csv(p, keep_default_na=False)
            df["source"] = "real"
            if "template_id" not in df:
                df["template_id"] = [f"real:{i}" for i in range(len(df))]
            frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    df["complaint_text"] = df["complaint_text"].astype(str)
    return df


def add_normalized(df: pd.DataFrame) -> pd.DataFrame:
    from app.ai.normalizer import normalize

    df = df.copy()
    df["normalized"] = [normalize(t).text for t in df["complaint_text"]]
    df["text"] = df["complaint_text"]
    return df


def split(df: pd.DataFrame, mode: str, label: str, seed: int = 42, test_size: float = 0.2):
    """mode="random": stratified random split.
    mode="template": hold out whole templates (harder, closer to unseen phrasing)."""
    from sklearn.model_selection import GroupShuffleSplit, train_test_split

    if mode == "random":
        return train_test_split(df, test_size=test_size, random_state=seed, stratify=df[label])
    gss = GroupShuffleSplit(n_splits=1, test_size=test_size, random_state=seed)
    tr, te = next(gss.split(df, groups=df["template_id"]))
    return df.iloc[tr], df.iloc[te]


def save_report(name: str, payload: dict) -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {"generated_at": datetime.now(timezone.utc).isoformat(), **payload}
    path = REPORTS_DIR / f"{name}.json"
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def data_summary(df: pd.DataFrame) -> dict:
    return {"rows": int(len(df)), "by_source": df["source"].value_counts().to_dict()}
