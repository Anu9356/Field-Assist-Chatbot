# ingestion/pdf_loader.py
import time
from pathlib import Path
from typing import List, Dict, Any, Optional

import pdfplumber

from api.logger import get_logger

logger = get_logger("ingestion.pdf_loader")


def load_pdf(
    path: str,
    extract_tables: bool = True,
    table_settings: Optional[Dict] = None,
    max_pages: Optional[int] = None,
    password: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Load text (and optionally tables) from a PDF file using pdfplumber.

    Args:
        path:               Path to the PDF file
        extract_tables:     Whether to attempt table extraction (adds to text if found)
        table_settings:     Custom pdfplumber table detection settings (advanced)
        max_pages:          Limit number of pages processed (useful for very large PDFs)
        password:           PDF password if encrypted

    Returns:
        List of page dictionaries: [{"page": int, "text": str, ...}]

    Raises:
        FileNotFoundError, ValueError, RuntimeError
    """
    file_path = Path(path).resolve()

    if not file_path.is_file():
        logger.error("PDF file not found", extra={"path": str(file_path)})
        raise FileNotFoundError(f"PDF file not found: {path}")

    if not file_path.suffix.lower() == ".pdf":
        logger.warning("File extension is not .pdf", extra={"path": str(file_path)})

    log_extra = {
        "pdf_path": str(file_path),
        "file_size_mb": round(file_path.stat().st_size / (1024 * 1024), 2)
    }

    logger.info("Starting PDF loading", extra=log_extra)

    start_time = time.perf_counter()
    pages: List[Dict[str, Any]] = []

    try:
        with pdfplumber.open(str(file_path), password=password) as pdf:
            total_pages = len(pdf.pages)
            process_up_to = min(max_pages, total_pages) if max_pages else total_pages

            log_extra["total_pages"] = total_pages
            log_extra["processing_pages"] = process_up_to

            if total_pages == 0:
                logger.warning("PDF has no pages", extra=log_extra)
                return [{"page": 1, "text": "", "warning": "empty PDF"}]

            logger.debug(f"PDF opened | pages: {total_pages}", extra=log_extra)

            for i, page in enumerate(pdf.pages[:process_up_to]):
                page_num = i + 1
                page_text_parts = []

                # 1. Extract regular text
                text = page.extract_text()
                if text:
                    page_text_parts.append(text.strip())

                # 2. Optional: extract tables and convert to markdown-like text
                if extract_tables:
                    try:
                        tables = page.extract_tables(table_settings=table_settings)
                        for table_idx, table in enumerate(tables or []):
                            if table:
                                # Simple markdown table representation
                                md_table = "\n".join(
                                    " | ".join(str(cell or "") for cell in row)
                                    for row in table
                                )
                                page_text_parts.append(
                                    f"[TABLE {table_idx + 1}]\n{md_table}\n[/TABLE]"
                                )
                    except Exception as table_err:
                        logger.warning(
                            "Table extraction failed on page %d",
                            page_num,
                            exc_info=True,
                            extra={**log_extra, "page": page_num}
                        )

                combined_text = "\n\n".join(filter(None, page_text_parts)).strip()

                pages.append({
                    "page": page_num,
                    "text": combined_text,
                    "char_count": len(combined_text),
                    "has_content": bool(combined_text),
                    # Optional: add more metadata if useful
                    # "image_count": len(page.images),
                    # "table_count": len(tables) if 'tables' in locals() else 0,
                })

                if page_num % 50 == 0:
                    logger.debug(
                        "Processed page %d / %d",
                        page_num,
                        process_up_to,
                        extra=log_extra
                    )

        duration = time.perf_counter() - start_time

        empty_pages = sum(1 for p in pages if not p["has_content"])
        logger.info(
            "PDF loading completed | pages loaded: %d | empty pages: %d | time: %.2fs",
            len(pages),
            empty_pages,
            duration,
            extra={
                **log_extra,
                "duration_seconds": round(duration, 2),
                "empty_pages_ratio": round(empty_pages / len(pages), 2) if pages else 0
            }
        )

        if not pages:
            logger.warning("No pages with content extracted", extra=log_extra)
            return [{"page": 1, "text": "", "warning": "no readable content"}]

        return pages

    except pdfplumber.exceptions.PasswordError:
        logger.error("PDF is password protected", extra=log_extra)
        raise ValueError("PDF is encrypted / password protected") from None

    except pdfplumber.exceptions.PDFSyntaxError as syn_err:
        logger.error("Invalid or corrupted PDF syntax", exc_info=True, extra=log_extra)
        raise RuntimeError("PDF file appears corrupted or malformed") from syn_err

    except Exception as e:
        logger.error(
            "PDF loading failed",
            exc_info=True,
            extra={**log_extra, "duration_seconds": round(time.perf_counter() - start_time, 2)}
        )
        raise RuntimeError(f"Failed to process PDF: {str(e)}") from e