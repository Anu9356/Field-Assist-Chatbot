# ingestion/pdf_loader.py
import os
import subprocess
import tempfile
import time
import re
from pathlib import Path
from typing import List, Dict, Any, Optional

import pdfplumber

from api.logger import get_logger
from ingestion.image_loader import load_image

logger = get_logger("ingestion.pdf_loader")

_BAD_CHARS_RE = re.compile(r"[A-Za-z0-9]")


def _text_looks_bad(text: str) -> bool:
    """
    Detect PDFs with junk / invisible / broken text layers.
    """
    t = (text or "").strip()
    if not t:
        return True

    if len(t) < 120:
        return True

    alnum = len(_BAD_CHARS_RE.findall(t))
    ratio = alnum / max(1, len(t))
    if ratio < 0.20:
        return True

    unique_ratio = len(set(t)) / max(1, len(t))
    if unique_ratio < 0.05:
        return True

    return False


def _render_pdf_page_to_png(pdf_path: str, page_number: int, dpi: int = 200) -> Optional[str]:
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

    file_path = Path(path).resolve()
    pages: List[Dict[str, Any]] = []

    with pdfplumber.open(str(file_path), password=password) as pdf:
        total_pages = len(pdf.pages)
        process_up_to = min(max_pages, total_pages) if max_pages else total_pages

        for i, page in enumerate(pdf.pages[:process_up_to]):
            page_num = i + 1
            has_images = bool(getattr(page, "images", None))

            text = (page.extract_text() or "").strip()

            # OCR ONLY if no extractable text (scanned PDF case)
            should_ocr = bool(ocr_fallback) and (not text)

            if should_ocr:
                try:
                    ocr_text = _ocr_pdf_page(str(file_path), page_number=page_num, dpi=ocr_dpi)
                    ocr_text = (ocr_text or "").strip()

                    # use OCR text if it produced anything
                    if ocr_text:
                        text = ocr_text
                except Exception:
                    logger.warning(
                        "OCR failed on page %d; continuing without OCR",
                        page_num,
                        exc_info=True
                    )

            pages.append({
                "page": page_num,
                "text": text,
                "char_count": len(text),
                "has_content": bool(text),
                "source_type": "pdf_ocr" if should_ocr else "pdf_text",
                "has_images": has_images,
            })
        return pages
