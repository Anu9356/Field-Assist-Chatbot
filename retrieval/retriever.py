# retrieval/retriever.py
import time
from typing import List, Dict, Any, Optional
from metadata.postgres_client import _conn

from api.logger import get_logger
from vectorstore.qdrant_client import client as qdrant_client
from embeddings.hf_embeddings import embed_query
from config import QDRANT_COLLECTION

logger = get_logger("retrieval.retriever")

DEFAULT_SCORE_THRESHOLD = 0.10
DEFAULT_RETRIEVAL_LIMIT = 40


def _diversify_by_document(candidates: List[Dict[str, Any]], max_per_document: int) -> List[Dict[str, Any]]:
    if max_per_document <= 0:
        return candidates

    counts: Dict[str, int] = {}
    out: List[Dict[str, Any]] = []

    for c in candidates:
        payload = c.get("payload") or {}
        doc_id = (payload.get("object_key") or payload.get("doc_key") or payload.get("document_name") or "unknown").strip()
        counts.setdefault(doc_id, 0)

        if counts[doc_id] >= max_per_document:
            continue

        counts[doc_id] += 1
        out.append(c)

    return out

def hybrid_retrieve(
    query: str,
    limit: int = DEFAULT_RETRIEVAL_LIMIT,
    score_threshold: float = DEFAULT_SCORE_THRESHOLD,
    with_payload: bool = True,
    with_vectors: bool = False,
    query_filter: Optional[Dict] = None,
    diversify_by_document: bool = True,
    max_per_document: int = 2,           
) -> List[Dict[str, Any]]:

    if not query or not query.strip():
        logger.warning("Empty query passed to hybrid_retrieve, returning []")
        return []

    start_total = time.perf_counter()
    q = query.strip()

    log_extra = {"query_len": len(q), "limit": limit, "score_threshold": score_threshold}
    logger.info("Starting dense retrieval", extra=log_extra)

    try:
        t0 = time.perf_counter()
        query_vector = embed_query(q)
        embed_s = time.perf_counter() - t0

        if not query_vector or len(query_vector) < 64:
            logger.error("Query embedding invalid", extra={"embed_len": len(query_vector or [])})
            return []

        t1 = time.perf_counter()
        results = qdrant_client.search(
            collection_name=QDRANT_COLLECTION,
            query_vector=query_vector,
            limit=limit,
            with_payload=with_payload,
            with_vectors=with_vectors,
            query_filter=query_filter,
            score_threshold=score_threshold,
        )
        search_s = time.perf_counter() - t1

        candidates: List[Dict[str, Any]] = []
        for hit in results:
            payload = hit.payload or {}
            ch = (payload.get("content_hash") or "").strip()
            txt = (payload.get("text") or "").strip()
            if not ch:
                continue

            candidates.append(
                {
                    "content_hash": ch,
                    "vector_score": round(float(hit.score), 6),
                    "text": txt,
                    "payload": payload,
                    "metadata": payload,
                }
            )

        candidates = [c for c in candidates if c["content_hash"]]

                # --------------------------------------------------
        # 🔥 Relationship Graph Expansion
        # --------------------------------------------------
        
        # 🔥 Deduplicate after merge
        # --------------------------------------------------
        unique = {}
        for c in candidates:
            unique[c["content_hash"]] = c

        candidates = list(unique.values())



        if diversify_by_document:
            candidates = _diversify_by_document(candidates, max_per_document=max_per_document)

        logger.info(
            "Dense retrieval completed",
            extra={
                **log_extra,
                "embed_s": round(embed_s, 3),
                "search_s": round(search_s, 3),
                "returned": len(candidates),
                "total_s": round(time.perf_counter() - start_total, 3),
            },
        )

        return candidates

    except Exception:
        logger.exception("Retrieval failed", extra=log_extra)
        return []
