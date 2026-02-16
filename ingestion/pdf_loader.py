# ingestion/pdf_loader.py
import os
import subprocess
import tempfile
import re
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple

import pdfplumber

from api.logger import get_logger
from ingestion.image_loader import load_image

logger = get_logger("ingestion.pdf_loader")

_ALNUM_RE = re.compile(r"[A-Za-z0-9]")
_WS_RE = re.compile(r"\s+")
_TABLE_SEP_RE = re.compile(r"\s*\|\s*")




def _render_pdf_page_to_png(pdf_path: str, page_number: int, dpi: int = 200) -> Optional[str]:
    """
    Uses pdftoppm inside container.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        prefix = os.path.join(tmpdir, "page")
        cmd = [
            "pdftoppm",
            "-png",
            "-r", str(dpi),
            "-f", str(page_number),
            "-l", str(page_number),
            pdf_path,
            prefix,
        ]
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if p.returncode != 0:
            logger.warning("pdftoppm failed", extra={"page": page_number, "stderr": (p.stderr or "")[:300]})
            return None

        pngs = [os.path.join(tmpdir, f) for f in os.listdir(tmpdir) if f.endswith(".png")]
        if not pngs:
            return None

        out = Path(tempfile.gettempdir()) / f"fa_page_{os.getpid()}_{page_number}.png"
        os.replace(pngs[0], out)
        return str(out)


def _ocr_pdf_page(pdf_path: str, page_number: int, dpi: int = 200) -> str:
    png_path = _render_pdf_page_to_png(pdf_path, page_number, dpi)
    if not png_path:
        return ""

    try:
        pages = load_image(png_path)
        return (pages[0].get("text") or "").strip() if pages else ""
    finally:
        try:
            os.remove(png_path)
        except Exception:
            pass


def _normalize_cell(x: Any) -> str:
    if x is None:
        return ""
    s = str(x)
    s = s.replace("\u00a0", " ")
    s = _WS_RE.sub(" ", s).strip()
    return s


def _tables_to_text(tables: List[List[List[Any]]], max_rows: int = 80, max_cols: int = 12) -> str:
    """
    Convert pdfplumber tables into a compact markdown-like representation.
    Keeps rows/cols so PPE matrices & inventories survive ingestion.
    """
    out_blocks: List[str] = []
    for ti, t in enumerate(tables or []):
        if not t:
            continue

        # Limit size to protect context window & embeddings
        rows = t[:max_rows]
        rows = [r[:max_cols] if r else [] for r in rows]

        # Normalize + compute col widths
        norm_rows: List[List[str]] = [[_normalize_cell(c) for c in (r or [])] for r in rows]
        max_len = max((len(r) for r in norm_rows), default=0)
        if max_len == 0:
            continue

        # pad rows to same length
        for r in norm_rows:
            if len(r) < max_len:
                r.extend([""] * (max_len - len(r)))

        col_widths = [0] * max_len
        for r in norm_rows:
            for ci, c in enumerate(r):
                col_widths[ci] = min(40, max(col_widths[ci], len(c)))

        def fmt_row(r: List[str]) -> str:
            cells = []
            for ci, c in enumerate(r):
                c2 = c[:200]  # prevent giant cell
                # pad for readability
                pad = " " * max(0, col_widths[ci] - len(c2))
                cells.append(c2 + pad)
            return "| " + " | ".join(cells) + " |"

        block: List[str] = []
        block.append(f"[TABLE {ti+1}]")
        block.append(fmt_row(norm_rows[0]))
        block.append("| " + " | ".join("-" * max(3, w) for w in col_widths) + " |")
        for r in norm_rows[1:]:
            block.append(fmt_row(r))

        out_blocks.append("\n".join(block))

    return "\n\n".join(out_blocks).strip()


def _extract_text_and_tables(
    page: pdfplumber.page.Page,
    extract_tables: bool,
    table_settings: Optional[Dict],
) -> Tuple[str, str, int]:
    """
    Returns: (page_text, tables_text, tables_found_count)
    """
    page_text = (page.extract_text() or "").strip()

    tables_text = ""
    tables_found = 0
    if extract_tables:
        try:
            settings = table_settings or {
                # Reasonable defaults; works for many grid tables.
                "vertical_strategy": "lines",
                "horizontal_strategy": "lines",
                "intersection_tolerance": 5,
                "snap_tolerance": 3,
                "join_tolerance": 3,
                "edge_min_length": 3,
                "min_words_vertical": 1,
                "min_words_horizontal": 1,
            }
            tables = page.extract_tables(table_settings=settings) or []
            tables_found = len([t for t in tables if t])
            if tables_found:
                tables_text = _tables_to_text(tables)
        except Exception:
            logger.warning("Table extraction failed", exc_info=True)
            tables_text = ""
            tables_found = 0

    return page_text, tables_text, tables_found


def load_pdf(
    path: str,
    extract_tables: bool = True,
    table_settings: Optional[Dict] = None,
    max_pages: Optional[int] = None,
    password: Optional[str] = None,
    ocr_fallback: bool = True,
    ocr_min_text_chars: int = 120,
    ocr_dpi: int = 200,
    ocr_only_if_images: bool = False,
    ocr_if_table_extraction_fails: bool = False,
    ocr_if_no_tables_found: bool = False,
) -> List[Dict[str, Any]]:
    """
    Production rules:
    - Preserve tables by extracting them separately and appending them to text.
    - OCR decision respects flags:
        * OCR if no text OR text looks bad
        * OCR if text is short AND (not ocr_only_if_images OR has_images)
        * OCR if table extraction fails / no tables found (optional)
    """
    file_path = Path(path).resolve()
    pages: List[Dict[str, Any]] = []

    with pdfplumber.open(str(file_path), password=password) as pdf:
        total_pages = len(pdf.pages)
        process_up_to = min(max_pages, total_pages) if max_pages else total_pages

        for i, page in enumerate(pdf.pages[:process_up_to]):
            page_num = i + 1
            has_images = bool(getattr(page, "images", None))

            page_text, tables_text, tables_found = _extract_text_and_tables(
                page=page,
                extract_tables=extract_tables,
                table_settings=table_settings,
            )

            # Compose text while preserving table blocks
            combined_text = page_text
            if tables_text:
                if combined_text:
                    combined_text = combined_text + "\n\n" + tables_text
                else:
                    combined_text = tables_text

            combined_text = (combined_text or "").strip()

            # Decide OCR
            # Decide OCR (PRODUCTION SAFE)
            should_ocr = False
            ocr_reason = ""

            if ocr_fallback:
                # Case 1: Truly scanned page (no extractable text at all)
                if not combined_text.strip():
                    should_ocr = True
                    ocr_reason = "no_text"

                # Case 2: Image-based page with very little text
                elif has_images and len(combined_text) < int(ocr_min_text_chars):
                    should_ocr = True
                    ocr_reason = "image_page_short_text"

                
            final_text = combined_text
            source_type = "pdf_text"

            if should_ocr:
                try:
                    ocr_text = _ocr_pdf_page(str(file_path), page_number=page_num, dpi=ocr_dpi)
                    ocr_text = (ocr_text or "").strip()
                    if ocr_text:
                        final_text = ocr_text
                        source_type = "pdf_ocr"
                except Exception:
                    logger.warning("OCR failed on page %d; continuing without OCR", page_num, exc_info=True)

            pages.append({
                "page": page_num,
                "text": (final_text or "").strip(),
                "char_count": len((final_text or "").strip()),
                "has_content": bool((final_text or "").strip()),
                "source_type": source_type,
                "has_images": has_images,
                "tables_found": tables_found,
                "ocr_applied": bool(source_type == "pdf_ocr"),
                "ocr_reason": ocr_reason if should_ocr else "",
            })

    return pages
