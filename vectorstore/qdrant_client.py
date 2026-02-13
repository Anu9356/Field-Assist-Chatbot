# vectorstore/qdrant_client.py
import uuid
import os 
from typing import List, Dict, Any, Optional
from qdrant_client.models import MatchAny

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, VectorParams, PointStruct, PointIdsList,
    Filter, FieldCondition, MatchValue
)

from config import QDRANT_URL, QDRANT_COLLECTION, VECTOR_DIM,QDRANT_VACUUM_MIN_VECTOR_NUMBER,QDRANT_DELETED_THRESHOLD

client = QdrantClient(url=QDRANT_URL)
from qdrant_client.models import Filter, FieldCondition, MatchValue
_QDRANT_NAMESPACE = uuid.UUID("12345678-1234-5678-1234-567812345678")


def _id_from_content_hash(content_hash: str) -> str:
    return str(uuid.uuid5(_QDRANT_NAMESPACE, content_hash))

def ensure_collection():
    collections = client.get_collections().collections
    existing = {c.name for c in collections}

    if QDRANT_COLLECTION not in existing:
        client.create_collection(
            collection_name=QDRANT_COLLECTION,
            vectors_config=VectorParams(size=VECTOR_DIM, distance=Distance.COSINE),
        )

    # Always enforce optimizer config automatically (even if collection already exists)
    vacuum_min = QDRANT_VACUUM_MIN_VECTOR_NUMBER
    deleted_threshold = QDRANT_DELETED_THRESHOLD

    client.update_collection(
        collection_name=QDRANT_COLLECTION,
        optimizer_config={
            "vacuum_min_vector_number": vacuum_min,
            "deleted_threshold": deleted_threshold,
        },
    )


def store_vectors(chunks: List[Dict[str, Any]]):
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


def delete_vectors(content_hashes: List[str]):
    if not content_hashes:
        return
    ids = [_id_from_content_hash(h) for h in content_hashes]
    client.delete(
        collection_name=QDRANT_COLLECTION,
        points_selector=PointIdsList(points=ids),
        wait=True,
    )

def delete_vectors_by_hashes_filter(content_hashes: List[str]) -> None:
    """
    Deletes points by payload filter: content_hash IN [...]
    Works even if point IDs are not derived from content_hash.
    """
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
    """
    Best deletion: try by deterministic IDs (fast), then also by payload filter (safe).
    This covers legacy vectors that were inserted with a different ID scheme.
    """
    if not content_hashes:
        return

    # 1) Delete by deterministic UUID5 ids
    try:
        delete_vectors(content_hashes)
    except Exception:
        pass

    # 2) Delete by payload filter (legacy-safe)
    try:
        delete_vectors_by_hashes_filter(content_hashes)
    except Exception:
        pass


def delete_vectors_by_object_key(object_key: str) -> int:
    """
    Deletes all vectors for a document by object_key.
    Useful if you want "delete everything for file" regardless of hashes.
    """
    flt = Filter(
        must=[FieldCondition(key="object_key", match=MatchValue(value=object_key))]
    )
    client.delete(
        collection_name=QDRANT_COLLECTION,
        points_selector=flt,
        wait=True,
    )
    # Best-effort count after delete
    res = client.count(collection_name=QDRANT_COLLECTION, count_filter=flt, exact=True)
    return int(res.count or 0)

# -------------------------
# New: per-document helpers
# -------------------------

def count_vectors_by_document_id(document_id: str) -> int:
    flt = Filter(
        must=[FieldCondition(key="document_id", match=MatchValue(value=document_id))]
    )
    res = client.count(collection_name=QDRANT_COLLECTION, count_filter=flt, exact=True)
    return int(res.count or 0)


def sample_point_for_document(document_id: str, with_vectors: bool = False) -> Optional[Dict[str, Any]]:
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
    out = {
        "id": str(p.id),
        "payload": p.payload or {},
    }
    if with_vectors:
        # "vector" may be dict (named vectors) or list
        vec = p.vector
        if isinstance(vec, dict):
            # pick first named vector
            first = next(iter(vec.values())) if vec else None
            out["vector_dim"] = len(first) if first else 0
            out["vector_head"] = first[:8] if first else []
        else:
            out["vector_dim"] = len(vec) if vec else 0
            out["vector_head"] = vec[:8] if vec else []
    return out


def list_documents_summary(limit_docs: int = 200) -> List[Dict[str, Any]]:
    """
    Best-effort doc list: scroll payloads and dedupe by document_id.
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
            if not doc_id:
                continue
            if doc_id in seen:
                continue

            seen[doc_id] = {
                "document_id": doc_id,
                "document_name": payload.get("document"),
                "document_file_name": payload.get("document_file_name"),
                "bucket": payload.get("bucket"),
                "object_key": payload.get("object_key"),
                "total_pages": payload.get("total_pages"),
            }

            if len(seen) >= limit_docs:
                break

        if len(seen) >= limit_docs or next_offset is None:
            break

    # add vector counts (one count call per document_id)
    summaries: List[Dict[str, Any]] = []
    for doc_id, info in seen.items():
        count = count_vectors_by_document_id(doc_id)
        info["vector_count"] = count
        info["vector_dim"] = VECTOR_DIM
        summaries.append(info)

    # sort by name for readability
    summaries.sort(key=lambda x: (x.get("document_name") or ""))
    return summaries
