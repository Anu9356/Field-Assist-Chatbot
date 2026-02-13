# rag/citation_formatter.py
from typing import List, Dict, Any, Optional

from config import MINIO_BUCKET
from metadata.postgres_client import get_chunk_by_vector_id
from ingestion.minio_client import presigned_get_url


def format_citations_frontend(
    chunks: List[Dict[str, Any]],
    metadata_map: Optional[Dict[str, Dict[str, Any]]] = None,
    preview_chars: int = 180,
    url_expiry_seconds: int = 3600,
) -> List[Dict[str, Any]]:
    """
    IMPORTANT:
    - Context refs [1], [2], ... are based on the order of `chunks`.
    - This function must preserve that mapping.
    - We therefore attach a stable `ref_index` (1-based) for each chunk position.

    If the same content_hash appears multiple times, we keep only the FIRST occurrence,
    but we keep its original ref_index so mapping remains correct.
    """
    metadata_map = metadata_map or {}
    citations: List[Dict[str, Any]] = []
    seen_hashes = set()

    for ref_index, chunk in enumerate(chunks or [], start=1):
        payload = chunk.get("payload") or {}

        content_hash = (
            payload.get("content_hash")
            or chunk.get("content_hash")
            or chunk.get("id")
        )

        # Skip completely unidentifiable chunks
        if not content_hash:
            continue

        # Deduplicate but DO NOT renumber / reindex.
        if content_hash in seen_hashes:
            continue
        seen_hashes.add(content_hash)

        meta = metadata_map.get(content_hash) or get_chunk_by_vector_id(content_hash) or {}

        doc_name = meta.get("document_name") or "Unknown"
        document_id = meta.get("document_id")
        page_number = meta.get("page_number")
        total_pages = meta.get("total_pages")
        section = meta.get("section_title") or "Unknown Section"

        # Prefer true bucket from metadata/payload; only then default to MINIO_BUCKET
        bucket = meta.get("bucket") or payload.get("bucket") or MINIO_BUCKET

        payload_object_key = (
            payload.get("object_key")
            or payload.get("doc_key")
            or payload.get("document")
            or payload.get("document_name")
        )
        object_key = meta.get("object_key") or payload_object_key or doc_name

        text = (payload.get("text") or chunk.get("text") or meta.get("chunk_text") or "").strip()
        preview_text = text[:preview_chars] + ("..." if len(text) > preview_chars else "")

        file_url = None
        try:
            if bucket and object_key:
                file_url = presigned_get_url(bucket, object_key, expiry_seconds=url_expiry_seconds)
        except Exception:
            file_url = None

        citations.append({
            # Keep IDs aligned to the ref index used in context: [ref_index]
            "id": f"c{ref_index}",
            "ref_index": ref_index,  # ✅ NEW: stable mapping to context refs
            "doc_name": doc_name,
            "document_id": document_id,
            "section": section,
            "page_number": page_number,
            "total_pages": total_pages,
            "preview_text": preview_text,
            "file_url": file_url,
            "bucket": bucket,
            "object_key": object_key,
            "content_hash": content_hash,
        })

    return citations
