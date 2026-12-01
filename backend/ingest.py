"""One-time / incremental knowledge base ingestion into Supabase pgvector.

Reads PDFs (e.g., Kurose & Ross, Tanenbaum), Markdown, and TXT/RFC files from
/knowledge, chunks them with overlap while preserving source & page numbers,
embeds them with Gemini (`gemini-embedding-001`, output_dimensionality=768),
and upserts them into Supabase Postgres (`knowledge_chunks` table).

Usage:
    python ingest.py
    python ingest.py --reset --chunk-size 1000 --chunk-overlap 200
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import sys
from pathlib import Path
from typing import Iterable

import google.generativeai as genai
from pypdf import PdfReader

from config import configure_logging, settings
from services.quota import call_with_backoff
from services.supabase_client import get_supabase_admin

logger = logging.getLogger("net_ai.ingest")
SUPPORTED_EXTS = {".pdf", ".txt", ".md"}


def chunk_text(text: str, chunk_size: int = 1000, overlap: int = 200) -> list[str]:
    """Split text into overlapping character chunks aligned to whitespace where possible."""
    cleaned = " ".join(text.split())
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    step = max(1, chunk_size - overlap)
    while start < len(cleaned):
        end = min(len(cleaned), start + chunk_size)
        if end < len(cleaned):
            space_idx = cleaned.rfind(" ", start + step // 2, end)
            if space_idx > start:
                end = space_idx
        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(cleaned):
            break
        start = max(start + step, end - overlap)
    return chunks


def extract_documents(knowledge_dir: Path, chunk_size: int, overlap: int) -> Iterable[dict]:
    """Yield dict records ready for Supabase `knowledge_chunks` upsert."""
    files = sorted(
        p for p in knowledge_dir.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS
    )
    if not files:
        logger.warning("No .pdf, .txt, or .md files found in %s", knowledge_dir)
        return

    for file_path in files:
        rel_name = str(file_path.relative_to(knowledge_dir))
        if rel_name.lower() == "readme.md":
            continue
        ext = file_path.suffix.lower()
        logger.info("Reading %s ...", rel_name)

        if ext == ".pdf":
            reader = PdfReader(str(file_path))
            for page_idx, page in enumerate(reader.pages, start=1):
                raw_text = page.extract_text() or ""
                for c_idx, piece in enumerate(chunk_text(raw_text, chunk_size, overlap)):
                    digest = hashlib.sha256(f"{rel_name}:{page_idx}:{c_idx}".encode()).hexdigest()[:24]
                    yield {
                        "id": digest,
                        "source": rel_name,
                        "page": page_idx,
                        "chunk_index": c_idx,
                        "content": piece,
                    }
        else:
            raw_text = file_path.read_text(encoding="utf-8", errors="ignore")
            for c_idx, piece in enumerate(chunk_text(raw_text, chunk_size, overlap)):
                digest = hashlib.sha256(f"{rel_name}:1:{c_idx}".encode()).hexdigest()[:24]
                yield {
                    "id": digest,
                    "source": rel_name,
                    "page": 1,
                    "chunk_index": c_idx,
                    "content": piece,
                }


def embed_documents_768(texts: list[str]) -> list[list[float]]:
    """Embed document chunks with explicit output_dimensionality=768."""
    genai.configure(api_key=settings.gemini_api_key)
    res = call_with_backoff(
        lambda: genai.embed_content(
            model=settings.gemini_embedding_model,
            content=texts,
            task_type="retrieval_document",
            output_dimensionality=settings.gemini_embedding_dim,
        )
    )
    raw = res["embedding"]
    # When content is a list, google-generativeai returns list[list[float]]
    if raw and isinstance(raw[0], (int, float)):
        return [list(raw)]
    return [list(v) for v in raw]


def ingest(reset: bool = False, chunk_size: int = 1000, overlap: int = 200, batch_size: int = 32) -> int:
    """Embed and upsert all course documents into Supabase Postgres (pgvector)."""
    if not settings.gemini_api_key:
        logger.error("GEMINI_API_KEY is missing. Set it in backend/.env or environment.")
        sys.exit(1)
    if not settings.supabase_configured:
        logger.error("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured.")
        sys.exit(1)

    sb = get_supabase_admin()
    if reset:
        sb.table("knowledge_chunks").delete().neq("id", "").execute()
        logger.info("Cleared existing rows in Supabase `knowledge_chunks`.")

    records = list(extract_documents(settings.knowledge_path, chunk_size, overlap))
    if not records:
        logger.warning("Nothing to ingest.")
        return 0

    total_added = 0
    for start in range(0, len(records), batch_size):
        batch = records[start : start + batch_size]
        texts = [r["content"] for r in batch]
        vectors = embed_documents_768(texts)
        rows = [
            {
                **rec,
                "embedding": vec,
            }
            for rec, vec in zip(batch, vectors)
        ]
        sb.table("knowledge_chunks").upsert(rows).execute()
        total_added += len(batch)
        logger.info("Indexed %d / %d chunks into pgvector...", total_added, len(records))

    logger.info("pgvector ingestion complete! Indexed %d chunks.", total_added)
    return total_added


def main() -> None:
    configure_logging()
    parser = argparse.ArgumentParser(description="Pre-build NES 312 pgvector index in Supabase.")
    parser.add_argument("--reset", action="store_true", help="Clear existing knowledge_chunks before ingesting.")
    parser.add_argument("--chunk-size", type=int, default=1000, help="Characters per chunk (default: 1000).")
    parser.add_argument("--chunk-overlap", type=int, default=200, help="Character overlap (default: 200).")
    args = parser.parse_args()
    ingest(reset=args.reset, chunk_size=args.chunk_size, overlap=args.chunk_overlap)


if __name__ == "__main__":
    main()
