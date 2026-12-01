"""Minimal client for a LOCAL Ollama server (free, open-source models).

Install Ollama from https://ollama.com, then:  ollama pull qwen2.5:3b
If Ollama is not running, every caller falls back to deterministic templates,
so the application keeps working (the response says which path was used).
"""
from __future__ import annotations

import json
import logging
import time

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)
_last_check: dict = {"t": 0.0, "ok": False}


def llm_available(force: bool = False) -> bool:
    s = get_settings()
    if not s.llm_enabled:
        return False
    if not force and time.time() - _last_check["t"] < 30:
        return _last_check["ok"]
    try:
        r = httpx.get(f"{s.ollama_url}/api/tags", timeout=2.0)
        names = [m.get("name", "") for m in r.json().get("models", [])]
        ok = r.status_code == 200 and any(n.split(":")[0] == s.ollama_model.split(":")[0] for n in names)
    except Exception:
        ok = False
    _last_check.update(t=time.time(), ok=ok)
    return ok


def generate(prompt: str, system: str, json_mode: bool = False, temperature: float = 0.1) -> str | None:
    """Return the model's text, or None on any failure."""
    if not llm_available():
        return None
    s = get_settings()
    body = {
        "model": s.ollama_model,
        "prompt": prompt,
        "system": system,
        "stream": False,
        "options": {"temperature": temperature, "num_predict": 300},
    }
    if json_mode:
        body["format"] = "json"
    try:
        r = httpx.post(f"{s.ollama_url}/api/generate", json=body, timeout=s.llm_timeout_seconds)
        r.raise_for_status()
        return r.json().get("response", "").strip() or None
    except Exception as exc:
        log.warning("Ollama call failed: %s", exc)
        return None


def generate_json(prompt: str, system: str) -> dict | None:
    out = generate(prompt, system, json_mode=True)
    if not out:
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return None
