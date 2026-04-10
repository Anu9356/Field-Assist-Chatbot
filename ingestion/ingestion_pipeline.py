# ingestion/ingestion_pipeline.py
import hashlib
import os
import re
from typing import Dict, Any, List

from api.logger import get_logger
from embeddings.hf_embeddings import embed_texts
from ingestion.chunker import split_document
from ingestion.domain_classifier import classify_document
from ingestion.equipment_linker import process_document_equipment
from ingestion.loader_factory import load_document
from ingestion.relationship_builder import build_relationships_for_document
from ingestion.work_order_extractor import extract_work_orders
# from metadata.postgres_client import upsert_work_orders
from metadata.postgres_client import (
    chunk_exists,
    insert_document,
    upsert_chunk_metadata,
    upsert_work_orders,
)
from metadata.diagram_store import (
    upsert_diagram_page,
    detect_diagram_types_from_text,
    extract_equipment_tags_from_text,
)
from rag.section_title import get_section
from vectorstore.qdrant_client import store_vectors
from config import VECTOR_VERSION, CHUNK_MAX_WORDS

logger = get_logger("ingestion.pipeline")

# ──────────────────────────────────────────────────────────────
# ST-4.1.3  Diagram-page detection threshold
# A page is considered a "diagram page" when it has images OR its text
# contains diagram-type keywords detected by diagram_store helpers.
# ──────────────────────────────────────────────────────────────
_DIAGRAM_MIN_IMAGE_COUNT = 1  # pages with ≥1 image are candidate diagram pages
_DIAGRAM_MIN_TEXT_TYPES  = 1  # at least 1 diagram-type keyword in text


def _hash_text(text: str) -> str:
    """Return a stable SHA-256 hash for the given text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _doc_id(bucket: str, object_key: str, etag: str) -> str:
    """Create a short deterministic document id from storage identifiers."""
    raw = f"{bucket}|{object_key}|{etag}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _is_real_section(section: str) -> bool:
    """Validate that a section title is meaningful."""
    return bool(section) and section != "Unknown Section"


# Documents whose names indicate they are Safety Manuals, Procedures,
# or Work Orders — these should only index as diagram pages if they
# have ACTUAL embedded images (not just keyword text mentions).
_TEXT_ONLY_DOC_PATTERNS = re.compile(
    r"(safety.?manual|procedure|work.?order|WO[-_]|SAF[-_]|PROC[-_])",
    re.IGNORECASE,
)

def _is_diagram_page(page: Dict[str, Any], text: str, document_name: str = "") -> bool:
    """
    ST-4.1.3 – Decide whether this PDF page should be indexed as a diagram page.

    Rules:
    - Safety Manuals, Procedures, Work Orders → NEVER indexed (text mentions "wiring"
      but contains no actual diagram images).
    - Equipment Manuals → indexed if page has images OR explicit diagram keywords.
    """
    # Block safety/procedure/WO docs entirely — they have no diagrams
    doc_lower = (document_name or "").lower()
    is_non_diagram_doc = (
        "safety" in doc_lower or
        "procedure" in doc_lower or
        "work-order" in doc_lower or
        "work_order" in doc_lower or
        doc_lower.startswith("wo-") or
        doc_lower.startswith("saf-") or
        doc_lower.startswith("proc-")
    )
    if is_non_diagram_doc:
        return False

    has_images = bool(page.get("has_images")) or int(page.get("image_count", 0)) >= _DIAGRAM_MIN_IMAGE_COUNT
    dtypes = detect_diagram_types_from_text(text)

    # Skip TOC / cover / index pages — they list figure names but aren't diagrams themselves.
    # Detected by: page number is 1 AND contains "figure" + "contents" or numbered figure list.
    page_no = int(page.get("page_number") or page.get("page") or 0)
    text_lower = (text or "").lower()
    _TOC_PATTERNS = re.compile(
        r"(table of contents|list of figures|contents:|figure\s+\d+\s*[—\-].*figure\s+\d+)",
        re.IGNORECASE | re.DOTALL,
    )
    _FIGURE_LIST = re.compile(r"figure\s+\d+\s*[—\-]", re.IGNORECASE)
    is_toc_page = (
        page_no <= 1 and
        len(_FIGURE_LIST.findall(text)) >= 3  # 3+ "Figure N —" entries = it's a TOC
    )
    if is_toc_page:
        return False

    # Equipment manual: image + any keyword, OR explicit diagram keyword even without image
    if has_images and len(dtypes) >= _DIAGRAM_MIN_TEXT_TYPES:
        return True
    if not has_images and len(dtypes) >= _DIAGRAM_MIN_TEXT_TYPES:
        return True
    return False


def ingest_document(file_path: str, metadata: Dict[str, Any]):
    """Ingest a document: chunk, embed, store vectors, and update metadata."""
    pages = load_document(file_path)
    logger.info(
        "Loaded pages",
        extra={"pages": len(pages) if pages else 0, "file_path": file_path},
    )

    total_pages = len(pages) if pages else 0
    metadata["total_pages"] = total_pages

    full_text = "\n".join([p.get("text") or "" for p in pages])
    domain = classify_document(full_text)
    metadata["domain"] = domain

    bucket = metadata.get("bucket") or ""
    object_key = metadata.get("object_key") or metadata.get("document") or ""
    etag = metadata.get("etag") or ""
    document_name = metadata.get("document") or os.path.basename(object_key) or ""

    metadata["document_id"] = _doc_id(bucket, object_key, etag)

    insert_document(
        document_id=metadata["document_id"],
        document_name=metadata.get("document"),
        bucket=bucket,
        object_key=object_key,
        etag=etag,
        domain=domain,
    )
    

    # ──────────────────────────────────────────────────────────────
    # WORK ORDER EXTRACTION (PAGE-WISE - PRODUCTION)
    # ──────────────────────────────────────────────────────────────
    doc_name = (metadata.get("document") or "").lower()

    is_work_order = (
        domain == "work_order"
        or "work order" in full_text.lower()
        or doc_name.startswith("wo-")
        or "work_order" in doc_name
    )
    
    if is_work_order:
        try:
            logger.info(
                "Work order document detected",
                extra={"document": metadata.get("document")}
            )

            all_work_orders = []

            for page in pages:
                page_no = page.get("page")
                page_text = page.get("text") or ""

                if not page_text.strip():
                    continue

                # Only process relevant pages (VERY IMPORTANT)
                if "work order" not in page_text.lower() and "wo-" not in page_text.lower():
                    continue

                logger.info(
                    "Processing page for work orders",
                    extra={"page": page_no}
                )

                result = extract_work_orders(page_text,doc_name)

                

                if result:
                    logger.info(
                        "Work orders found on page",
                        extra={"page": page_no, "count": len(result)}
                    )
                    all_work_orders.extend(result)

            # ─────────────────────────────
            # DEDUPLICATION (CRITICAL)
            # ─────────────────────────────
            unique_work_orders = {}
            for wo in all_work_orders:
                wo_id = wo.get("work_order_id")
                if wo_id:
                    unique_work_orders[wo_id] = wo

            final_work_orders = list(unique_work_orders.values())

            # ─────────────────────────────
            # STORE IN DB
            # ─────────────────────────────
            if final_work_orders:
                upsert_work_orders(final_work_orders)

                logger.info(
                    "Stored work orders (deduplicated)",
                    extra={
                        "count": len(final_work_orders),
                        "document": metadata.get("document")
                    }
                )
            else:
                logger.warning(
                    "No work orders extracted from any page",
                    extra={"document": metadata.get("document")}
                )

        except Exception:
            logger.exception(
                "Work order pipeline failed",
                extra={"document": metadata.get("document")}
            )


    metadata["document_file_name"] = os.path.basename(metadata.get("document") or object_key or file_path)

    all_chunks: List[Dict[str, Any]] = []
    metadata_rows: List[Dict[str, Any]] = []

    last_section_global = "Unknown Section"

    for page in pages:
        page_no = page.get("page")
        text = page.get("text") or ""

        source_type = page.get("source_type", "")
        sheet_name  = page.get("sheet_name", "")
        section_heading = page.get("section_heading", "")

        if source_type == "xlsx" and sheet_name:
            last_section_global = sheet_name
        elif section_heading:
            last_section_global = section_heading
        else:
            page_section = get_section(text)
            if _is_real_section(page_section):
                last_section_global = page_section

        current_section = last_section_global

        # ── ST-4.1.3  Diagram page detection + indexing ──────────
        # Only PDF pages and images — never xlsx/docx/txt (they can't render in DiagramViewer)
        _obj_lower = object_key.lower()
        _is_renderable = (
            source_type in ("pdf_text", "pdf_ocr", "image") and
            not _obj_lower.endswith((".xlsx", ".xls", ".docx", ".doc", ".txt", ".csv"))
        ) or (
            source_type == "" and _obj_lower.endswith((".pdf", ".png", ".jpg", ".jpeg"))
        )
        if _is_renderable:
            logger.debug(
                "Diagram page check",
                extra={"doc": document_name, "page": page_no, "source_type": source_type,
                       "has_images": page.get("has_images"), "image_count": page.get("image_count")},
            )
        if _is_renderable and _is_diagram_page(page, text, document_name):
            dtypes = detect_diagram_types_from_text(text)
            if not dtypes:
                dtypes = ["general"]
            etags = extract_equipment_tags_from_text(text)
            try:
                upsert_diagram_page(
                    document_id   = metadata["document_id"],
                    document_name = metadata.get("document"),
                    bucket        = bucket,
                    object_key    = object_key,
                    page_number   = page_no,
                    diagram_types = dtypes,
                    equipment_tags= etags,
                    section_title = current_section,
                    has_images    = bool(page.get("has_images")),
                    image_count   = int(page.get("image_count") or 0),
                    content_hash  = None,   # updated below after chunk creation
                )
                logger.debug(
                    "Diagram page indexed",
                    extra={"page": page_no, "dtypes": dtypes, "etags": etags},
                )
            except Exception:
                logger.exception("Diagram page indexing failed", extra={"page": page_no})
        # ─────────────────────────────────────────────────────────

        _SECTION_SPLIT_THRESHOLD = 80
        word_count = len(text.split()) if text else 0

        if section_heading and word_count <= _SECTION_SPLIT_THRESHOLD:
            chunks = [text] if text.strip() else []
        elif section_heading and word_count > _SECTION_SPLIT_THRESHOLD:
            chunks = split_document(text, max_words=_SECTION_SPLIT_THRESHOLD)
        else:
            chunks = split_document(text, max_words=CHUNK_MAX_WORDS)

        prev_chunk_text = ""

        # Determine diagram metadata for this page to embed in chunk payloads
        page_is_diagram = _is_diagram_page(page, text)
        page_diagram_types = detect_diagram_types_from_text(text) if page_is_diagram else []
        page_equipment_tags = extract_equipment_tags_from_text(text) if page_is_diagram else []

        for idx, chunk_text_value in enumerate(chunks):
            if not chunk_text_value or not chunk_text_value.strip():
                prev_chunk_text = chunk_text_value or ""
                continue

            content_hash = _hash_text(f"{metadata.get('object_key')}|{page_no}|{idx}|{chunk_text_value}")

            if chunk_exists(content_hash):
                prev_chunk_text = chunk_text_value
                continue

            combined_text = (prev_chunk_text + "\n" + chunk_text_value) if prev_chunk_text else chunk_text_value

            candidate_section = get_section(combined_text)
            if _is_real_section(candidate_section):
                current_section = candidate_section
                last_section_global = candidate_section

            section_title = current_section or "Unknown Section"

            chunk_payload_meta = {
                **metadata,
                "page_number":    page_no,
                "chunk_index":    idx,
                "section_title":  section_title,
                "source_type":    page.get("source_type", ""),
                "sheet_name":     page.get("sheet_name", "") if page.get("source_type") == "xlsx" else "",
                # ST-4.1.3  Diagram metadata embedded in every chunk payload
                # so Qdrant semantic fallback in visual_retriever can filter on them.
                "is_diagram_page":   page_is_diagram,
                "diagram_types":     page_diagram_types,
                "equipment_tags":    page_equipment_tags,
            }

            all_chunks.append(
                {
                    "text":         chunk_text_value,
                    "content_hash": content_hash,
                    "metadata":     chunk_payload_meta,
                }
            )

            metadata_rows.append(
                {
                    "content_hash":      content_hash,
                    "document_id":       metadata.get("document_id"),
                    "document_name":     metadata.get("document"),
                    "bucket":            metadata.get("bucket"),
                    "object_key":        metadata.get("object_key"),
                    "total_pages":       metadata.get("total_pages"),
                    "page_number":       page_no,
                    "chunk_length_chars": len(chunk_text_value),
                    "domain":            domain,
                    "section_title":     section_title,
                    "vector_version":    VECTOR_VERSION,
                    "chunk_text":        chunk_text_value,
                    "source_type":       page.get("source_type", ""),
                }
            )

            prev_chunk_text = chunk_text_value

    if not all_chunks:
        logger.info("No new chunks to ingest", extra={"document": metadata.get("document")})
        return {"status": "no_new_chunks", "document": metadata.get("document")}

    texts = [c["text"] for c in all_chunks]
    logger.info(
        "Embedding chunks",
        extra={"document": metadata.get("document"), "chunks": len(texts)},
    )

    embeddings = embed_texts(texts)
    if not embeddings or len(embeddings) != len(all_chunks):
        raise RuntimeError(
            f"Embedding generation failed or returned wrong count. chunks={len(all_chunks)} embeddings={len(embeddings or [])}"
        )

    for chunk, emb in zip(all_chunks, embeddings):
        chunk["embedding"] = emb

    logger.info("Storing vectors in Qdrant", extra={"chunks": len(all_chunks)})

    store_vectors(all_chunks)

    upsert_chunk_metadata(metadata_rows)
    logger.info("Chunk metadata upserted", extra={"rows": len(metadata_rows)})

    try:
        process_document_equipment(metadata.get("document_id"))
        logger.info("Equipment extraction completed", extra={"document_id": metadata.get("document_id")})
    except Exception:
        logger.exception("Equipment extraction failed", extra={"document_id": metadata.get("document_id")})

    try:
        build_relationships_for_document(metadata.get("document_id"))
        logger.info("Relationship building completed", extra={"document_id": metadata.get("document_id")})
    except Exception:
        logger.exception("Relationship building failed", extra={"document_id": metadata.get("document_id")})

    logger.info(
        "Ingestion completed",
        extra={
            "document":    metadata.get("document"),
            "document_id": metadata.get("document_id"),
            "chunks":      len(all_chunks),
            "domain":      domain,
            "total_pages": total_pages,
        },
    )

    return {
        "status":      "ingested",
        "document":    metadata.get("document"),
        "document_id": metadata.get("document_id"),
        "chunks":      len(all_chunks),
        "domain":      domain,
        "total_pages": total_pages,
    }


def ingest(
    file_path: str,
    document_name: str = None,
    bucket: str = None,
    object_key: str = None,
    etag: str = "",
    **extra_metadata,
):
    """Public ingestion entrypoint with normalized metadata."""
    resolved_object_key = object_key or document_name or os.path.basename(file_path)
    resolved_document_name = resolved_object_key

    metadata = {
        "document":    resolved_document_name,
        "bucket":      bucket,
        "object_key":  resolved_object_key,
        "etag":        etag,
        **extra_metadata,
    }
    return ingest_document(file_path, metadata)
