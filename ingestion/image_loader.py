# ingestion/image_loader.py
import time
from pathlib import Path
from typing import List, Dict, Any, Optional

from api.logger import get_logger

logger = get_logger("ingestion.image_loader")

# Cache engines
_paddle_ocr: Optional[Any] = None
_paddle_available: Optional[bool] = None
_tesseract_available: Optional[bool] = None


def _try_init_paddle() -> Optional[Any]:
    """
    Best-effort PaddleOCR init.
    Returns PaddleOCR instance, or None if not available.
    """
    global _paddle_ocr, _paddle_available

    if _paddle_available is False:
        return None
    if _paddle_ocr is not None:
        return _paddle_ocr

    start = time.perf_counter()
    try:
        logger.info("Initializing PaddleOCR (optional)")
        from paddleocr import PaddleOCR  # lazy import

        _paddle_ocr = PaddleOCR(
            use_angle_cls=True,
            lang="en",
            use_gpu=False,
            show_log=False,
        )
        _paddle_available = True
        logger.info("PaddleOCR initialized", extra={"time_s": round(time.perf_counter() - start, 2)})
        return _paddle_ocr
    except Exception as e:
        _paddle_available = False
        _paddle_ocr = None
        logger.warning("PaddleOCR not available; will fallback to Tesseract", extra={"error": str(e)})
        return None


def _check_tesseract_available() -> bool:
    """
    Best-effort check for pytesseract + Pillow.
    """
    global _tesseract_available
    if _tesseract_available is not None:
        return _tesseract_available

    try:
        import pytesseract  # noqa: F401
        from PIL import Image  # noqa: F401
        _tesseract_available = True
        logger.info("Tesseract OCR is available")
        return True
    except Exception as e:
        _tesseract_available = False
        logger.error("Tesseract OCR not available", extra={"error": str(e)})
        return False


def _ocr_with_paddle(image_path: str, min_confidence: float) -> Dict[str, Any]:
    """
    Returns {"text": "...", "engine": "paddle", "raw": optional}
    """
    ocr = _try_init_paddle()
    if ocr is None:
        return {"text": "", "engine": "paddle"}

    start = time.perf_counter()
    result = ocr.ocr(image_path, cls=True)

    lines = []
    if result and result[0]:
        for line in result[0]:
            if len(line) >= 2:
                _, (txt, conf) = line
                try:
                    conf_f = float(conf)
                except Exception:
                    conf_f = 0.0
                if conf_f >= min_confidence and (txt or "").strip():
                    lines.append(txt.strip())

    text = " ".join(lines).strip()
    return {
        "text": text,
        "engine": "paddle",
        "time_s": round(time.perf_counter() - start, 2),
        "raw": result,
    }


def _ocr_with_tesseract(image_path: str) -> Dict[str, Any]:
    """
    Returns {"text": "...", "engine": "tesseract"}
    """
    if not _check_tesseract_available():
        return {"text": "", "engine": "tesseract"}

    start = time.perf_counter()
    try:
        from PIL import Image
        import pytesseract

        img = Image.open(image_path)
        txt = pytesseract.image_to_string(img, lang="eng")
        text = (txt or "").strip()
        return {
            "text": text,
            "engine": "tesseract",
            "time_s": round(time.perf_counter() - start, 2),
        }
    except Exception as e:
        logger.exception("Tesseract OCR failed", extra={"image_path": image_path, "error": str(e)})
        return {"text": "", "engine": "tesseract"}


def load_image(
    path: str,
    min_confidence: float = 0.4,
    return_full_result: bool = False,
) -> List[Dict[str, Any]]:
    """
    Load and OCR a single image file.
    Tries PaddleOCR first (if available), then falls back to Tesseract.

    Returns:
        [{"text": str, "page": 1, ...}]
    """
    path = str(Path(path).resolve())
    log_extra = {"image_path": path}

    if not Path(path).is_file():
        logger.error("Image file not found", extra=log_extra)
        raise FileNotFoundError(f"Image not found: {path}")

    supported_ext = {".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".webp"}
    if Path(path).suffix.lower() not in supported_ext:
        logger.warning(
            "Uncommon image extension – OCR may fail",
            extra={**log_extra, "extension": Path(path).suffix},
        )

    # 1) Paddle attempt
    paddle_out = _ocr_with_paddle(path, min_confidence=min_confidence)
    text = (paddle_out.get("text") or "").strip()

    engine_used = "paddle"
    ocr_time = paddle_out.get("time_s", None)
    raw = paddle_out.get("raw", None)

    # 2) Fallback to Tesseract if Paddle produced nothing OR Paddle not available
    if not text:
        tess_out = _ocr_with_tesseract(path)
        text = (tess_out.get("text") or "").strip()
        engine_used = "tesseract"
        ocr_time = tess_out.get("time_s", None)
        raw = None

    if text:
        logger.info(
            "OCR completed",
            extra={
                **log_extra,
                "engine": engine_used,
                "chars": len(text),
                "time_s": ocr_time,
                "text_preview": (text[:120] + "...") if len(text) > 120 else text,
            },
        )
    else:
        logger.warning(
            "OCR produced empty text",
            extra={**log_extra, "engine": engine_used},
        )

    if not text:
        raise RuntimeError(
            "OCR produced empty text. Ensure either PaddleOCR+paddlepaddle works or Tesseract (pytesseract+Pillow) is installed."
        )

    page_data: Dict[str, Any] = {
        "text": text,
        "page": 1,
        "source_type": "image",
        "ocr_engine": engine_used,
    }
    if ocr_time is not None:
        page_data["ocr_time_seconds"] = ocr_time

    if return_full_result and engine_used == "paddle":
        page_data["ocr_raw"] = raw

    return [page_data]
