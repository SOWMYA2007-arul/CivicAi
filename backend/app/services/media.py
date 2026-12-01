"""Secure storage of uploaded photographs and voice recordings.

* Only allowed MIME types / extensions, max size from settings.
* Files are stored under MEDIA_DIR with random UUID names (never the user's
  filename) and are NOT served publicly: they are streamed through an
  authenticated endpoint that checks complaint access (routers/media.py).
* SHA-256 is stored for integrity / duplicate detection.
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException, UploadFile

from app.config import get_settings

ALLOWED = {
    "photo": {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"},
    "audio": {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/wav": ".wav", "audio/x-wav": ".wav",
              "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/x-m4a": ".m4a", "video/webm": ".webm"},
}
MAGIC = {".jpg": [b"\xff\xd8\xff"], ".png": [b"\x89PNG"], ".webp": [b"RIFF"]}


async def save_upload(file: UploadFile, kind: str) -> dict:
    settings = get_settings()
    group = "audio" if kind == "audio" else "photo"
    content_type = (file.content_type or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED[group]:
        raise HTTPException(400, f"Unsupported file type '{content_type}'. Allowed: {', '.join(ALLOWED[group])}")
    data = await file.read()
    if len(data) == 0:
        raise HTTPException(400, "Empty file")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File too large (max {settings.max_upload_mb} MB)")
    ext = ALLOWED[group][content_type]
    if ext in MAGIC and not any(data.startswith(m) for m in MAGIC[ext]):
        raise HTTPException(400, "File content does not match its declared image type")
    now = datetime.now(timezone.utc)
    rel = Path(f"{now:%Y}/{now:%m}/{uuid.uuid4().hex}{ext}")
    full = settings.media_dir / rel
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_bytes(data)
    return {
        "file_path": rel.as_posix(),
        "abs_path": str(full),
        "mime_type": content_type,
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def absolute_path(rel: str) -> Path:
    base = get_settings().media_dir.resolve()
    p = (base / rel).resolve()
    if base not in p.parents:
        raise HTTPException(400, "Invalid media path")
    return p
