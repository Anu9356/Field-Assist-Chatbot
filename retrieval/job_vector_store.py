from typing import List, Dict, Any
import json

from qdrant_client.models import VectorParams, Distance, PointStruct

from vectorstore.qdrant_client import client  # ✅ reuse existing client

COLLECTION_NAME = "job_history_embeddings"


def create_collection_if_not_exists(vector_size: int) -> None:
    """
    Create collection only once (safe across restarts)
    """

    collections = client.get_collections().collections
    existing = {c.name for c in collections}

    if COLLECTION_NAME not in existing:
        client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=VectorParams(
                size=vector_size,
                distance=Distance.COSINE,
            ),
        )
        print(f"[Qdrant] Created collection: {COLLECTION_NAME}")


def upsert_job_vectors(jobs: List[Dict[str, Any]]) -> None:
    """
    Store job embeddings in Qdrant
    """

    if not jobs:
        return

    # Ensure collection exists
    create_collection_if_not_exists(len(jobs[0]["vector"]))

    print("DEBUG SAMPLE JOB:", jobs[0])

    points: List[PointStruct] = []

    for job in jobs:
       points.append(
        PointStruct(
            id=str(job["id"]),
            vector=list(job["vector"]),
            payload={k: str(v) if v is not None else "" for k, v in job["payload"].items()}
        )
    )
    
   

    print("\n===== DEBUG POINT =====")
    print("ID:", jobs[0]["id"], type(jobs[0]["id"]))
    print("VECTOR TYPE:", type(jobs[0]["vector"]))
    print("VECTOR LENGTH:", len(jobs[0]["vector"]))
    print("VECTOR SAMPLE:", jobs[0]["vector"][:5])
    print("PAYLOAD:", json.dumps(jobs[0]["payload"], indent=2))
    print("======================\n")
    client.upsert(
        collection_name=COLLECTION_NAME,
        points=points,
        wait=True,
    )

    print(f"[Qdrant] Stored {len(points)} job vectors")