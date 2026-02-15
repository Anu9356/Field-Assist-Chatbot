# retrieval/reranker.py
import time
from typing import List, Dict, Any, Optional

import torch
from sentence_transformers import CrossEncoder

from api.logger import get_logger
from config import (
    RERANKER_MODEL,
    RERANKER_TOP_K,
    RERANKER_MIN_SCORE,
    RERANKER_BATCH_SIZE,
)

logger = get_logger("retrieval.reranker")

_reranker_model: Optional[CrossEncoder] = None
_reranker_device: Optional[str] = None


def get_reranker() -> CrossEncoder:
    global _reranker_model, _reranker_device

    if _reranker_model is not None:
        return _reranker_model

    start = time.perf_counter()

    if torch.cuda.is_available():
        device = "cuda"
    elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        device = "mps"
    else:
        device = "cpu"

    logger.info("Loading reranker", extra={"model": RERANKER_MODEL, "device": device})

    _reranker_model = CrossEncoder(RERANKER_MODEL, device=device, trust_remote_code=False)

    try:
        _reranker_device = str(_reranker_model.model.device)
    except Exception:
        _reranker_device = device

    logger.info("Reranker loaded", extra={"device": _reranker_device, "load_time_s": round(time.perf_counter() - start, 2)})
    return _reranker_model


def _build_rerank_text(chunk: Dict[str, Any]) -> str:
    payload = chunk.get("payload") or chunk.get("metadata") or {}
    text = (payload.get("text") or chunk.get("text") or "").strip()

    section = (payload.get("section_title") or "Unknown Section").strip()
    page_number = payload.get("page_number")
    total_pages = payload.get("total_pages")

    page_str = ""
    if page_number is not None and total_pages is not None:
        page_str = f"{page_number}/{total_pages}"
    elif page_number is not None:
        page_str = str(page_number)

    header_parts = []
    if section:
        header_parts.append(f"SECTION: {section}")
    if page_str:
        header_parts.append(f"PAGE: {page_str}")

    header = "\n".join(header_parts).strip()
    if header:
        return header + "\n\n" + text
    return text


def rerank(
    query: str,
    chunks: List[Dict[str, Any]],
    top_k: int = RERANKER_TOP_K,
    min_score_threshold: float = RERANKER_MIN_SCORE,
    batch_size: int = RERANKER_BATCH_SIZE,
    return_scores: bool = False,
    show_progress_bar: bool = False,
) -> List[Dict[str, Any]]:
    if not chunks:
        return []

    if not query or not query.strip():
        return chunks[:top_k]

    reranker = get_reranker()

    pairs = []
    kept_chunks = []

    for c in chunks:
        rerank_text = _build_rerank_text(c)
        if not rerank_text:
            continue

        if "payload" not in c or c["payload"] is None:
            c["payload"] = {}
        c["payload"]["text"] = (c["payload"].get("text") or c.get("text") or "").strip()

        pairs.append([query.strip(), rerank_text])
        kept_chunks.append(c)

    if not pairs:
        return []

    start = time.perf_counter()
    try:
        scores = reranker.predict(pairs, batch_size=batch_size, show_progress_bar=show_progress_bar)
        for s, c in zip(scores, kept_chunks):
          logger.info(f"RERANK SCORE: {float(s):.4f}")

        scored = list(zip([float(s) for s in scores], kept_chunks))
        scored.sort(key=lambda x: x[0], reverse=True)

        filtered = [(s, c) for (s, c) in scored if s >= min_score_threshold]
        filtered = filtered[:top_k]

        out = [c for (s, c) in filtered]
        if return_scores:
            for (s, c) in filtered:
                c["rerank_score"] = round(float(s), 4)

        logger.info(
            "Reranking done",
            extra={
                "input": len(chunks),
                "kept": len(kept_chunks),
                "returned": len(out),
                "time_s": round(time.perf_counter() - start, 2),
            },
        )

        return out

    except Exception:
        logger.error("Reranking failed", exc_info=True)
        return chunks[:top_k]
