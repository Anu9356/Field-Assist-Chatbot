# embeddings/hf_embeddings.py
from typing import List

from api.logger import get_logger
from sentence_transformers import SentenceTransformer

from config import EMBEDDING_MODEL, EMBEDDING_BATCH_SIZE

logger = get_logger("embeddings.hf")

_model: SentenceTransformer | None = None


def get_model() -> SentenceTransformer:
    """Lazy-load and cache the sentence-transformer model."""
    global _model
    if _model is not None:
        return _model

    try:
        logger.info(f"Loading embedding model (CPU): {EMBEDDING_MODEL}")
        _model = SentenceTransformer(EMBEDDING_MODEL, device="cpu")
        return _model
    except Exception as e:
        logger.exception("Failed to load embedding model")
        raise RuntimeError(f"Cannot load embedding model: {EMBEDDING_MODEL}") from e


def embed_texts(texts: List[str]) -> List[List[float]]:
    """Embed a list of texts into normalized vectors."""
    if not texts:
        return []

    model = get_model()
    vectors = model.encode(
        texts,
        batch_size=EMBEDDING_BATCH_SIZE,
        show_progress_bar=False,
        normalize_embeddings=True,
    )
    return vectors.tolist()


def embed_query(query: str) -> List[float]:
    """Embed a single query string into a normalized vector."""
    query = (query or "").strip()
    if not query:
        raise ValueError("Query is empty")

    model = get_model()
    vec = model.encode(
        [query],
        batch_size=1,
        show_progress_bar=False,
        normalize_embeddings=True,
    )
    return vec[0].tolist()
