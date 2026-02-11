# ingestion/image_loader.py
import logging
import time
from pathlib import Path
from typing import List, Dict, Any, Optional

from api.logger import get_logger

logger = get_logger("ingestion.image_loader")

# ────────────────────────────────────────────────
# Singleton PaddleOCR instance (heavy to initialize)
# ────────────────────────────────────────────────
_ocr_engine: Optional[Any] = None


def _get_ocr_engine() -> Any:
    """
    Lazy-load and cache PaddleOCR instance.
    Only initializes once per process.
    """
    global _ocr_engine
    if _ocr_engine is not None:
        return _ocr_engine

    start = time.perf_counter()
    try:
        logger.info("Initializing PaddleOCR (this may take a few seconds)")
        from paddleocr import PaddleOCR  # lazy import inside function

        _ocr_engine = PaddleOCR(
            use_angle_cls=True,
            lang="en",
            use_gpu=False,           # change to True if you have CUDA + paddlepaddle-gpu
            show_log=False           # suppress PaddleOCR internal logs
        )
        logger.info(f"PaddleOCR initialized in {time.perf_counter() - start:.2f} seconds")
        return _ocr_engine

    except ImportError as ie:
        logger.error("PaddleOCR or its dependencies not installed", exc_info=True)
        raise RuntimeError(
            "PaddleOCR is required for image OCR. "
            "Install with: pip install paddleocr paddlepaddle"
        ) from ie
    except Exception as e:
        logger.error("Failed to initialize PaddleOCR", exc_info=True)
        raise RuntimeError("PaddleOCR initialization failed") from e


def load_image(
    path: str,
    min_confidence: float = 0.4,           # optional: filter very low-confidence detections
    return_full_result: bool = False       # for debugging / advanced use
) -> List[Dict[str, Any]]:
    """
    Load and perform OCR on a single image file.

    Returns:
        List of page-like dicts (usually 1 item for single image):
        [{"text": str, "page": 1, ...}]

    Raises:
        FileNotFoundError, ValueError, RuntimeError
    """
    path = str(Path(path).resolve())  # normalize path

    log_extra = {"image_path": path}

    if not Path(path).is_file():
        logger.error("Image file not found", extra=log_extra)
        raise FileNotFoundError(f"Image not found: {path}")

    # Optional: basic file type check
    supported_ext = {".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".webp"}
    if Path(path).suffix.lower() not in supported_ext:
        logger.warning(
            "Uncommon image extension – OCR may fail",
            extra={**log_extra, "extension": Path(path).suffix}
        )

    try:
        ocr = _get_ocr_engine()

        start = time.perf_counter()
        logger.debug("Starting OCR on image", extra=log_extra)

        result = ocr.ocr(path, cls=True)  # cls=True reuses angle classification

        if not result or not result[0]:
            logger.warning("No text detected in image", extra=log_extra)
            text = ""
        else:
            # Filter by confidence if desired
            lines = []
            for line in result[0]:
                if len(line) >= 2:
                    bbox, (txt, conf) = line
                    if conf >= min_confidence:
                        lines.append(txt)
                    else:
                        logger.debug(
                            "Low confidence text skipped",
                            extra={**log_extra, "text": txt[:50], "conf": conf}
                        )

            text = " ".join(lines).strip()

        duration = time.perf_counter() - start
        logger.info(
            "OCR completed | chars: %d | time: %.2fs",
            len(text),
            duration,
            extra={**log_extra, "text_preview": text[:120] + "..." if text else "<empty>"}
        )

        page_data = {
            "text": text,
            "page": 1,
            "source_type": "image",
            "ocr_time_seconds": round(duration, 2),
        }

        if return_full_result:
            page_data["ocr_raw"] = result

        return [page_data]

    except Exception as e:
        logger.error(
            "OCR processing failed",
            exc_info=True,
            extra={**log_extra, "error_type": type(e).__name__}
        )
        if "paddle" in str(e).lower() or "onnx" in str(e).lower():
            detail = "PaddleOCR runtime error – check installation & model files"
        else:
            detail = str(e)

        raise RuntimeError(f"Failed to OCR image {path}: {detail}") from e