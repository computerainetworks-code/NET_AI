"""Supabase Postgres + pgvector RAG retrieval module for Net.ai (stateless)."""

from __future__ import annotations

import json
import logging
from typing import Any

import google.generativeai as genai
from langchain_core.tools import tool

from config import settings
from services.quota import call_with_backoff
from services.supabase_client import get_supabase_admin

logger = logging.getLogger("net_ai.rag")


def embed_query_768(text: str) -> list[float]:
    """Embed a query string with gemini-embedding-001 using explicit 768 dimensions."""
    genai.configure(api_key=settings.gemini_api_key)
    res = call_with_backoff(
        lambda: genai.embed_content(
            model=settings.gemini_embedding_model,
            content=text,
            task_type="retrieval_query",
            output_dimensionality=settings.gemini_embedding_dim,
        )
    )
    return list(res["embedding"])


def get_knowledge_chunk_count() -> int:
    """Return total indexed chunks stored in Supabase pgvector."""
    if not settings.supabase_configured:
        return 0
    try:
        sb = get_supabase_admin()
        res = sb.table("knowledge_chunks").select("id", count="exact").limit(1).execute()
        return int(res.count or 0)
    except Exception as exc:
        logger.warning("Could not count pgvector chunks: %s", exc)
        return 0


def retrieve_context(query: str, k: int = 4) -> list[dict[str, Any]]:
    """Embed query with Gemini (768-dim) and call Supabase `match_knowledge_chunks` pgvector RPC."""
    if not query.strip():
        return []
    if not settings.gemini_api_key or not settings.supabase_configured:
        return []

    try:
        query_vec = embed_query_768(query)
        sb = get_supabase_admin()
        res = sb.rpc(
            "match_knowledge_chunks",
            {
                "query_embedding": query_vec,
                "match_count": k,
                "similarity_threshold": 0.30,
            },
        ).execute()

        rows = res.data or []
        return [
            {
                "source": str(row.get("source", "Unknown")),
                "page": row.get("page", "N/A"),
                "content": str(row.get("content", "")),
                "score": round(float(row.get("similarity", 0.0)), 4),
            }
            for row in rows
        ]
    except Exception as exc:
        logger.error("pgvector RAG retrieval error: %s", exc)
        return []


@tool
def search_knowledge_base(query: str, top_k: int = 4) -> str:
    """Search the NES 312 course textbooks, slides, and RFCs in Supabase pgvector.
    Returns matching passages with exact source filenames and page numbers.
    """
    chunks = retrieve_context(query, k=max(1, min(top_k, 8)))
    if not chunks:
        return json.dumps(
            {
                "status": "empty_or_no_match",
                "message": "No matching passages found in the indexed course knowledge base.",
                "results": [],
            }
        )
    return json.dumps({"results": chunks}, indent=2)
