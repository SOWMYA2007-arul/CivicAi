"""Application settings, loaded from environment variables / the .env file.

Every setting has a safe development default so the backend can start
without any configuration. Override values in backend/.env.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(BACKEND_DIR / ".env"), extra="ignore")

    app_name: str = "CivicAI"
    environment: str = "development"

    # Database. Docker Compose starts PostgreSQL on localhost:5432.
    database_url: str = "postgresql+psycopg://civicai:civicai_dev_password@localhost:5432/civicai"

    # Security
    jwt_secret: str = "CHANGE_ME_dev_only_secret_key_please_change"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 12
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Storage
    media_dir: Path = BACKEND_DIR / "media"
    models_dir: Path = BACKEND_DIR / "models"
    config_dir: Path = BACKEND_DIR / "config"
    max_upload_mb: int = 15

    # LLM (Ollama, local and free). If Ollama is not running the system
    # automatically falls back to deterministic templates.
    llm_enabled: bool = True
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    llm_timeout_seconds: float = 60.0

    # Speech recognition (faster-whisper, optional dependency)
    whisper_model: str = "small"

    # Multilingual sentence embeddings (sentence-transformers, optional dependency)
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    use_transformer_embeddings: bool = True

    # Background escalation scheduler
    scheduler_enabled: bool = True

    # Duplicate / community grouping parameters
    group_radius_m: float = 300.0
    group_window_days: int = 14
    group_similarity_threshold: float = 0.55

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.media_dir.mkdir(parents=True, exist_ok=True)
    s.models_dir.mkdir(parents=True, exist_ok=True)
    return s


@lru_cache
def load_json_config(name: str) -> dict:
    """Load a JSON file from backend/config (cached)."""
    path = get_settings().config_dir / name
    with open(path, encoding="utf-8") as f:
        return json.load(f)
