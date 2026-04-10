# retrieval/visual_retriever.py
"""
ST-4.1.4 – Retrieve the most relevant diagram/schematic pages for a query.

Pipeline:
  1. Extract equipment IDs + diagram type from query (uses ST-4.1.2 helpers)
  2. Query diagram_index (Postgres) by equipment tag + diagram type
  3. Fallback: semantic Qdrant search filtered by is_diagram_page=true
  4. Generate presigned MinIO URLs for each result page
  5. Return structured results with citations and 'not found' suggestions
"""
from __future__ import annotations

import re
import time
from datetime import timedelta
from typing import Any, Dict, List, Optional

from api.logger import get_logger
from config import MINIO_BUCKET, QDRANT_COLLECTION
from embeddings.hf_embeddings import embed_query
from ingestion.minio_client import minio_client  # kept for fallback
from metadata.diagram_store import (
    get_all_diagram_pages_for_document,
    search_diagram_pages,
)
from rag.query_intent import extract_visual_entities, VisualEntityResult
from vectorstore.qdrant_client import client as qdrant_client

logger = get_logger("retrieval.visual_retriever")

# Presigned URL validity
_PRESIGNED_EXPIRY = timedelta(hours=2)

# Max pages returned to the frontend
_MAX_RESULTS = 3


# ──────────────────────────────────────────────────────────────
# Presigned URL helper
# ──────────────────────────────────────────────────────────────

def _presigned_url(bucket: str, object_key: str, page_number: Optional[int] = None) -> Optional[str]:
    """
    Return a FastAPI proxy URL pointing to a single extracted PDF page.
    /proxy/page?bucket=...&key=...&page=N  →  exact diagram page, no navigation needed.
    Falls back to /proxy/file if no page number given.
    """
    if not object_key:
        return None
    b = bucket or MINIO_BUCKET
    from urllib.parse import quote
    qb = quote(b)
    qk = quote(object_key)
    if page_number and page_number >= 1:
        return f"/proxy/page?bucket={qb}&key={qk}&page={page_number}"
    return f"/proxy/file?bucket={qb}&key={qk}"


# ──────────────────────────────────────────────────────────────
# Qdrant semantic fallback  (ST-4.1.4)
# ──────────────────────────────────────────────────────────────

def _qdrant_diagram_fallback(
    query: str,
    limit: int = _MAX_RESULTS * 3,
) -> List[Dict[str, Any]]:
    """
    Semantic search in Qdrant filtered to chunks where is_diagram_page=true.
    Returns raw payload dicts.
    """
    try:
        vec = embed_query(query)
        if not vec:
            return []
        results = qdrant_client.search(
            collection_name=QDRANT_COLLECTION,
            query_vector=vec,
            limit=limit,
            with_payload=True,
            query_filter={
                "must": [
                    {"key": "is_diagram_page", "match": {"value": True}}
                ]
            },
            score_threshold=0.05,
        )
        out = []
        for hit in results:
            payload = hit.payload or {}
            out.append({
                "document_id":   payload.get("document_id"),
                "document_name": payload.get("document_name") or payload.get("object_key"),
                "bucket":        payload.get("bucket", MINIO_BUCKET),
                "object_key":    payload.get("object_key"),
                "page_number":   payload.get("page_number"),
                "diagram_types": payload.get("diagram_types") or [],
                "equipment_tags": payload.get("equipment_tags") or [],
                "section_title": payload.get("section_title"),
                "has_images":    payload.get("has_images", True),
                "score":         round(float(hit.score), 4),
            })
        return out
    except Exception:
        logger.exception("Qdrant diagram fallback failed")
        return []


# ──────────────────────────────────────────────────────────────
# Main public function
# ──────────────────────────────────────────────────────────────

def retrieve_visual_content(query: str) -> Dict[str, Any]:
    """
    ST-4.1.4  Main entry-point for visual/diagram queries.

    Returns:
    {
        "needs_clarification": bool,
        "clarification_question": str | None,
        "results": [
            {
                "doc_name": str,
                "page_number": int,
                "section_title": str,
                "diagram_types": [...],
                "equipment_tags": [...],
                "presigned_url": str | None,   # view in browser
                "object_key": str,
                "bucket": str,
                "citation": "EquipmentManual.pdf, p.7"
            },
            ...
        ],
        "suggestions": [...],   # fallback suggestions when no exact match
        "answer_text": str,     # human-readable summary for the chat
        "duration_seconds": float,
    }
    """
    t0 = time.perf_counter()
    q = (query or "").strip()

    # ── Step 1: entity extraction (ST-4.1.2) ─────────────────
    entities: VisualEntityResult = extract_visual_entities(q)
    logger.info(
        "Visual entities extracted",
        extra={
            "equipment_ids": entities.equipment_ids,
            "diagram_types": entities.diagram_types,
            "needs_clarification": entities.needs_clarification,
        },
    )

    # If ambiguous AND no equipment ID → ask clarification
    if entities.needs_clarification and not entities.equipment_ids:
        return {
            "needs_clarification": True,
            "clarification_question": entities.clarification_question,
            "results": [],
            "suggestions": [],
            "answer_text": entities.clarification_question,
            "duration_seconds": round(time.perf_counter() - t0, 3),
        }

    # ── Step 2: diagram_index lookup (Postgres) ──────────────
    db_rows = search_diagram_pages(
        equipment_tags=entities.equipment_ids or None,
        diagram_types=entities.diagram_types or None,
        limit=_MAX_RESULTS * 3,
    )

    # ── Step 3: Qdrant semantic fallback if DB returned nothing ──
    if not db_rows:
        logger.info("diagram_index empty – falling back to Qdrant semantic search")
        db_rows = _qdrant_diagram_fallback(q)

    if not db_rows:
        # "Not found" with best-alternative suggestions
        suggestions = _build_suggestions(entities)
        return {
            "needs_clarification": False,
            "clarification_question": None,
            "results": [],
            "suggestions": suggestions,
            "answer_text": _not_found_text(entities, suggestions),
            "duration_seconds": round(time.perf_counter() - t0, 3),
        }

    # ── Step 4: build result objects with presigned URLs ─────
    seen: set = set()
    results: List[Dict[str, Any]] = []

    for row in db_rows:
        object_key_raw = row.get("object_key") or ""

        # Skip non-PDF/image files — they cannot be rendered in DiagramViewer
        ext = object_key_raw.lower().split(".")[-1] if "." in object_key_raw else ""
        if ext not in ("pdf", "png", "jpg", "jpeg"):
            logger.debug("Skipping non-renderable file in diagram_index", extra={"key": object_key_raw})
            continue

        key = (object_key_raw or row.get("document_id"), row.get("page_number"))
        if key in seen:
            continue
        seen.add(key)

        bucket     = row.get("bucket") or MINIO_BUCKET
        object_key = object_key_raw
        page_no    = row.get("page_number")
        doc_name   = row.get("document_name") or object_key
        section    = row.get("section_title") or ""
        dtypes     = row.get("diagram_types") or []
        etags      = row.get("equipment_tags") or []

        presigned_url = _presigned_url(bucket, object_key, page_no) if object_key else None
        citation = f"{doc_name}, p.{page_no}" if page_no else doc_name

        results.append({
            "doc_name":      doc_name,
            "page_number":   page_no,
            "section_title": section,
            "diagram_types": dtypes,
            "equipment_tags": etags,
            "presigned_url": presigned_url,
            "object_key":    object_key,
            "bucket":        bucket,
            "citation":      citation,
        })

        if len(results) >= _MAX_RESULTS:
            break

    answer_text = _build_answer_text(entities, results)

    logger.info(
        "Visual retrieval completed",
        extra={"results": len(results), "duration_s": round(time.perf_counter() - t0, 3)},
    )

    return {
        "needs_clarification": False,
        "clarification_question": None,
        "results": results,
        "suggestions": [],
        "answer_text": answer_text,
        "duration_seconds": round(time.perf_counter() - t0, 3),
    }


# ──────────────────────────────────────────────────────────────
# Answer-text formatters
# ──────────────────────────────────────────────────────────────

def _build_answer_text(
    entities: VisualEntityResult,
    results: List[Dict[str, Any]],
) -> str:
    """Build a human-readable summary line for visual results."""
    dtype_label = " / ".join(entities.diagram_types) if entities.diagram_types else "diagram"
    eq_label = ", ".join(entities.equipment_ids) if entities.equipment_ids else "the requested equipment"

    if not results:
        return (
            f"No {dtype_label} found for {eq_label}. "
            "Please check the equipment ID or try a different diagram type."
        )

    lines = [
        f"Found {len(results)} relevant {dtype_label} page(s) for {eq_label}:"
    ]
    for i, r in enumerate(results, 1):
        url_note = " [view ↗]" if r.get("presigned_url") else ""
        lines.append(
            f"  [{i}] {r['citation']}"
            + (f" — {', '.join(r['diagram_types'])}" if r['diagram_types'] else "")
            + url_note
        )
    lines.append(
        "\nUse the diagram viewer below to zoom, pan, or download the page."
    )
    return "\n".join(lines)


def _not_found_text(
    entities: VisualEntityResult,
    suggestions: List[Dict[str, Any]],
) -> str:
    """Build a not-found response with optional suggestions."""
    eq_label = ", ".join(entities.equipment_ids) if entities.equipment_ids else "the requested equipment"
    dtype_label = " / ".join(entities.diagram_types) if entities.diagram_types else "diagram"
    msg = (
        f"No {dtype_label} found for {eq_label} in the indexed documents. "
        "This may mean the document hasn't been ingested yet or the page "
        "doesn't contain diagrams."
    )
    if suggestions:
        sugg_lines = [f"  • {s['citation']} ({', '.join(s.get('diagram_types') or ['diagram'])})"
                      for s in suggestions[:3]]
        msg += "\n\nYou might also try:\n" + "\n".join(sugg_lines)
    return msg


def _build_suggestions(entities: VisualEntityResult) -> List[Dict[str, Any]]:
    """Return best-alternative pages when the exact query has no match."""
    # Relax: search only by diagram type (drop equipment filter)
    fallback_rows = search_diagram_pages(
        equipment_tags=None,
        diagram_types=entities.diagram_types or None,
        limit=3,
    )
    if not fallback_rows:
        fallback_rows = search_diagram_pages(limit=3)

    suggestions = []
    for row in fallback_rows:
        bucket     = row.get("bucket") or MINIO_BUCKET
        object_key = row.get("object_key") or ""
        page_no    = row.get("page_number")
        doc_name   = row.get("document_name") or object_key
        presigned_url = _presigned_url(bucket, object_key, page_no) if object_key else None
        suggestions.append({
            "doc_name":      doc_name,
            "page_number":   page_no,
            "diagram_types": row.get("diagram_types") or [],
            "equipment_tags": row.get("equipment_tags") or [],
            "presigned_url": presigned_url,
            "citation":      f"{doc_name}, p.{page_no}" if page_no else doc_name,
        })
    return suggestions
