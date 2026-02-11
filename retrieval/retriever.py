# retrieval/retriever.py
import time
from typing import List, Dict, Any, Optional

from api.logger import get_logger
from vectorstore.qdrant_client import client as qdrant_client
from embeddings.hf_embeddings import embed_query
from config import QDRANT_COLLECTION

logger = get_logger("retrieval.retriever")

DEFAULT_SCORE_THRESHOLD = 0.25
DEFAULT_RETRIEVAL_LIMIT = 15


def hybrid_retrieve(
    query: str,
    limit: int = DEFAULT_RETRIEVAL_LIMIT,
    score_threshold: float = DEFAULT_SCORE_THRESHOLD,
    with_payload: bool = True,
    with_vectors: bool = False,
    query_filter: Optional[Dict] = None,
) -> List[Dict[str, Any]]:
    if not query or not query.strip():
        logger.warning("Empty query passed to hybrid_retrieve → returning []")
        return []

    start_total = time.perf_counter()
    log_extra = {
        "query_length": len(query),
        "query_preview": query[:100] + "..." if len(query) > 100 else query,
        "limit": limit,
        "score_threshold": score_threshold
    }

    logger.info("Starting dense retrieval", extra=log_extra)

    try:
        embed_start = time.perf_counter()
        query_vector = embed_query(query.strip())
        embed_duration = time.perf_counter() - embed_start
        log_extra["embed_time_s"] = round(embed_duration, 3)

        if not query_vector or len(query_vector) < 100:
            logger.error("Query embedding returned invalid vector", extra=log_extra)
            return []

        search_start = time.perf_counter()
        results = qdrant_client.search(
            collection_name=QDRANT_COLLECTION,
            query_vector=query_vector,
            limit=limit,
            with_payload=with_payload,
            with_vectors=with_vectors,
            query_filter=query_filter,
            score_threshold=score_threshold
        )
        search_duration = time.perf_counter() - search_start

        log_extra["raw_results_count"] = len(results)
        log_extra["search_time_s"] = round(search_duration, 3)

        candidates: List[Dict[str, Any]] = []

        for hit in results:
            payload = hit.payload or {}

            # IMPORTANT: content_hash comes from payload (sha key)
            ch = (payload.get("content_hash") or "").strip()
            candidates.append({
                "content_hash": ch,
                "score": round(float(hit.score), 4),
                "text": (payload.get("text") or "").strip(),
                "payload": payload,          #  IMPORTANT (rag_chain expects this)
                "metadata": payload,         # optional backward compatibility
            })

            
        total_duration = time.perf_counter() - start_total
        logger.info(
            "Dense retrieval completed | candidates=%d | time=%.3fs",
            len(candidates),
            total_duration,
            extra={
                **log_extra,
                "total_time_s": round(total_duration, 3),
                "best_score": round(candidates[0]["score"], 3) if candidates else None
            }
        )

        # Filter out any missing content_hash (shouldn’t happen, but safe)
        return [c for c in candidates if c["content_hash"]]

    except Exception as e:
        total_duration = time.perf_counter() - start_total
        logger.error(
            "Retrieval failed",
            exc_info=True,
            extra={**log_extra, "total_time_s": round(total_duration, 3), "error_type": type(e).__name__}
        )
        return []
