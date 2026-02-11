# rag/citation_formatter.py
from typing import List, Dict, Any, Optional

from config import MINIO_BUCKET
from metadata.postgres_client import get_chunk_by_vector_id
from ingestion.minio_client import presigned_get_url


def format_citations_frontend(
    chunks: List[Dict[str, Any]],
    metadata_map: Optional[Dict[str, Dict[str, Any]]] = None,
    preview_chars: int = 180,
    url_expiry_seconds: int = 3600,   # 1 hour
) -> List[Dict[str, Any]]:
    """
    Frontend format:
      [{ id, doc_name, section, page_number, preview_text, file_url, bucket, object_key, content_hash }]
    """
    metadata_map = metadata_map or {}
    citations = []
    seen = set()
    idx = 1

    for chunk in chunks:
        content_hash = (
            chunk.get("payload", {}).get("content_hash")
            or chunk.get("content_hash")
            or chunk.get("id")
        )
        if not content_hash or content_hash in seen:
            continue
        seen.add(content_hash)

        meta = metadata_map.get(content_hash) or get_chunk_by_vector_id(content_hash) or {}

        doc_name = meta.get("document_name") or "Unknown"
        page_number = meta.get("page_number")
        section = meta.get("section_title") or "Unknown Section"
        bucket = meta.get("bucket") or MINIO_BUCKET
        object_key = meta.get("object_key") or doc_name

        # preview_text
        text = (
            chunk.get("payload", {}).get("text")
            or chunk.get("text")
            or meta.get("chunk_text")
            or ""
        ).strip()
        preview_text = text[:preview_chars] + ("..." if len(text) > preview_chars else "")

        #  Best: presigned URL so FE can open/preview securely
        file_url = None
        try:
            if bucket and object_key:
                file_url = presigned_get_url(bucket, object_key, expiry_seconds=url_expiry_seconds)
        except Exception:
            # fallback: keep it None; rag_chain highlighter can still use bucket/object_key
            file_url = None

        citations.append({
            "id": f"c{idx}",
            "doc_name": doc_name,
            "section": section,          # combined section number + title
            "page_number": page_number,
            "preview_text": preview_text,
            "file_url": file_url,        #  FE needs this
            "bucket": bucket,            #  needed for highlight pipeline
            "object_key": object_key,    # needed for highlight pipeline
            "content_hash": content_hash # debugging + traceability
        })
        idx += 1

    return citations
