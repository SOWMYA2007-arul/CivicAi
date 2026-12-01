"""Word Error Rate (WER) evaluation for voice complaints.

Prepare ml/data/asr/manifest.csv with columns:  audio_path,reference,language
(record real Tamil / English / Tanglish complaints and type the exact words spoken).

    pip install faster-whisper
    python -m ml.scripts.evaluate_asr --manifest ml/data/asr/manifest.csv --model small

Also reports "downstream" accuracy: does the transcript still get the right category?
"""
from __future__ import annotations

import argparse
import csv
import re

from ml.scripts.common import save_report


def wer(ref: str, hyp: str) -> float:
    r = re.findall(r"\w+", ref.lower())
    h = re.findall(r"\w+", hyp.lower())
    d = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        d[i][0] = i
    for j in range(len(h) + 1):
        d[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (r[i - 1] != h[j - 1]))
    return d[len(r)][len(h)] / max(1, len(r))


def main() -> None:
    from faster_whisper import WhisperModel

    from app.ai.classifier import classify
    from app.ai.normalizer import normalize

    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--model", default="small")
    args = ap.parse_args()
    model = WhisperModel(args.model, device="cpu", compute_type="int8")
    rows = list(csv.DictReader(open(args.manifest, encoding="utf-8")))
    results, same_cat = [], 0
    for r in rows:
        segs, _ = model.transcribe(r["audio_path"], beam_size=5, vad_filter=True)
        hyp = " ".join(s.text.strip() for s in segs)
        w = wer(r["reference"], hyp)
        c_ref = classify(r["reference"], normalize(r["reference"]).text)["category"]
        c_hyp = classify(hyp, normalize(hyp).text)["category"]
        same_cat += c_ref == c_hyp
        results.append({"audio": r["audio_path"], "language": r.get("language"), "wer": round(w, 4), "hypothesis": hyp})
        print(f"{w:.3f}  {r['audio_path']}  -> {hyp}")
    by_lang: dict[str, list[float]] = {}
    for x in results:
        by_lang.setdefault(x["language"], []).append(x["wer"])
    summary = {"model": args.model, "clips": len(rows), "mean_wer": round(sum(x["wer"] for x in results) / max(1, len(results)), 4),
               "wer_by_language": {k: round(sum(v) / len(v), 4) for k, v in by_lang.items()},
               "category_preserved_rate": round(same_cat / max(1, len(rows)), 4), "clips_detail": results}
    print({k: v for k, v in summary.items() if k != "clips_detail"})
    save_report("evaluation_asr", summary)


if __name__ == "__main__":
    main()
