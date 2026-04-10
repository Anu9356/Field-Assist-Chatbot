# vectorstore/qdrant_client.py
import uuid
from typing import List, Dict, Any, Optional, Tuple

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    VectorParams,
    PointStruct,
    PointIdsList,
    Filter,
    FieldCondition,
    MatchValue,
    MatchAny,
)

# Optimizer config typing differs across client versions; handle safely.
try:
    from qdrant_client.models import OptimizersConfigDiff  # type: ignore
except Exception:
    OptimizersConfigDiff = None  # type: ignore

from config import (
    QDRANT_URL,
    QDRANT_COLLECTION,
    VECTOR_DIM,
    QDRANT_VACUUM_MIN_VECTOR_NUMBER,
    QDRANT_DELETED_THRESHOLD,
)

client = QdrantClient(url=QDRANT_URL)

_QDRANT_NAMESPACE = uuid.UUID("12345678-1234-5678-1234-567812345678")


def _id_from_content_hash(content_hash: str) -> str:
    """Derive a stable UUID for a content hash."""
    return str(uuid.uuid5(_QDRANT_NAMESPACE, content_hash))


def ensure_collection() -> None:
    """Ensure the Qdrant collection exists and tune optimizers if supported."""
    collections = client.get_collections().collections
    existing = {c.name for c in collections}

    if QDRANT_COLLECTION not in existing:
        client.create_collection(
            collection_name=QDRANT_COLLECTION,
            vectors_config=VectorParams(size=VECTOR_DIM, distance=Distance.COSINE),
        )

    vacuum_min = QDRANT_VACUUM_MIN_VECTOR_NUMBER
    deleted_threshold = QDRANT_DELETED_THRESHOLD

    # Optimizer config API/typing differs across qdrant-client versions.
    # This must never break startup/ingestion.
    try:
        if OptimizersConfigDiff is not None:
            cfg_obj = OptimizersConfigDiff(
                vacuum_min_vector_number=vacuum_min,
                deleted_threshold=deleted_threshold,
            )
        else:
            cfg_obj = {
                "vacuum_min_vector_number": vacuum_min,
                "deleted_threshold": deleted_threshold,
            }

        # Some versions use `optimizers_config`, some accept `optimizer_config`.
        try:
            client.update_collection(
                collection_name=QDRANT_COLLECTION,
                optimizers_config=cfg_obj,  # type: ignore
            )
        except TypeError:
            client.update_collection(
                collection_name=QDRANT_COLLECTION,
                optimizer_config=cfg_obj,  # type: ignore
            )
    except Exception:
        # Do not fail startup if optimizer tuning is unsupported
        pass


def store_vectors(chunks: List[Dict[str, Any]]) -> None:
    """Upsert embedded chunks into Qdrant."""
    if not chunks:
        return

    ensure_collection()

    points: List[PointStruct] = []
    for chunk in chunks:
        content_hash = chunk["content_hash"]
        payload = {
            "text": chunk["text"],
            "content_hash": content_hash,
            **chunk["metadata"],
        }
        points.append(
            PointStruct(
                id=_id_from_content_hash(content_hash),
                vector=chunk["embedding"],
                payload=payload,
            )
        )

    client.upsert(collection_name=QDRANT_COLLECTION, points=points, wait=True)


def delete_vectors(content_hashes: List[str]) -> None:
    """Delete vectors by content hashes."""
    if not content_hashes:
        return

    ids = [_id_from_content_hash(h) for h in content_hashes]
    client.delete(
        collection_name=QDRANT_COLLECTION,
        points_selector=PointIdsList(points=ids),
        wait=True,
    )


def delete_vectors_by_hashes_filter(content_hashes: List[str]) -> None:
    """Delete vectors using a payload filter on content_hash."""
    if not content_hashes:
        return

    flt = Filter(
        must=[FieldCondition(key="content_hash", match=MatchAny(any=content_hashes))]
    )

    client.delete(
        collection_name=QDRANT_COLLECTION,
        points_selector=flt,
        wait=True,
    )


def delete_vectors_robust(content_hashes: List[str]) -> None:
    """Attempt vector deletion using multiple strategies."""
    if not content_hashes:
        return

    try:
        delete_vectors(content_hashes)
    except Exception:
        pass

    try:
        delete_vectors_by_hashes_filter(content_hashes)
    except Exception:
        pass


def delete_vectors_by_object_key(object_key: str) -> int:
    """
    Deletes all vectors for a document by object_key.

    Important:
    - This function intentionally DOES NOT call Qdrant count().
      Counting triggers /points/count and adds latency.
    - Returns 0 for backward compatibility with older callers that expect int.
    """
    if not object_key:
        return 0

    ensure_collection()

    flt = Filter(
        must=[FieldCondition(key="object_key", match=MatchValue(value=object_key))]
    )

    client.delete(
        collection_name=QDRANT_COLLECTION,
        points_selector=flt,
        wait=True,
    )

    return 0


def sample_point_for_document(
    document_id: str,
    with_vectors: bool = False
) -> Optional[Dict[str, Any]]:
    """Return one sample point for a document id."""
    if not document_id:
        return None

    flt = Filter(
        must=[FieldCondition(key="document_id", match=MatchValue(value=document_id))]
    )

    points, _ = client.scroll(
        collection_name=QDRANT_COLLECTION,
        scroll_filter=flt,
        limit=1,
        with_payload=True,
        with_vectors=with_vectors,
    )
    if not points:
        return None

    p = points[0]
    out: Dict[str, Any] = {"id": str(p.id), "payload": p.payload or {}}

    if with_vectors:
        vec = p.vector
        if isinstance(vec, dict):
            first = next(iter(vec.values())) if vec else None
            out["vector_dim"] = len(first) if first else 0
            out["vector_head"] = first[:8] if first else []
        else:
            out["vector_dim"] = len(vec) if vec else 0
            out["vector_head"] = vec[:8] if vec else []

    return out


def list_documents_summary(limit_docs: int = 200) -> List[Dict[str, Any]]:
    """
    Returns a lightweight list of distinct documents found in Qdrant payloads.
    Important:
    - Does NOT call count() per document (removes /points/count spam and latency).
    """
    ensure_collection()

    seen: Dict[str, Dict[str, Any]] = {}
    next_offset = None

    while True:
        points, next_offset = client.scroll(
            collection_name=QDRANT_COLLECTION,
            limit=256,
            offset=next_offset,
            with_payload=True,
            with_vectors=False,
        )

        if not points:
            break

        for p in points:
            payload = p.payload or {}
            doc_id = payload.get("document_id")
            if not doc_id or doc_id in seen:
                continue

            seen[doc_id] = {
                "document_id": doc_id,
                "document_name": payload.get("document"),
                "document_file_name": payload.get("document_file_name"),
                "bucket": payload.get("bucket"),
                "object_key": payload.get("object_key"),
                "total_pages": payload.get("total_pages"),
                "vector_dim": VECTOR_DIM,
            }

            if len(seen) >= limit_docs:
                break

        if len(seen) >= limit_docs or next_offset is None:
            break

    summaries = list(seen.values())
    summaries.sort(key=lambda x: (x.get("document_name") or ""))
    return summaries
