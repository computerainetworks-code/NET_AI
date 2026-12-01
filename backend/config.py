"""Centralized cloud-native configuration for the Net.ai backend."""

from __future__ import annotations

import logging
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    """Application settings loaded strictly from environment variables / secrets."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Gemini API
    gemini_api_key: str = ""
    gemini_fast_model: str = "gemini-3.5-flash-lite"
    gemini_strong_model: str = "gemini-3.8-flash"
    gemini_embedding_model: str = "models/gemini-embedding-001"
    gemini_embedding_dim: int = 768
    gemini_max_retries: int = 4
    gemini_retry_base_seconds: float = 1.5

    # Supabase (Postgres + pgvector + Auth + Storage)
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""
    supabase_storage_bucket: str = "netai-media"

    # Multi-user quotas & caching
    rate_limit_per_minute: int = 15
    max_concurrent_video_jobs: int = 2
    max_videos_per_user_per_day: int = 3
    cache_ttl_hours: int = 168

    # Optional TTS upgrade
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "21m00Tcm4TlvDq8ikWAM"

    # Server
    host: str = "0.0.0.0"
    port: int = 8080
    log_level: str = "INFO"
    knowledge_dir: str = "../knowledge"

    @property
    def knowledge_path(self) -> Path:
        p = Path(self.knowledge_dir)
        return p if p.is_absolute() else (BASE_DIR / p).resolve()

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and (self.supabase_service_role_key or self.supabase_anon_key))


settings = Settings()


def configure_logging() -> logging.Logger:
    """Configure structured logging for cloud container stdout/stderr."""
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    )
    return logging.getLogger("net_ai")
