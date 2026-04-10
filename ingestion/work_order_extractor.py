import json
import re
import time
from typing import List, Dict, Any

from llm.grok_client import ask_grok
from api.logger import get_logger

logger = get_logger("ingestion.work_order_extractor")


# ──────────────────────────────────────────────────────────────
# CLEAN LLM OUTPUT
# ──────────────────────────────────────────────────────────────
def _clean_llm_output(text: str) -> str:
    """Normalize LLM output and extract JSON-like content."""
    if not text:
        return ""

    cleaned = text.strip()
    cleaned = cleaned.replace("```json", "").replace("```", "").strip()

    match = re.search(r"(\[.*\]|\{.*\})", cleaned, re.DOTALL)
    if match:
        cleaned = match.group(1)

    return cleaned.strip()


# ──────────────────────────────────────────────────────────────
# SAFE JSON PARSER
# ──────────────────────────────────────────────────────────────
def _safe_json_loads(text: str) -> Any:
    """Safely parse JSON, logging errors and returning None on failure."""
    try:
        return json.loads(text)
    except Exception:
        logger.exception("JSON parsing failed", extra={"preview": text[:300]})
        return None


# ──────────────────────────────────────────────────────────────
# CHUNK TEXT (VERY IMPORTANT)
# ──────────────────────────────────────────────────────────────
def _chunk_text(text: str, chunk_size: int = 6000) -> List[str]:
    """Split text into fixed-size chunks for LLM processing."""
    return [text[i:i + chunk_size] for i in range(0, len(text), chunk_size)]


# ──────────────────────────────────────────────────────────────
# LLM CALL WITH RETRY + RATE LIMIT HANDLING
# ──────────────────────────────────────────────────────────────
def _call_llm(prompt: str) -> str:
    """Call the LLM with retry on rate limits."""
    for attempt in range(3):
        try:
            return ask_grok(prompt, temperature=0.0, max_tokens=500)

        except Exception as e:
            if "rate limit" in str(e).lower():
                wait = 6 + attempt * 2
                logger.warning(f"Rate limit hit, retrying in {wait}s")
                time.sleep(wait)
                continue

            logger.exception("LLM call failed")
            return ""

    return ""


# ──────────────────────────────────────────────────────────────
# EXTRACT FROM SINGLE CHUNK
# ──────────────────────────────────────────────────────────────
def _extract_from_chunk(chunk: str) -> List[Dict[str, Any]]:
    """Extract work order entities from a single text chunk."""
    prompt = f"""
Extract ALL work orders from the document chunk.

Return strictly VALID JSON ARRAY ONLY.

Format:
[
  {{
    "work_order_id": "...",
    "scope": "...",
    "location": "...",
    "equipment_ids": ["..."],
    "tasks": "..."
  }}
]

Rules:
- location must be FULL ADDRESS
- tasks must include ALL tasks combined
- scope must be complete
- equipment_ids must be list
- DO NOT include explanation
- If none → return []

Chunk:
{chunk}
"""

    response = _call_llm(prompt)

    if not response:
        return []

    cleaned = _clean_llm_output(response)
    data = _safe_json_loads(cleaned)

    if isinstance(data, dict):
        data = [data]

    if not isinstance(data, list):
        return []

    results = []

    for wo in data:
        if not isinstance(wo, dict):
            continue

        work_order_id = str(wo.get("work_order_id", "")).strip()

        # if not work_order_id:
        #     continue

        results.append({
            # "work_order_id": work_order_id,
            "scope": str(wo.get("scope", "")).strip(),
            "location": str(wo.get("location", "")).strip(),
            "equipment_ids": wo.get("equipment_ids", []) or [],
            "tasks": str(wo.get("tasks", "")).strip(),
        })

    return results


# ──────────────────────────────────────────────────────────────
# MAIN FUNCTION (CHUNKED EXTRACTION)
# ──────────────────────────────────────────────────────────────
def extract_work_orders(text: str, document_name: str) -> List[Dict[str, Any]]:
    """Extract work orders from document text using chunked LLM calls."""
    logger.info("Starting extraction", extra={"doc": document_name})

    if not text:
        return []

    chunks = _chunk_text(text)

    logger.info("Chunks created", extra={"count": len(chunks)})

    all_results = []

    for i, chunk in enumerate(chunks):
        logger.info(f"Processing chunk {i + 1}/{len(chunks)}")

        chunk_results = _extract_from_chunk(chunk)

        all_results.extend(chunk_results)

    # ─────────────────────────────────────────────
    # DEDUPLICATION
    # ─────────────────────────────────────────────
    unique = {}

    for wo in all_results:
        key = wo["work_order_id"]
        if key not in unique:
            unique[key] = wo

    final_results = []

    for wo in unique.values():
        wo["document_name"] = document_name  # inject here
        final_results.append(wo)

    logger.info("Extraction completed", extra={"count": len(final_results)})

    return final_results
