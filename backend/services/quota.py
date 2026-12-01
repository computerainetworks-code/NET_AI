"""Shared Gemini quota protection: per-user rate limiting, caching, and 429/503 backoff."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import random
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, TypeVar

from fastapi import HTTPException, status

from config import settings
from services.supabase_client import get_supabase_admin

logger = logging.getLogger("net_ai.quota")
T = TypeVar("T")


class GeminiBusyError(RuntimeError):
    """Raised when Gemini quota/capacity retries are exhausted."""


# Fast in-memory L1 rate window & response cache per container instance
_memory_rate_windows: dict[str, deque[float]] = defaultdict(deque)
_memory_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def enforce_rate_limit(user_id: str, endpoint: str = "chat", limit_per_minute: int | None = None) -> None:
    """Enforce per-user requests-per-minute across memory and Supabase."""
    limit = limit_per_minute if limit_per_minute is not None else settings.rate_limit_per_minute
    if limit <= 0:
        return

    now = time.time()
    window = _memory_rate_windows[user_id]
    cutoff = now - 60.0
    while window and window[0] < cutoff:
        window.popleft()

    if len(window) >= limit:
        retry_after = max(1, int(60 - (now - window[0])))
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit reached ({limit} requests/min). Please wait {retry_after}s and try again.",
            headers={"Retry-After": str(retry_after)},
        )

    # Also check distributed count in Supabase when configured
    if settings.supabase_configured:
        try:
            sb = get_supabase_admin()
            since_iso = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()
            res = (
                sb.table("rate_limit_events")
                .select("id", count="exact")
                .eq("user_id", user_id)
                .gte("created_at", since_iso)
                .execute()
            )
            dist_count = res.count or 0
            if dist_count >= limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit reached ({limit} requests/min). Please wait a moment and try again.",
                    headers={"Retry-After": "30"},
                )
            sb.table("rate_limit_events").insert({"user_id": user_id, "endpoint": endpoint}).execute()
        except HTTPException:
            raise
        except Exception as exc:
            logger.warning("Distributed rate-limit check fallback to memory: %s", exc)

    window.append(now)


def make_cache_key(query: str, language: str) -> str:
    normalized = " ".join(query.strip().lower().split())
    raw = f"{language.lower()}::{normalized}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def get_cached_response(query: str, language: str) -> dict[str, Any] | None:
    """Look up a repeated question in L1 memory cache, then Supabase response_cache."""
    key = make_cache_key(query, language)
    now = time.time()

    mem_entry = _memory_cache.get(key)
    if mem_entry and mem_entry[0] > now:
        return mem_entry[1]

    if not settings.supabase_configured:
        return None

    try:
        sb = get_supabase_admin()
        now_iso = datetime.now(timezone.utc).isoformat()
        res = (
            sb.table("response_cache")
            .select("answer, sources_json, image_urls_json, model_used")
            .eq("cache_key", key)
            .gt("expires_at", now_iso)
            .limit(1)
            .execute()
        )
        rows = res.data or []
        if rows:
            row = rows[0]
            payload = {
                "answer": row["answer"],
                "sources": row.get("sources_json") or [],
                "image_urls": row.get("image_urls_json") or [],
                "video_urls": [],
                "cached": True,
                "model_used": row.get("model_used", ""),
            }
            _memory_cache[key] = (now + 300, payload)
            return payload
    except Exception as exc:
        logger.warning("Cache lookup error: %s", exc)
    return None


def set_cached_response(
    query: str,
    language: str,
    model_used: str,
    answer: str,
    sources: list[dict[str, Any]],
    image_urls: list[str],
) -> None:
    """Store response in L1 memory cache and Supabase response_cache."""
    if not answer.strip():
        return
    key = make_cache_key(query, language)
    payload = {
        "answer": answer,
        "sources": sources,
        "image_urls": image_urls,
        "video_urls": [],
        "cached": True,
        "model_used": model_used,
    }
    _memory_cache[key] = (time.time() + 300, payload)

    if not settings.supabase_configured:
        return

    try:
        sb = get_supabase_admin()
        expires_at = (
            datetime.now(timezone.utc) + timedelta(hours=settings.cache_ttl_hours)
        ).isoformat()
        sb.table("response_cache").upsert(
            {
                "cache_key": key,
                "query_preview": query[:180],
                "language": language,
                "model_used": model_used,
                "answer": answer,
                "sources_json": sources,
                "image_urls_json": image_urls,
                "expires_at": expires_at,
            }
        ).execute()
    except Exception as exc:
        logger.warning("Cache write error: %s", exc)


def is_transient_gemini_error(exc: Exception) -> bool:
    """Return True if an exception indicates Gemini rate-limit (429) or transient outage (503)."""
    msg = str(exc).lower()
    markers = ("429", "503", "resourceexhausted", "resource exhausted", "quota", "rate limit", "service unavailable", "overloaded")
    return any(m in msg for m in markers)


def call_with_backoff(fn: Callable[[], T], max_retries: int | None = None, base_delay: float | None = None) -> T:
    """Execute a synchronous Gemini call with exponential backoff on HTTP 429/503."""
    retries = max_retries if max_retries is not None else settings.gemini_max_retries
    base = base_delay if base_delay is not None else settings.gemini_retry_base_seconds

    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if not is_transient_gemini_error(exc) or attempt >= retries:
                break
            delay = base * (2 ** attempt) + random.uniform(0.0, 0.5)
            logger.warning("Gemini transient error (attempt %d/%d): %s — retrying in %.2fs", attempt + 1, retries, exc, delay)
            time.sleep(delay)

    if last_exc and is_transient_gemini_error(last_exc):
        raise GeminiBusyError(
            "Net.ai is currently busy due to high demand on the AI quota. Please try again in a few seconds."
        ) from last_exc
    assert last_exc is not None
    raise last_exc


async def acall_with_backoff(fn: Callable[[], Any], max_retries: int | None = None, base_delay: float | None = None) -> Any:
    """Async variant of exponential backoff for Gemini calls."""
    retries = max_retries if max_retries is not None else settings.gemini_max_retries
    base = base_delay if base_delay is not None else settings.gemini_retry_base_seconds

    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            res = fn()
            if asyncio.iscoroutine(res):
                return await res
            return res
        except Exception as exc:
            last_exc = exc
            if not is_transient_gemini_error(exc) or attempt >= retries:
                break
            delay = base * (2 ** attempt) + random.uniform(0.0, 0.5)
            logger.warning("Gemini async transient error (attempt %d/%d): %s — retrying in %.2fs", attempt + 1, retries, exc, delay)
            await asyncio.sleep(delay)

    if last_exc and is_transient_gemini_error(last_exc):
        raise GeminiBusyError(
            "Net.ai is currently busy due to high demand on the AI quota. Please try again in a few seconds."
        ) from last_exc
    assert last_exc is not None
    raise last_exc
