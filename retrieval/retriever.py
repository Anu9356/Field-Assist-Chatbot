# retrieval/retriever.py
import time
from typing import List, Dict, Any, Optional
from metadata.postgres_client import _conn

from api.logger import get_logger
from vectorstore.qdrant_client import client as qdrant_client
from embeddings.hf_embeddings import embed_query
from config import QDRANT_COLLECTION

logger = get_logger("retrieval.retriever")

DEFAULT_SCORE_THRESHOLD = 0.25
DEFAULT_RETRIEVAL_LIMIT = 15


def _diversify_by_document(candidates: List[Dict[str, Any]], max_per_document: int) -> List[Dict[str, Any]]:
    if max_per_document <= 0:
        return candidates

    counts: Dict[str, int] = {}
    out: List[Dict[str, Any]] = []

    for c in candidates:
        payload = c.get("payload") or {}
        doc_id = (payload.get("document_id") or payload.get("document") or payload.get("document_name") or "unknown").strip()
        counts.setdefault(doc_id, 0)

        if counts[doc_id] >= max_per_document:
            continue

        counts[doc_id] += 1
        out.append(c)

    return out

def _expand_via_relationship_graph(
    base_candidates: List[Dict[str, Any]],
    graph_depth: int = 1,
    graph_limit: int = 20,
) -> List[str]:
    """
    Given initial retrieved candidates, expand via document_relationships
    and return additional document_ids to search in vector DB.
    """

    base_doc_ids = {
        (c.get("payload") or {}).get("document_id")
        for c in base_candidates
        if (c.get("payload") or {}).get("document_id")
    }

    if not base_doc_ids:
        return []

    expanded_doc_ids = set()

    with _conn() as conn:
        with conn.cursor() as cur:

            cur.execute(
                """
                SELECT DISTINCT target_document_id
                FROM document_relationships
                WHERE source_document_id = ANY(%s)
                LIMIT %s;
                """,
                (list(base_doc_ids), graph_limit),
            )

            rows = cur.fetchall()
            for row in rows:
                expanded_doc_ids.add(row[0])

    # Remove already retrieved docs
    expanded_doc_ids -= base_doc_ids

    return list(expanded_doc_ids)

def hybrid_retrieve(
    query: str,
    limit: int = DEFAULT_RETRIEVAL_LIMIT,
    score_threshold: float = DEFAULT_SCORE_THRESHOLD,
    with_payload: bool = True,
    with_vectors: bool = False,
    query_filter: Optional[Dict] = None,
    diversify_by_document: bool = True,
    max_per_document: int = 4,
    enable_graph_expansion: bool = False,

    graph_limit: int = 20,             
) -> List[Dict[str, Any]]:

    if not query or not query.strip():
        logger.warning("Empty query passed to hybrid_retrieve, returning []")
        return []

    start_total = time.perf_counter()
    log_extra = {
        "query_length": len(query),
        "query_preview": query[:100] + "..." if len(query) > 100 else query,
        "limit": limit,
        "score_threshold": score_threshold,
    }

    logger.info("Starting dense retrieval", extra=log_extra)

    try:
        embed_start = time.perf_counter()
        query_vector = embed_query(query.strip())
        log_extra["embed_time_s"] = round(time.perf_counter() - embed_start, 3)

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
            score_threshold=score_threshold,
        )
        log_extra["search_time_s"] = round(time.perf_counter() - search_start, 3)
        log_extra["raw_results_count"] = len(results)

        candidates: List[Dict[str, Any]] = []
        for hit in results:
            payload = hit.payload or {}
            ch = (payload.get("content_hash") or "").strip()
            candidates.append({
                "content_hash": ch,
                "score": round(float(hit.score), 4),
                "text": (payload.get("text") or "").strip(),
                "payload": payload,
                "metadata": payload,
            })

        candidates = [c for c in candidates if c["content_hash"]]

                # --------------------------------------------------
        # 🔥 Relationship Graph Expansion
        # --------------------------------------------------
        if enable_graph_expansion and candidates:
            logger.info("Graph expansion enabled")

            expanded_doc_ids = _expand_via_relationship_graph(
                base_candidates=candidates,
                graph_limit=graph_limit,
            )

            if expanded_doc_ids:
                logger.info(
                    f"Graph expansion found {len(expanded_doc_ids)} related documents"
                )

                # Retrieve chunks from related documents
                graph_results = qdrant_client.search(
                    collection_name=QDRANT_COLLECTION,
                    query_vector=query_vector,
                    limit=limit,
                    with_payload=with_payload,
                    with_vectors=with_vectors,
                    query_filter={
                        "must": [
                            {
                                "key": "document_id",
                                "match": {"any": expanded_doc_ids},
                            }
                        ]
                    },
                    score_threshold=score_threshold,
                )

                for hit in graph_results:
                    payload = hit.payload or {}
                    ch = (payload.get("content_hash") or "").strip()

                    candidates.append({
                        "content_hash": ch,
                        "score": round(float(hit.score), 4),
                        "text": (payload.get("text") or "").strip(),
                        "payload": payload,
                        "metadata": payload,
                        "from_graph": True,   # 🔥 Mark graph sourced
                    })
                # --------------------------------------------------
        # 🔥 Deduplicate after merge
        # --------------------------------------------------
        unique = {}
        for c in candidates:
            unique[c["content_hash"]] = c

        candidates = list(unique.values())



        if diversify_by_document:
            candidates = _diversify_by_document(candidates, max_per_document=max_per_document)

        total_duration = time.perf_counter() - start_total
        logger.info(
            "Dense retrieval completed | candidates=%d | time=%.3fs",
            len(candidates),
            total_duration,
            extra={**log_extra, "total_time_s": round(total_duration, 3)},
        )

        return candidates

    except Exception:
        total_duration = time.perf_counter() - start_total
        logger.error("Retrieval failed", exc_info=True, extra={**log_extra, "total_time_s": round(total_duration, 3)})
        return []
