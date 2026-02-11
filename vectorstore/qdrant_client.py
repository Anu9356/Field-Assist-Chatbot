# vectorstore/qdrant_client.py
import uuid
from typing import List, Dict, Any

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct, PointIdsList
from config import QDRANT_URL, QDRANT_COLLECTION, VECTOR_DIM

client = QdrantClient(url=QDRANT_URL)

# Deterministic UUID namespace for stable IDs across runs
_QDRANT_NAMESPACE = uuid.UUID("12345678-1234-5678-1234-567812345678")


def _id_from_content_hash(content_hash: str) -> str:
    """
    Qdrant point IDs must be int or UUID.
    We convert content_hash -> deterministic UUID string.
    """
    return str(uuid.uuid5(_QDRANT_NAMESPACE, content_hash))


def ensure_collection():
    collections = client.get_collections().collections
    existing = {c.name for c in collections}

    if QDRANT_COLLECTION in existing:
        return

    client.create_collection(
        collection_name=QDRANT_COLLECTION,
        vectors_config=VectorParams(
            size=VECTOR_DIM,
            distance=Distance.COSINE
        )
    )


def store_vectors(chunks: List[Dict[str, Any]]):
    """
    chunks = [
        {
            "text": str,
            "embedding": list[float],
            "metadata": dict,
            "content_hash": str
        }
    ]
    """
    if not chunks:
        return

    ensure_collection()

    points: List[PointStruct] = []

    for chunk in chunks:
        content_hash = chunk["content_hash"]

        payload = {
            "text": chunk["text"],
            "content_hash": content_hash,  # ✅ keep true key here
            **chunk["metadata"],
        }

        points.append(
            PointStruct(
                id=_id_from_content_hash(content_hash),  # ✅ UUID, Qdrant-compatible
                vector=chunk["embedding"],
                payload=payload
            )
        )

    client.upsert(
        collection_name=QDRANT_COLLECTION,
        points=points,
        wait=True
    )


def delete_vectors(content_hashes: List[str]):
    if not content_hashes:
        return

    ids = [_id_from_content_hash(h) for h in content_hashes]

    client.delete(
        collection_name=QDRANT_COLLECTION,
        points_selector=PointIdsList(points=ids),
        wait=True
    )
