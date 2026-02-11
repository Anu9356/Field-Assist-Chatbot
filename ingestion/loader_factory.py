# ingestion/loader_factory.py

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
    # 1️⃣ Primary: unstructured with fallbacks
    # ─────────────────────────────────────────────
    # if _unstructured_available and _partition:
    #     for current_strategy in ["hi_res", "ocr_only", "fast"]:
    #         try:
    #             logger.info(f"Attempting unstructured partition with strategy='{current_strategy}'")
    #             elements = _partition(
    #                 filename=str(path),
    #                 strategy=current_strategy,
    #                 languages=languages,
    #                 infer_table_structure=True,  # optional
    #             )
    #             logger.info(f"unstructured ({current_strategy}) returned {len(elements)} raw elements")

    #             pages: Dict[int, List[str]] = {}
    #             for el in elements:
    #                 page = el.metadata.page_number or 1
    #                 text = (el.text or "").strip()
    #                 if text:
    #                     pages.setdefault(page, []).append(text)

    #             results = [
    #                 {"page": p, "text": "\n".join(t)}
    #                 for p, t in sorted(pages.items())
    #             ]

    #             logger.info(f"Processed to {len(results)} pages with text ({current_strategy})")

    #             if results:
    #                 duration = round(time.perf_counter() - start, 2)
    #                 logger.info(
    #                     "Document loaded via unstructured",
    #                     extra={"pages": len(results), "time": duration, "strategy": current_strategy}
    #                 )
    #                 return results

    #         except Exception as e:
    #             logger.error(f"unstructured ({current_strategy}) failed – trying next strategy", exc_info=True)

    #     logger.warning("All unstructured strategies returned empty/no usable text – forcing fallback")

    # ─────────────────────────────────────────────
    # 2️⃣ Fallback loaders
    # ─────────────────────────────────────────────
    logger.info("Entering fallback loaders")

    if ext == ".pdf":
        from ingestion.pdf_loader import load_pdf
        pages = load_pdf(str(path))

    elif ext in {".png", ".jpg", ".jpeg"}:
        from ingestion.image_loader import load_image
        pages = load_image(str(path))

    elif ext in {".txt", ".md"}:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            pages = [{"page": 1, "text": f.read().strip()}]

    else:
        raise ValueError(f"Unsupported document type: {ext}")

    logger.info(
        "Document loaded via fallback loader",
        extra={"pages": len(pages), "loader": "basic"}
    )

    return pages