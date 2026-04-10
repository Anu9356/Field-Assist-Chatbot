# ingestion/loader_factory.py
import os
import time
from pathlib import Path
from typing import List, Dict, Any, Optional

from api.logger import get_logger

logger = get_logger("ingestion.loader_factory")

_unstructured_available = False
_partition = None

try:
    from unstructured.partition.auto import partition
    _partition = partition
    _unstructured_available = True
    logger.info("unstructured available and enabled")
except Exception:
    logger.warning("unstructured not available – falling back to basic loaders")


# ---------------------------------------------------------------------------
# Extension sets
# ---------------------------------------------------------------------------

# Formats that are natively plain text – read directly, no special parser needed.
_PLAIN_TEXT_EXTENSIONS = {
    # Documents / markup (.txt .md .rst .text handled by txt_loader above)
    ".log",
    # Source code
    ".py", ".js", ".ts", ".jsx", ".tsx", ".sh", ".bash", ".bat", ".ps1",
    ".java", ".c", ".cpp", ".h", ".hpp", ".cs", ".go", ".rb", ".php",
    ".r", ".sql", ".kt", ".swift",
    # Data / config
    ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".env",
    ".csv", ".tsv", ".xml", ".html", ".htm",
}

# Extensions that are binary artefacts — silently skipped with a warning.
_SKIP_EXTENSIONS = {
    ".pyc", ".pyo", ".pyd",
    ".so", ".dll", ".exe", ".bin",
    ".zip", ".tar", ".gz", ".bz2",
    ".lock", ".sum",
    ".DS_Store", ".gitignore",
}


def _env_bool(name: str, default: str = "false") -> bool:
    """Read a boolean env var with permissive string parsing."""
    return (os.getenv(name, default) or default).strip().lower() in ("1", "true", "yes", "y", "on")


def _env_int(name: str, default: int) -> int:
    """Read an integer env var with a safe fallback."""
    try:
        return int(os.getenv(name, str(default)))
    except Exception:
        return default


def _read_text_file(path: Path) -> str:
    """Read a plain-text file with graceful encoding fallback."""
    for enc in ("utf-8", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                return f.read().strip()
        except (UnicodeDecodeError, LookupError):
            continue
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read().strip()


def load_document(
    file_path: str,
    strategy: str = "hi_res",
    languages: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Load a document and return a list of page dicts.

    Supported formats
    -----------------
    * .pdf            – pdfplumber + optional OCR fallback
    * .docx           – python-docx (headings + tables)
    * .xlsx           – openpyxl  (all sheets as labeled chunks)
    * .png/.jpg/.jpeg – PaddleOCR / Tesseract OCR
    * Plain text      – .txt, .md, .csv, .json, .py, .yaml, etc.

    Unsupported / binary types
    --------------------------
    Returns [] and logs a WARNING instead of crashing.
    This prevents a single bad file from dead-lettering the MinIO event queue.

    Returns
    -------
    [{"page": int, "text": str, ...}]
    """
    start = time.perf_counter()
    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    ext = path.suffix.lower()
    languages = languages or ["eng"]

    logger.info("Loading document", extra={"file": str(path), "ext": ext})

    # ── Explicit binary skip list ─────────────────────────────────────────────
    if ext in _SKIP_EXTENSIONS:
        logger.warning(
            "Skipping binary/artefact file — not suitable for ingestion",
            extra={"file": str(path), "ext": ext},
        )
        return []

    logger.info("Entering fallback loaders")

    pages: List[Dict[str, Any]] = []

    try:
        # ── PDF ──────────────────────────────────────────────────────────────
        if ext == ".pdf":
            from ingestion.pdf_loader import load_pdf
            pages = load_pdf(
                str(path),
                extract_tables=_env_bool("PDF_EXTRACT_TABLES", "true"),
                table_settings=None,
                max_pages=None,
                ocr_fallback=_env_bool("PDF_OCR_FALLBACK", "true"),
                ocr_min_text_chars=_env_int("PDF_OCR_MIN_TEXT_CHARS", 120),
                ocr_dpi=_env_int("PDF_OCR_DPI", 200),
                ocr_only_if_images=_env_bool("PDF_OCR_ONLY_IF_IMAGES", "true"),
                ocr_if_table_extraction_fails=_env_bool("PDF_OCR_IF_TABLE_FAILS", "false"),
                ocr_if_no_tables_found=_env_bool("PDF_OCR_IF_NO_TABLES", "false"),
            )

        # ── Images (OCR) ─────────────────────────────────────────────────────
        elif ext in {".png", ".jpg", ".jpeg"}:
            from ingestion.image_loader import load_image
            pages = load_image(str(path))

        # ── Word documents ────────────────────────────────────────────────────
        elif ext == ".docx":
            from ingestion.docx_loader import load_docx
            pages = load_docx(str(path))

        # ── Excel workbooks ───────────────────────────────────────────────────
        elif ext == ".xlsx":
            from ingestion.xlsx_loader import load_xlsx
            pages = load_xlsx(str(path))

        # ── Plain text / Markdown (section-aware splitting) ───────────────────
        elif ext in {".txt", ".md", ".rst", ".text"}:
            from ingestion.txt_loader import load_txt
            pages = load_txt(str(path))
            if not pages:
                logger.warning("Text file is empty — skipping", extra={"file": str(path)})
                return []

        # ── Other text-based formats (code, config, logs) ─────────────────────
        elif ext in _PLAIN_TEXT_EXTENSIONS:
            text = _read_text_file(path)
            if text:
                pages = [{"page": 1, "text": text, "source_type": "text"}]
            else:
                logger.warning("Text file is empty — skipping", extra={"file": str(path)})
                return []

        # ── Truly unsupported — graceful skip, no crash ───────────────────────
        else:
            logger.warning(
                "Unsupported document type — skipping file gracefully. "
                "Add extension to _PLAIN_TEXT_EXTENSIONS in loader_factory.py if text-based.",
                extra={"file": str(path), "ext": ext},
            )
            return []

    except Exception as exc:
        # Catch loader-level errors (corrupt file, missing dependency, etc.)
        # Log fully but return empty so the MinIO event is NOT dead-lettered.
        logger.error(
            "Loader raised an exception — skipping file",
            extra={"file": str(path), "ext": ext, "error": str(exc)},
            exc_info=True,
        )
        return []

    duration = round(time.perf_counter() - start, 2)
    logger.info(
        "Document loaded via fallback loader",
        extra={"pages": len(pages), "loader": "basic", "time_s": duration},
    )

    return pages
