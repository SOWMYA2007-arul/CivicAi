"""Voice complaint transcription with Whisper (faster-whisper, runs on CPU).

Optional dependency:  pip install faster-whisper
The first call downloads the model (WHISPER_MODEL, default "small", ~460 MB).
"small" handles Tamil and English reasonably on CPU; "medium" is more accurate
but slower. Whisper outputs Tamil speech in Tamil script, which then flows
through the same normalizer / classifier as typed text.

Evaluate Word Error Rate with ml/scripts/evaluate_asr.py on your own recorded
and hand-transcribed clips.
"""
from __future__ import annotations

import logging
from functools import lru_cache

from app.config import get_settings

log = logging.getLogger(__name__)


class SpeechUnavailable(RuntimeError):
    pass


@lru_cache
def _model():
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise SpeechUnavailable("faster-whisper is not installed. Run: pip install faster-whisper") from exc
    return WhisperModel(get_settings().whisper_model, device="cpu", compute_type="int8")


def speech_available() -> bool:
    try:
        import faster_whisper  # noqa: F401

        return True
    except ImportError:
        return False


def transcribe(path: str) -> dict:
    model = _model()
    segments, info = model.transcribe(path, beam_size=5, vad_filter=True, task="transcribe")
    text = " ".join(seg.text.strip() for seg in segments).strip()
    return {
        "text": text,
        "detected_language": info.language,
        "language_probability": round(float(info.language_probability), 3),
        "model": f"faster-whisper:{get_settings().whisper_model}",
    }
