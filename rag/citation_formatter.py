# rag/citation_formatter.py
import re
from typing import List, Dict, Any, Optional

from config import MINIO_BUCKET
from ingestion.minio_client import presigned_get_url


# ---------------------------------------------------------------------------
# Section title helpers
# ---------------------------------------------------------------------------

def _infer_section_from_text(text: str, doc_name: str) -> Optional[str]:
    """
    Try to extract a meaningful section title from chunk text when the
    stored section_title is missing or 'Unknown Section'.

    Handles:
    - Excel chunks: text starts with "Sheet: <SheetName> | Row N"
    - Word/TXT chunks: first heading-like line (ALL CAPS or "SECTION N –")
    - PNG/image chunks: returns a generic label with doc name
    """
    if not text:
        return None

    ext = (doc_name.rsplit(".", 1)[-1].lower()) if "." in doc_name else ""

    # ── Excel: "Sheet: Equipment Inventory | Row 5\n..." ──────────────────────
    if ext == "xlsx":
        # Try to capture both sheet name and row number
        m = re.match(r"^Sheet:\s*([^\|]+?)(?:\s*\|\s*Row\s*(\d+))?", text.strip(), re.IGNORECASE)
        if m:
            sheet = m.group(1).strip()
            row   = m.group(2)
            if row:
                return f"{sheet} – Row {row}"
            return sheet
        # Fallback: just the first line
        first_line = text.strip().splitlines()[0]
        return first_line[:80] if first_line else None

    # ── Word / TXT: look for heading patterns in first 5 lines ───────────────
    if ext in ("docx", "txt", "md", ""):
        lines = [l.strip() for l in text.strip().splitlines() if l.strip()][:5]
        for line in lines:
            # "SECTION 1 – Safety Precautions" or "1. Safety Precautions"
            if re.match(r"^(SECTION\s+\d+|#+|\d+\.)\s+.{3,}", line, re.IGNORECASE):
                return line[:80]
            # All-caps heading line (≤ 8 words)
            words = line.split()
            if 2 <= len(words) <= 8 and line.isupper():
                return line[:80]

    # ── Image / PNG: include filename for better traceability ─────────────────
    if ext in ("png", "jpg", "jpeg", "bmp", "tiff", "webp"):
        base = doc_name.rsplit(".", 1)[0] if "." in doc_name else doc_name
        return f"OCR – {base}" if base else "OCR Extracted Content"

    return None


def _resolve_section(
    meta: Dict[str, Any],
    payload: Dict[str, Any],
    text: str,
    doc_name: str,
) -> str:
    """
    Return the best available section title, in priority order:
    1. Stored section_title (if not 'Unknown Section')
    2. Inferred from chunk text
    3. 'Unknown Section' fallback
    """
    stored = (
        meta.get("section_title")
        or payload.get("section_title")
        or ""
    ).strip()

    if stored and stored != "Unknown Section":
        return stored

    inferred = _infer_section_from_text(text, doc_name)
    if inferred:
        return inferred

    return "Unknown Section"


# ---------------------------------------------------------------------------
# Main formatter
# ---------------------------------------------------------------------------

def format_citations_frontend(
    chunks: List[Dict[str, Any]],
    metadata_map: Optional[Dict[str, Dict[str, Any]]] = None,
    preview_chars: int = 220,
    url_expiry_seconds: int = 3600,
) -> List[Dict[str, Any]]:
    """
    IMPORTANT:
    - Context refs [1], [2], ... are based on the order of `chunks`.
    - This function must preserve that mapping.
    - Attach a stable `ref_index` (1-based) for each chunk position.

    Perf note:
    - Do NOT call DB per chunk here. Use metadata_map computed in rag_chain (batch).
    """
    metadata_map = metadata_map or {}
    citations: List[Dict[str, Any]] = []
    seen_hashes = set()

    for ref_index, chunk in enumerate(chunks or [], start=1):
        payload = chunk.get("payload") or {}
        content_hash = (payload.get("content_hash") or chunk.get("content_hash") or "").strip()

        if not content_hash:
            continue

        # Dedup but DO NOT renumber / reindex.
        if content_hash in seen_hashes:
            continue
        seen_hashes.add(content_hash)

        meta = metadata_map.get(content_hash) or {}

        doc_name    = meta.get("document_name") or payload.get("object_key") or payload.get("doc_key") or "Unknown"
        document_id = meta.get("document_id")   or payload.get("document_id")
        page_number = meta.get("page_number")   or payload.get("page_number")
        total_pages = meta.get("total_pages")   or payload.get("total_pages")

        text = (payload.get("text") or chunk.get("text") or meta.get("chunk_text") or "").strip()

        # ── Resolve section with smart fallback ───────────────────────────────
        section = _resolve_section(meta, payload, text, doc_name)

        bucket     = meta.get("bucket")     or payload.get("bucket")     or MINIO_BUCKET
        object_key = meta.get("object_key") or payload.get("object_key") or payload.get("doc_key") or doc_name

        preview_text = text[:preview_chars] + ("..." if len(text) > preview_chars else "")

        # ── Infer document type from extension ────────────────────────────────
        ext = object_key.rsplit(".", 1)[-1].lower() if "." in (object_key or "") else ""
        _ext_to_type = {
            "pdf":  "pdf",
            "docx": "docx",
            "doc":  "docx",
            "txt":  "txt",
            "xlsx": "xlsx",
            "xls":  "xlsx",
            "png":  "image",
            "jpg":  "image",
            "jpeg": "image",
            "bmp":  "image",
            "tiff": "image",
            "webp": "image",
        }
        doc_type = _ext_to_type.get(ext, "unknown")

        file_url = None
        try:
            if bucket and object_key:
                file_url = presigned_get_url(bucket, object_key, expiry_seconds=url_expiry_seconds)
        except Exception:
            file_url = None

        citations.append(
            {
                "id":           f"c{ref_index}",
                "ref_index":    ref_index,
                "doc_name":     doc_name,
                "doc_type":     doc_type,
                "document_id":  document_id,
                "section":      section,
                "page_number":  page_number,
                "total_pages":  total_pages,
                "preview_text": preview_text,
                "file_url":     file_url,
                "bucket":       bucket,
                "object_key":   object_key,
                "content_hash": content_hash,
            }
        )

    return citations