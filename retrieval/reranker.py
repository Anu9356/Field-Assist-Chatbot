# retrieval/reranker.py
import os
import time
from typing import List, Dict, Any, Optional, Tuple

import torch
from sentence_transformers import CrossEncoder
from retrieval.retriever import _looks_like_spec_query

from api.logger import get_logger
from config import (
    RERANKER_MODEL,
    RERANKER_TOP_K,
    RERANKER_BATCH_SIZE,
)

logger = get_logger("retrieval.reranker")

_reranker_model: Optional[CrossEncoder] = None
_reranker_device: Optional[str] = None

RERANKER_GAP_THRESHOLD = float(os.getenv("RERANKER_GAP_THRESHOLD", "3.0"))


def get_reranker() -> CrossEncoder:
    """Load and cache the cross-encoder reranker model."""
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

    logger.info(
        "Reranker loaded",
        extra={"device": _reranker_device, "load_time_s": round(time.perf_counter() - start, 2)},
    )
    return _reranker_model


def _build_rerank_text(chunk: Dict[str, Any]) -> str:
    """Build a rich text string for reranker scoring."""
    payload = chunk.get("payload") or chunk.get("metadata") or {}
    text = (payload.get("text") or chunk.get("text") or "").strip()

    if not text:
        return ""

    section     = (payload.get("section_title") or "").strip()
    page_number = payload.get("page_number")
    total_pages = payload.get("total_pages")

    page_str = ""
    if page_number is not None and total_pages is not None:
        page_str = f"{page_number}/{total_pages}"
    elif page_number is not None:
        page_str = str(page_number)

    header_parts = []
    if section and section not in ("Unknown Section", ""):
        header_parts.append(f"SECTION: {section}")
    if page_str:
        header_parts.append(f"PAGE: {page_str}")

    header = "\n".join(header_parts).strip()
    return (header + "\n\n" + text) if header else text


def rerank(
    query: str,
    chunks: List[Dict[str, Any]],
    top_k: int = RERANKER_TOP_K,
    min_score_threshold: float = -100.0,
    batch_size: int = RERANKER_BATCH_SIZE,
    return_scores: bool = False,
    show_progress_bar: bool = False,
    gap_threshold_override: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """
    Rerank chunks using cross-encoder scores.

    gap_threshold_override: if provided, overrides RERANKER_GAP_THRESHOLD.
        Pass 100.0 to effectively disable gap filtering (all chunks pass).
        Used by count/total queries which need all chunks for accurate counting.
    """
    if not chunks:
        return []
    if not query or not query.strip():
        return chunks[:top_k]

    reranker = get_reranker()

    pairs: List[List[str]] = []
    kept_chunks: List[Dict[str, Any]] = []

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
        raw_scores = reranker.predict(
            pairs,
            batch_size=batch_size,
            show_progress_bar=show_progress_bar,
        )

        scored: List[Tuple[float, Dict[str, Any]]] = sorted(
            zip([float(s) for s in raw_scores], kept_chunks),
            key=lambda x: x[0],
            reverse=True,
        )

        s_vals    = [s for s, _ in scored]
        top_score = s_vals[0] if s_vals else 0.0

        score_map = [
            {
                "doc":     (c.get("payload") or {}).get("object_key", "?"),
                "section": (c.get("payload") or {}).get("section_title", "?"),
                "score":   round(s, 3),
            }
            for s, c in scored
        ]
        logger.info("Reranker raw scores", extra={"scores": score_map})

        gap_threshold = gap_threshold_override if gap_threshold_override is not None \
                        else RERANKER_GAP_THRESHOLD
        gap_floor = top_score - gap_threshold

        # Only protect same-document chunks for procedure/manual queries
        # For tabular/xlsx queries, keep original strict gap filter
        # so the correct data source wins cleanly
        is_tabular_query = not _looks_like_spec_query(query)

        top_doc_id = (
            scored[0][1].get("payload", {}).get("document_id")
            or scored[0][1].get("payload", {}).get("object_key")
        ) if scored else None

        after_gap = []
        for s, c in scored:
            if s >= gap_floor:
                after_gap.append((s, c))
                continue
            # Same-document protection ONLY for non-tabular queries
            if not is_tabular_query and top_doc_id:
                chunk_doc_id = (
                    c.get("payload", {}).get("document_id")
                    or c.get("payload", {}).get("object_key")
                )
                if chunk_doc_id == top_doc_id:
                    after_gap.append((s, c))

        logger.info(
            "Gap filter",
            extra={
                "top_score":     round(top_score, 3),
                "gap_threshold": gap_threshold,
                "gap_floor":     round(gap_floor, 3),
                "before":        len(scored),
                "after":         len(after_gap),
                "override":      gap_threshold_override is not None,
            },
        )

        filtered = after_gap[:top_k]

        if not filtered:
            logger.warning(
                "Gap filter removed all results — returning single best chunk.",
                extra={"top_score": round(top_score, 3), "gap_threshold": gap_threshold},
            )
            filtered = scored[:1]

        out = [c for _, c in filtered]

        if return_scores:
            for s, c in filtered:
                c["rerank_score"] = round(float(s), 4)

        logger.info(
            "Reranking done",
            extra={
                "input":     len(chunks),
                "returned":  len(out),
                "top_score": round(top_score, 3),
                "gap_floor": round(gap_floor, 3),
                "time_s":    round(time.perf_counter() - start, 2),
            },
        )

        return out

    except Exception:
        logger.error("Reranking failed", exc_info=True)
        return chunks[:top_k]
