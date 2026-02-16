# ingestion/loader_factory.py
import os
import time
from pathlib import Path
from typing import List, Dict, Any, Optional

from api.logger import get_logger

logger = get_logger("ingestion.loader_factory")

# Lazy import for heavy dependency
_unstructured_available = False
_partition = None

try:
    from unstructured.partition.auto import partition
    _partition = partition
    _unstructured_available = True
    logger.info("unstructured available and enabled")
except Exception:
    logger.warning("unstructured not available – falling back to basic loaders")


def _env_bool(name: str, default: str = "false") -> bool:
    return (os.getenv(name, default) or default).strip().lower() in ("1", "true", "yes", "y", "on")


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except Exception:
        return default


def load_document(
    file_path: str,
    strategy: str = "hi_res",
    languages: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Load document using unstructured (preferred).
    Falls back to basic loaders if unavailable or returns empty.

    Returns:
        [{"page": int, "text": str}]
    """
    start = time.perf_counter()
    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    ext = path.suffix.lower()
    languages = languages or ["eng"]

    logger.info("Loading document", extra={"file": str(path), "ext": ext})

    # ─────────────────────────────────────────────
    #  Primary: unstructured (currently disabled in your code)
    # ─────────────────────────────────────────────
    # Keep it commented as you already had it.

    # ─────────────────────────────────────────────
    # 2️ Fallback loaders
    # ─────────────────────────────────────────────
    logger.info("Entering fallback loaders")

    if ext == ".pdf":
        from ingestion.pdf_loader import load_pdf

        # OCR flags from env (defaults are SAFE + FAST)
        # OCR runs only when text is short AND page has images.
        pages = load_pdf(
            str(path),
            extract_tables=_env_bool("PDF_EXTRACT_TABLES", "true"),
            table_settings=None,
            max_pages=None,
            ocr_fallback=_env_bool("PDF_OCR_FALLBACK", "true"),
            ocr_min_text_chars=_env_int("PDF_OCR_MIN_TEXT_CHARS", 120),
            ocr_dpi=_env_int("PDF_OCR_DPI", 200),

            # ✅ important toggles
            ocr_only_if_images=_env_bool("PDF_OCR_ONLY_IF_IMAGES", "true"),
            ocr_if_table_extraction_fails=_env_bool("PDF_OCR_IF_TABLE_FAILS", "false"),
            ocr_if_no_tables_found=_env_bool("PDF_OCR_IF_NO_TABLES", "false"),
            )


    elif ext in {".png", ".jpg", ".jpeg"}:
        from ingestion.image_loader import load_image
        pages = load_image(str(path))

    elif ext in {".txt", ".md"}:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            pages = [{"page": 1, "text": f.read().strip()}]

    else:
        raise ValueError(f"Unsupported document type: {ext}")

    duration = round(time.perf_counter() - start, 2)
    logger.info(
        "Document loaded via fallback loader",
        extra={"pages": len(pages), "loader": "basic", "time_s": duration}
    )

    return pages
