"""Stateless Supabase client & Supabase Storage uploader."""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from supabase import Client, create_client

from config import settings

logger = logging.getLogger("net_ai.supabase")


@lru_cache(maxsize=1)
def get_supabase_admin() -> Client:
    """Return a cached Supabase client using the service role key (server-side only)."""
    key = settings.supabase_service_role_key or settings.supabase_anon_key
    if not settings.supabase_url or not key:
        raise RuntimeError(
            "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set in environment variables."
        )
    return create_client(settings.supabase_url, key)


def upload_file_to_storage(local_path: Path, storage_path: str, content_type: str) -> str:
    """Upload a transient /tmp file to Supabase Storage and return its public HTTPS URL."""
    client = get_supabase_admin()
    bucket = settings.supabase_storage_bucket
    data = local_path.read_bytes()

    client.storage.from_(bucket).upload(
        path=storage_path,
        file=data,
        file_options={"content-type": content_type, "upsert": "true"},
    )
    public_url = client.storage.from_(bucket).get_public_url(storage_path)
    return str(public_url).rstrip("?")
