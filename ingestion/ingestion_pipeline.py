# ingestion/ingestion_pipeline.py
import hashlib
import os
from typing import Dict, Any, List

from api.logger import get_logger
from ingestion.loader_factory import load_document
from ingestion.chunker import split_document
from embeddings.hf_embeddings import embed_texts
from vectorstore.qdrant_client import store_vectors
from metadata.postgres_client import upsert_chunk_metadata, chunk_exists
from ingestion.domain_classifier import infer_domain_with_llm
from config import VECTOR_VERSION

# ✅ Section extractor (your file)
from rag.section_title import get_section

logger = get_logger("ingestion.pipeline")


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def ingest_document(file_path: str, metadata: Dict[str, Any]):
    """
    metadata example:
    {
        "document": "manual.pdf",     # (in your Option 2 this is full object_key)
        "bucket": "equipments-manuals",
        "object_key": "manuals/pump.pdf",
        ...
    }
    """

    pages = load_document(file_path)

 # Domain detection disabled for POC (deterministic)
    try:
        domain = infer_domain_with_llm("")   # function ignores input and returns DEFAULT_DOMAIN
    except Exception:
        logger.exception("Domain fallback used")
        domain = "equipment_manual"

    

    metadata["domain"] = domain

    all_chunks: List[Dict[str, Any]] = []
    metadata_rows: List[Dict[str, Any]] = []

    for page in pages:
        page_no = page.get("page")
        text = page.get("text") or ""
        chunks = split_document(text, max_words=200)

        for idx, chunk_text_value in enumerate(chunks):
            if not chunk_text_value or not chunk_text_value.strip():
                continue

            # Stable hash
            content_hash = _hash_text(
                f"{metadata.get('document')}|{page_no}|{idx}|{chunk_text_value}"
            )

            # dedupe
            if chunk_exists(content_hash):
                continue

            # ✅ section extraction (heuristic + LLM fallback in your function)
            section = get_section(chunk_text_value)

            all_chunks.append({
                "text": chunk_text_value,
                "content_hash": content_hash,
                "metadata": {
                    **metadata,
                    "page_number": page_no,
                    "section_title": section,  # ✅ in payload too
                }
            })

            metadata_rows.append({
                "content_hash": content_hash,
                "document_name": metadata.get("document"),
                "bucket": metadata.get("bucket"),
                "object_key": metadata.get("object_key"),
                "page_number": page_no,
                "chunk_length_chars": len(chunk_text_value),
                "domain": domain,
                "section_title": section,       # ✅ stored in Postgres
                "vector_version": VECTOR_VERSION,
                "chunk_text": chunk_text_value,
            })

    if not all_chunks:
        logger.info("No new chunks to ingest", extra={"document": metadata.get("document")})
        return {"status": "no_new_chunks", "document": metadata.get("document")}

    # ─── embeddings ─────────────────────────
    texts = [c["text"] for c in all_chunks]
    embeddings = embed_texts(texts)

    for chunk, emb in zip(all_chunks, embeddings):
        chunk["embedding"] = emb

    # ─── store vectors (Qdrant) ─────────────
    store_vectors(all_chunks)

    # ─── store metadata (Postgres) ──────────
    upsert_chunk_metadata(metadata_rows)

    logger.info(
        "Ingestion completed",
        extra={
            "document": metadata.get("document"),
            "chunks": len(all_chunks),
            "domain": domain
        }
    )

    return {
        "status": "ingested",
        "document": metadata.get("document"),
        "chunks": len(all_chunks),
        "domain": domain
    }


def ingest(
    file_path: str,
    document_name: str = None,
    bucket: str = None,
    object_key: str = None,
    **extra_metadata
):
    """
    Thin wrapper used by FastAPI.
    Keeps api/main.py unchanged.
    """
    metadata = {
        "document": document_name or os.path.basename(file_path),
        "bucket": bucket,
        "object_key": object_key,
        **extra_metadata,
    }

    return ingest_document(file_path, metadata)
