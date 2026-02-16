# rag/citation_formatter.py
from typing import List, Dict, Any, Optional

from config import MINIO_BUCKET
from ingestion.minio_client import presigned_get_url


def format_citations_frontend(
    chunks: List[Dict[str, Any]],
    metadata_map: Optional[Dict[str, Dict[str, Any]]] = None,
    preview_chars: int = 220,
    url_expiry_seconds: int = 3600,
) -> List[Dict[str, Any]]:
    """
    IMPORTANT:
    - Context refs [1], [2], ... are based on the order of `chunks`.
    - This function must preserve that mapping.
    - Attach a stable `ref_index` (1-based) for each chunk position.

    Perf note:
    - Do NOT call DB per chunk here. Use metadata_map computed in rag_chain (batch).
    """
    metadata_map = metadata_map or {}
    citations: List[Dict[str, Any]] = []
    seen_hashes = set()

    for ref_index, chunk in enumerate(chunks or [], start=1):
        payload = chunk.get("payload") or {}
        content_hash = (payload.get("content_hash") or chunk.get("content_hash") or "").strip()

        # Skip unidentifiable
        if not content_hash:
            continue

        # Dedup but DO NOT renumber / reindex.
        if content_hash in seen_hashes:
            continue
        seen_hashes.add(content_hash)

        meta = metadata_map.get(content_hash) or {}

        doc_name = meta.get("document_name") or payload.get("object_key") or payload.get("doc_key") or "Unknown"
        document_id = meta.get("document_id") or payload.get("document_id")
        page_number = meta.get("page_number") or payload.get("page_number")
        total_pages = meta.get("total_pages") or payload.get("total_pages")
        section = meta.get("section_title") or payload.get("section_title") or "Unknown Section"

        bucket = meta.get("bucket") or payload.get("bucket") or MINIO_BUCKET
        object_key = meta.get("object_key") or payload.get("object_key") or payload.get("doc_key") or doc_name

        text = (payload.get("text") or chunk.get("text") or meta.get("chunk_text") or "").strip()
        preview_text = text[:preview_chars] + ("..." if len(text) > preview_chars else "")

        file_url = None
        try:
            if bucket and object_key:
                file_url = presigned_get_url(bucket, object_key, expiry_seconds=url_expiry_seconds)
        except Exception:
            file_url = None

        citations.append(
            {
                "id": f"c{ref_index}",
                "ref_index": ref_index,  # stable mapping to [ref_index]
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
            }
        )

    return citations
