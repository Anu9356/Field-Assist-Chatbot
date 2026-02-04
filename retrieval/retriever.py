from sentence_transformers import SentenceTransformer
from qdrant_client import QdrantClient
from config import QDRANT_COLLECTION, QDRANT_URL, EMBEDDING_MODEL

client = QdrantClient(url=QDRANT_URL)
model = SentenceTransformer(EMBEDDING_MODEL)

def retrieve(query):
    q_vector = model.encode(query)
    results = client.search(QDRANT_COLLECTION, q_vector, limit=5)
    return results
