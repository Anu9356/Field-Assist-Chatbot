# retrieval/reranker.py
import time
from typing import List, Dict, Any, Optional
import torch

from sentence_transformers import CrossEncoder
from api.logger import get_logger

# ─── Import config values ───────────────────────────────────────────────
from config import (
    RERANKER_MODEL,
    RERANKER_TOP_K,
    RERANKER_MIN_SCORE,
    RERANKER_BATCH_SIZE
)

logger = get_logger("retrieval.reranker")

# Global singleton
_reranker_model: Optional[CrossEncoder] = None
_reranker_device: Optional[str] = None
_model_load_time: float = 0.0


def get_reranker() -> CrossEncoder:
    global _reranker_model, _reranker_device, _model_load_time

    if _reranker_model is not None:
        return _reranker_model

    start = time.perf_counter()
    try:
        logger.info(f"Loading reranker: {RERANKER_MODEL}")
        
        # Determine device
        if torch.cuda.is_available():
            device = "cuda"
        elif torch.backends.mps.is_available():
            device = "mps"
        else:
            device = "cpu"
        
        _reranker_model = CrossEncoder(
            RERANKER_MODEL,
            device=device,
            trust_remote_code=False
        )
        
        # FIX: Access device through the model's underlying transformer model
        # CrossEncoder stores the device in model.model.device (the transformer model)
        try:
            _reranker_device = str(_reranker_model.model.device)
        except AttributeError:
            # Fallback if structure is different
            _reranker_device = device
        
        _model_load_time = time.perf_counter() - start

        logger.info(
            "Reranker loaded | device=%s | time=%.2fs",
            _reranker_device,
            _model_load_time
        )
        return _reranker_model

    except Exception as e:
        logger.error("Failed to load reranker model", exc_info=True)
        raise RuntimeError(f"Cannot load {RERANKER_MODEL}") from e


def rerank(
    query: str,
    chunks: List[Dict[str, Any]],
    top_k: int = RERANKER_TOP_K,                  # ← from config
    min_score_threshold: float = RERANKER_MIN_SCORE,  # ← from config
    batch_size: int = RERANKER_BATCH_SIZE,        # ← from config
    return_scores: bool = False,
    show_progress_bar: bool = False
) -> List[Dict[str, Any]]:
    """
    Rerank chunks using cross-encoder.
    Uses config defaults for top_k, min_score, batch_size.
    """
    if not chunks:
        return []

    if not query.strip():
        logger.warning("Empty query → returning first top_k chunks")
        return chunks[:top_k]

    reranker = get_reranker()

    # Filter empty texts
    valid_pairs = []
    valid_chunks = []

    for chunk in chunks:
        text = (
            (chunk.get("payload") or {}).get("text")
            or (chunk.get("metadata") or {}).get("text")
            or chunk.get("text")
            or ""
        ).strip()
        if text:
            valid_pairs.append([query, text])
            # also normalize so downstream always has payload.text
            if "payload" not in chunk:
                chunk["payload"] = {}
            chunk["payload"]["text"] = text
            valid_chunks.append(chunk)

    if not valid_pairs:
        logger.warning("No non-empty chunks for reranking")
        return []

    try:
        start = time.perf_counter()

        scores = reranker.predict(
            valid_pairs,
            batch_size=batch_size,
            show_progress_bar=show_progress_bar
        )

        # Pair scores with chunks and sort descending
        scored = list(zip(scores, valid_chunks))
        scored.sort(key=lambda x: x[0], reverse=True)

        # Apply threshold and limit to top_k
        filtered = [
            chunk for score, chunk in scored
            if score >= min_score_threshold
        ][:top_k]

        duration = time.perf_counter() - start

        if return_scores:
            for chunk, (score, _) in zip(filtered, scored):
                chunk["rerank_score"] = round(float(score), 4)

        logger.info(
            "Reranking done | candidates=%d → returned=%d | time=%.2fs",
            len(chunks),
            len(filtered),
            duration
        )

        return filtered

    except Exception as e:
        logger.error("Reranking failed", exc_info=True)
        # Fallback: return original top_k
        return chunks[:top_k]