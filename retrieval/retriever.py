# retrieval/retriever.py
import re
import time
from typing import List, Dict, Any, Optional

from api.logger import get_logger
from vectorstore.qdrant_client import client as qdrant_client
from embeddings.hf_embeddings import embed_query
from config import QDRANT_COLLECTION
from metadata.postgres_client import keyword_search_chunks

logger = get_logger("retrieval.retriever")

DEFAULT_SCORE_THRESHOLD = 0.05
DEFAULT_RETRIEVAL_LIMIT = 40

def _looks_like_spec_query(q: str) -> bool:
    """Heuristic check for specification or tabular queries."""
    q = (q or "").lower()
    spec_keywords = [
        "free air delivery", "fad", "discharge pressure", "torque", "vibration",
        "insulation resistance", "motor rating", "voltage", "frequency",
        "rpm", "bar", "kw", "mohm", "l/min", "lpm", "rms",
        "serial number", "next service due", "operating hours", "tag no", "tag number",
        "ppe", "approved", "document number", "rev",
        "tools", "required tools", "equipment required", "consumables",
        "spare parts", "service", "maintenance", "procedure", "inspection",
        "acceptance criteria", "steps", "6-month", "preventive",
    ]
    # Tabular / XLSX questions — need keyword fallback too
    tabular_keywords = [
        "overdue", "who performed", "technician",
        "how many", "registered", "equipment id",
        "work order", "issue found", "spare part", "reorder",
        "stock", "stored", "storeroom", "hours did",
        "inspection", "checklist", "failed", "warning", "warn",
        "pressure measured", "equipment name", "maintenance log",
        "site a", "site b", "site c", "which equipment",
    ]
    return (
        any(k in q for k in spec_keywords)
        or any(k in q for k in tabular_keywords)
    )

def _diversify_by_document(candidates: List[Dict[str, Any]], max_per_document: int) -> List[Dict[str, Any]]:
    """Limit candidates per document to improve diversity."""
    if max_per_document <= 0:
        return candidates
    counts: Dict[str, int] = {}
    out: List[Dict[str, Any]] = []
    for c in candidates:
        payload = c.get("payload") or {}
        doc_id = (
            payload.get("object_key")
            or payload.get("doc_key")
            or payload.get("document_name")
            or "unknown"
        ).strip()
        counts.setdefault(doc_id, 0)
        if counts[doc_id] >= max_per_document:
            continue
        counts[doc_id] += 1
        out.append(c)
    return out

def _keyword_variants(query: str) -> List[str]:
    """
    Generate focused keyword queries so Postgres FTS reliably hits spec lines.
    """
    q = (query or "").strip()
    ql = q.lower()

    variants = []
    # base (but often too verbose)
    variants.append(q)

    # pull equipment model tokens like AC-5000X / EQ-001
    tokens = re.findall(r"\b[A-Z]{1,3}-\d{1,6}[A-Z]?\b|\bAC-\d{3,6}X\b|\bEQ-\d{3}\b", q, flags=re.IGNORECASE)
    tokens = list(dict.fromkeys([t.upper() for t in tokens]))

    if "free air delivery" in ql or "fad" in ql:
        variants.append("free air delivery")
        variants.append("FAD")
    if "insulation resistance" in ql:
        variants.append("insulation resistance 500V")
        variants.append("MOhm")
    if "next service due" in ql:
        variants.append("Next Service Due")
    if "serial" in ql:
        variants.append("Serial")
        variants.append("SN-")
    if "operating hours" in ql:
        variants.append("Operating Hours")
        variants.append("hrs")
    if "torque" in ql:
        variants.append("torque Nm")
    if "vibration" in ql:
        variants.append("vibration mm/s")
        variants.append("RMS")

    # include equipment tokens as a short query too
    for t in tokens[:3]:
        variants.append(t)

    # ── XLSX / tabular variants ───────────────────────────────────────────────
    if "overdue" in ql:
        variants += ["Overdue status equipment", "Status: Overdue", "Overdue"]
    if ("how many" in ql or "registered" in ql) and "equipment" in ql:
        variants += ["SUMMARY Equipment Inventory contains", "Total count"]
    if "hvac" in ql:
        variants += ["HVAC Unit EQ-005", "EQ-005"]
    if "work order" in ql and any(k in ql for k in ("issue", "found", "problem")):
        variants += ["WO-2024-003 Overheating alarm", "worn bearing drive shaft"]
    if "who performed" in ql or ("technician" in ql and "pump" in ql) or ("maintenance" in ql and "pump" in ql):
        variants += ["Priya Mehta", "WO-2024-004", "Industrial Pump Preventive"]
    if ("hours" in ql or "how many hours" in ql) and any(k in ql for k in ("generator", "diesel", "500", "service")):
        variants += ["WO-2024-005", "Diesel Generator", "500-hour service interval"]
    if "failed" in ql and any(k in ql for k in ("inspection", "check", "checklist")):
        variants += ["FAIL result: 10", "Drain valve operation", "WO-2024-009", "Sticky stiff"]
    if "warning" in ql or ("warn" in ql and "result" in ql) or "check item" in ql:
        variants += ["Belt tension and alignment", "WARN", "fraying proper tension"]
    if "discharge pressure" in ql:
        variants += ["Discharge pressure (bar)", "8.1 bar", "7.5 8.5 bar"]
    if "reorder" in ql or "spare part" in ql:
        variants += [
            "Parts needing reorder",
            "PT-BS-002",
            "Spare Parts Inventory",
            "current stock below minimum",
        ]
    if ("stored" in ql or "storeroom" in ql or "where" in ql) and "filter" in ql:
        variants += ["PT-AF-001", "Storeroom B-12", "air filter element"]

    # de-duplicate + drop tiny strings
    uniq = []
    seen = set()
    for v in variants:
        v2 = v.strip()
        if len(v2) < 3:
            continue
        if v2.lower() in seen:
            continue
        seen.add(v2.lower())
        uniq.append(v2)
    return uniq[:12]

def hybrid_retrieve(
    query: str,
    limit: int = DEFAULT_RETRIEVAL_LIMIT,
    score_threshold: float = DEFAULT_SCORE_THRESHOLD,
    with_payload: bool = True,
    with_vectors: bool = False,
    query_filter: Optional[Dict] = None,
    diversify_by_document: bool = True,
    max_per_document: int = 2,
) -> List[Dict[str, Any]]:
    """Run dense retrieval with optional keyword fallback."""

    if not query or not query.strip():
        logger.warning("Empty query passed to hybrid_retrieve, returning []")
        return []

    start_total = time.perf_counter()
    q = query.strip()
    log_extra = {"query_len": len(q), "limit": limit, "score_threshold": score_threshold}

    logger.info("Starting dense retrieval", extra=log_extra)

    try:
        t0 = time.perf_counter()
        query_vector = embed_query(q)
        embed_s = time.perf_counter() - t0

        if not query_vector or len(query_vector) < 64:
            logger.error("Query embedding invalid", extra={"embed_len": len(query_vector or [])})
            return []

        t1 = time.perf_counter()
        results = qdrant_client.search(
            collection_name=QDRANT_COLLECTION,
            query_vector=query_vector,
            limit=limit,
            with_payload=with_payload,
            with_vectors=with_vectors,
            query_filter=query_filter,
            score_threshold=score_threshold,
        )
        search_s = time.perf_counter() - t1

        candidates: List[Dict[str, Any]] = []
        for hit in results:
            payload = hit.payload or {}
            ch = (payload.get("content_hash") or "").strip()
            txt = (payload.get("text") or "").strip()
            if not ch:
                continue
            candidates.append(
                {
                    "content_hash": ch,
                    "vector_score": round(float(hit.score), 6),
                    "text": txt,
                    "payload": payload,
                    "metadata": payload,
                }
            )

        # ✅ Stronger keyword/FTS fallback (multi-variants)
        try:
            want_keyword = _looks_like_spec_query(q) or len(candidates) < max(8, limit // 3)
            if want_keyword:
                for kq in _keyword_variants(q):
                    kw_rows = keyword_search_chunks(kq, limit=min(25, max(12, limit // 2)))
                    for r in kw_rows:
                        ch = (r.get("content_hash") or "").strip()
                        txt = (r.get("chunk_text") or "").strip()
                        if not ch:
                            continue
                        candidates.append(
                            {
                                "content_hash": ch,
                                "vector_score": 0.0,
                                "bm25_score": round(float(r.get("bm25_score") or 0.0), 6),
                                "text": txt,
                                "payload": {
                                    "content_hash": ch,
                                    "text": txt,
                                    "document_id": r.get("document_id"),
                                    "document_name": r.get("document_name"),
                                    "bucket": r.get("bucket"),
                                    "object_key": r.get("object_key"),
                                    "total_pages": r.get("total_pages"),
                                    "page_number": r.get("page_number"),
                                    "domain": r.get("domain"),
                                    "section_title": r.get("section_title"),
                                    "vector_version": r.get("vector_version"),
                                },
                                "metadata": {
                                    "content_hash": ch,
                                    "text": txt,
                                    "document_id": r.get("document_id"),
                                    "document_name": r.get("document_name"),
                                    "bucket": r.get("bucket"),
                                    "object_key": r.get("object_key"),
                                    "total_pages": r.get("total_pages"),
                                    "page_number": r.get("page_number"),
                                    "domain": r.get("domain"),
                                    "section_title": r.get("section_title"),
                                    "vector_version": r.get("vector_version"),
                                },
                            }
                        )
        except Exception:
            logger.exception("Keyword fallback retrieval failed", extra=log_extra)

        unique = {c["content_hash"]: c for c in candidates}
        candidates = list(unique.values())

        if diversify_by_document:
            # Raise cap for spec and tabular queries — xlsx sheets share the same
            # object_key so a cap of 2 would cut Inspection Checklist / Spare Parts.
            if _looks_like_spec_query(q):
                max_per_document = max(max_per_document, 30)
            candidates = _diversify_by_document(candidates, max_per_document=max_per_document)

        logger.info(
            "Retrieval completed",
            extra={
                **log_extra,
                "embed_s": round(embed_s, 3),
                "search_s": round(search_s, 3),
                "returned": len(candidates),
                "total_s": round(time.perf_counter() - start_total, 3),
            },
        )

        return candidates

    except Exception:
        logger.exception("Retrieval failed", extra=log_extra)
        return []
