from qdrant_client import QdrantClient
from qdrant_client.http.models import Distance, VectorParams, PointStruct
from config import QDRANT_URL, QDRANT_COLLECTION
from metadata.postgres_client import save_chunk_metadata

client = QdrantClient(url=QDRANT_URL)

def ensure_collection(vector_size: int):
    collections = client.get_collections().collections
    if QDRANT_COLLECTION not in [c.name for c in collections]:
        client.create_collection(
            collection_name=QDRANT_COLLECTION,
            vectors_config=VectorParams(
                size=vector_size,
                distance=Distance.COSINE
            )
        )

def store_vectors(chunks):
    if not chunks:
        return

    ensure_collection(len(chunks[0]["vector"]))

    points = []

    for idx, chunk in enumerate(chunks):
        points.append(
            PointStruct(
                id=idx,
                vector=chunk["vector"],
                payload={
                    "document": chunk["metadata"]["document"],
                    "page": chunk["metadata"]["page"]
                }
            )
        )
        save_chunk_metadata(chunk, vector_id=idx)

    client.upsert(
        collection_name=QDRANT_COLLECTION,
        points=points
    )
