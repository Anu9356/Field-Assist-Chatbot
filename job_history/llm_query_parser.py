from typing import Dict, Optional
from llm.grok_client import ask_grok_json
from api.logger import get_logger

logger = get_logger("search.llm_query_parser")


def extract_filters_with_llm(query: str) -> Dict[str, Optional[str]]:
    """
    Extract structured filters using Groq LLM
    """

    prompt = f"""
    You are an information extraction system.

    Extract structured fields from the user query.

    Fields:
    - equipment_id (e.g., P-147, COMP-22)
    - model_number (e.g., XR200)
    - job_type (Maintenance, Repair, Inspection)

    Rules:
    - Return ONLY valid JSON
    - If a field is not present, return null
    - Do NOT explain anything

    Example Output:
    {{
        "equipment_id": "P-147",
        "model_number": null,
        "job_type": "Maintenance"
    }}

    Query:
    {query}
    """

    try:
        result = ask_grok_json(prompt)

        extracted = {
            "equipment_id": result.get("equipment_id"),
            "model_number": result.get("model_number"),
            "job_type": result.get("job_type"),
        }

        logger.info("LLM extracted filters", extra={"query": query, "filters": extracted})

        return extracted

    except Exception as e:
        logger.error("LLM filter extraction failed", extra={"error": str(e), "query": query})

        return {
            "equipment_id": None,
            "model_number": None,
            "job_type": None,
        }