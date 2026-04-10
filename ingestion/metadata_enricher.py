# ingestion/metadata_enricher.py
import hashlib
import time
from typing import List, Dict, Any, Optional

from api.logger import get_logger

logger = get_logger("ingestion.metadata_enricher")


def compute_content_hash(text: str) -> str:
    """Compute a SHA-256 hash for chunk content with empty-text guard."""
    if not text or not text.strip():
        logger.warning("Empty text passed to hash function; returning zero hash")
        return "0" * 64

    try:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()
    except Exception as e:
        logger.error("Failed to compute content hash", exc_info=True)
        raise ValueError("Hash computation failed") from e


def enrich(
    chunks: List[Dict[str, Any]],
    document_name: str,
    bucket: str,
    object_key: str,
    include_metadata_in_hash: bool = False,
    source_type: str = "unknown",
    ingestion_timestamp: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Attach metadata and content hashes to a list of text chunks."""
    if not chunks:
        logger.warning("Enrich called with empty chunks list")
        return chunks

    start = time.perf_counter()
    log_extra_base = {
        "document_name": document_name,
        "bucket": bucket,
        "object_key": object_key,
        "chunk_count": len(chunks),
    }

    logger.info("Starting metadata enrichment", extra=log_extra_base)

    if ingestion_timestamp is None:
        ingestion_timestamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    valid_chunks = 0
    failed_chunks = 0

    for idx, chunk in enumerate(chunks):
        if "text" not in chunk or not isinstance(chunk["text"], str):
            logger.warning("Skipping malformed chunk", extra={**log_extra_base, "chunk_index": idx})
            failed_chunks += 1
            continue

        try:
            text = chunk["text"].strip()
            metadata = {
                "document": document_name,
                "bucket": bucket,
                "object_key": object_key,
                "page": chunk.get("page", 1),
                "start_line": chunk.get("start_line", 1),
                "chunk_id": chunk.get("chunk_id"),
                "source_type": source_type,
                "ingested_at": ingestion_timestamp,
                "text_length_chars": len(text),
            }

            hash_input = text
            if include_metadata_in_hash:
                import json
                meta_str = json.dumps(metadata, sort_keys=True)
                hash_input = text + "\x00" + meta_str

            chunk["content_hash"] = compute_content_hash(hash_input)
            chunk["metadata"] = metadata
            valid_chunks += 1

        except Exception:
            logger.error("Failed to enrich chunk", exc_info=True, extra={**log_extra_base, "chunk_index": idx})
            failed_chunks += 1

    duration = time.perf_counter() - start
    logger.info(
        "Metadata enrichment completed",
        extra={**log_extra_base, "valid": valid_chunks, "failed": failed_chunks, "duration_s": round(duration, 3)},
    )

    if failed_chunks > 0 and valid_chunks == 0:
        raise RuntimeError("All chunks failed metadata enrichment")

    return chunks
