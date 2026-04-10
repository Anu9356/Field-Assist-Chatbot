# ingestion/docx_loader.py
"""
Word (.docx) ingestion using python-docx.

Strategy
--------
* Document is split into SECTIONS at each Heading 1 / Heading 2 boundary.
* Each section becomes its own page dict with the heading as context prefix.
* Tables within each section are rendered as pipe-separated rows inline.
* This prevents the generic chunker from splitting section content arbitrarily,
  ensuring e.g. "3.2 Spare Parts" stays together with its table rows.

Returns:
    [{"page": N, "text": str, "source_type": "docx", "section_heading": str}, ...]
"""

import re
import time
from pathlib import Path
from typing import List, Dict, Any, Optional

from api.logger import get_logger

logger = get_logger("ingestion.docx_loader")

_HEADING_PREFIXES: Dict[str, str] = {
    "heading 1": "#",
    "heading 2": "##",
    "heading 3": "###",
    "heading 4": "####",
}


def _is_heading(para) -> bool:
    """Return True if a paragraph uses a heading style."""
    if para.style is None:
        return False
    style = (para.style.name or "").lower()
    return style.startswith("heading")


def _heading_level(para) -> int:
    """Extract numeric heading level from paragraph style, defaulting high."""
    if para.style is None:
        return 99
    style = (para.style.name or "").lower()
    for key in _HEADING_PREFIXES:
        if style == key:
            return int(key[-1])
    # "heading 1" → 1, fallback
    m = re.search(r"heading\s*(\d)", style)
    return int(m.group(1)) if m else 99


def _table_to_text(table) -> str:
    """Convert a docx table to pipe-delimited text rows."""
    rows_text: List[str] = []
    for row in table.rows:
        cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
        # Deduplicate merged cells (python-docx repeats merged cell text)
        deduped = []
        prev = None
        for c in cells:
            if c != prev:
                deduped.append(c)
            prev = c
        rows_text.append(" | ".join(deduped))
    return "\n".join(rows_text)


def load_docx(path: str) -> List[Dict[str, Any]]:
    """
    Load a Word document and return one page dict per heading section.
    Falls back to single-page if python-docx is unavailable.
    """
    start = time.perf_counter()
    path_obj = Path(path).resolve()

    if not path_obj.is_file():
        raise FileNotFoundError(f"DOCX file not found: {path}")

    try:
        from docx import Document
        from docx.oxml.ns import qn
    except ImportError as exc:
        raise RuntimeError(
            "python-docx is required for Word document ingestion. "
            "Install it with: pip install python-docx"
        ) from exc

    logger.info("Loading DOCX document", extra={"path": str(path_obj)})

    doc = Document(str(path_obj))

    # ── Walk document body in order: paragraphs and tables ───────────────────
    # python-docx doc.paragraphs skips inline tables; we walk body XML directly.
    body = doc.element.body
    blocks = []  # list of (type, object): ("para", para) or ("table", table)

    for child in body:
        tag = child.tag.split("}")[-1] if "}" in child.tag else child.tag
        if tag == "p":
            # Find matching paragraph object
            for para in doc.paragraphs:
                if para._element is child:
                    blocks.append(("para", para))
                    break
        elif tag == "tbl":
            from docx.table import Table
            blocks.append(("table", Table(child, doc)))

    # ── Split into sections at heading boundaries ─────────────────────────────
    sections: List[Dict] = []  # {"heading": str, "level": int, "lines": [str]}
    current: Optional[Dict] = None

    def flush():
        if current and current["lines"]:
            text = "\n".join(current["lines"]).strip()
            if text:
                sections.append({
                    "heading": current["heading"],
                    "level":   current["level"],
                    "text":    text,
                })

    # Preamble section (before first heading)
    current = {"heading": "Document Overview", "level": 0, "lines": []}

    for btype, obj in blocks:
        if btype == "para":
            para = obj
            if _is_heading(para):
                flush()
                level = _heading_level(para)
                prefix = _HEADING_PREFIXES.get(f"heading {level}", "#" * min(level, 6))
                heading_text = f"{prefix} {para.text.strip()}"
                current = {"heading": para.text.strip(), "level": level, "lines": [heading_text]}
            else:
                text = para.text.strip()
                if text:
                    current["lines"].append(text)
        elif btype == "table":
            table_text = _table_to_text(obj)
            if table_text.strip():
                current["lines"].append(table_text)

    flush()

    # ── Convert sections to page dicts ────────────────────────────────────────
    pages: List[Dict[str, Any]] = []

    if not sections:
        # Fallback: single page with all text
        all_text = "\n".join(
            para.text.strip() for para in doc.paragraphs if para.text.strip()
        )
        pages = [{"page": 1, "text": all_text, "source_type": "docx", "section_heading": ""}]
    else:
        for idx, sec in enumerate(sections, start=1):
            pages.append({
                "page":            idx,
                "text":            sec["text"],
                "source_type":     "docx",
                "section_heading": sec["heading"],
            })

    duration = round(time.perf_counter() - start, 2)
    logger.info(
        "DOCX loaded",
        extra={"sections": len(pages), "time_s": duration},
    )

    return pages
