# rag/pdf_highlighter.py
import re
import tempfile
from pathlib import Path
from typing import Optional, Tuple, List

import fitz  # PyMuPDF

from api.logger import get_logger

logger = get_logger("rag.pdf_highlighter")


def _normalize_for_search(s: str) -> str:
    """Normalize text to improve PDF search matching."""
    s = (s or "").strip()
    s = s.replace("(cid:127)", " ")
    s = re.sub(r"\s+", " ", s)
    return s


def _make_anchor_phrases(text: str, max_phrases: int = 4) -> List[str]:
    """
    Create a few search anchors from chunk text.
    We avoid searching the full chunk (often too long / formatting differences).
    """
    text = _normalize_for_search(text)
    words = text.split()

    if len(words) < 6:
        return [text] if text else []

    anchors = []
    # first 10 words
    anchors.append(" ".join(words[:10]))
    # first 14 words
    anchors.append(" ".join(words[:14]))
    # middle 12 words
    mid = len(words) // 2
    anchors.append(" ".join(words[max(0, mid - 6): mid + 6]))
    # last 10 words
    anchors.append(" ".join(words[-10:]))

    # unique and non-empty
    seen = set()
    out = []
    for a in anchors:
        a = a.strip()
        if a and a not in seen:
            out.append(a)
            seen.add(a)

    return out[:max_phrases]


def highlight_pdf_page(
    input_pdf_path: str,
    page_number_1based: int,
    chunk_text: str,
    output_pdf_path: Optional[str] = None
) -> Tuple[str, int]:
    """
    Highlights matches on a single page.
    Returns: (output_path, highlights_count)

    page_number_1based: page number as you store in Postgres (1-based)
    """
    input_pdf_path = str(Path(input_pdf_path).resolve())
    if not Path(input_pdf_path).is_file():
        raise FileNotFoundError(f"PDF not found: {input_pdf_path}")

    if output_pdf_path is None:
        out_dir = tempfile.mkdtemp(prefix="highlighted-")
        output_pdf_path = str(Path(out_dir) / f"highlighted_{Path(input_pdf_path).name}")

    page_index = max(0, page_number_1based - 1)

    doc = fitz.open(input_pdf_path)
    try:
        if page_index >= len(doc):
            logger.warning("Page index out of range for PDF", extra={"page": page_number_1based, "pages": len(doc)})
            doc.save(output_pdf_path)
            return output_pdf_path, 0

        page = doc[page_index]

        anchors = _make_anchor_phrases(chunk_text)
        if not anchors:
            doc.save(output_pdf_path)
            return output_pdf_path, 0

        total_hits = 0

        for phrase in anchors:
            # search_for is forgiving; still may fail if PDF text is very different
            rects = page.search_for(phrase, quads=False)
            if not rects:
                continue

            for r in rects:
                annot = page.add_highlight_annot(r)
                annot.update()
                total_hits += 1

        doc.save(output_pdf_path)
        return output_pdf_path, total_hits

    finally:
        doc.close()
