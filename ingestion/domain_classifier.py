from typing import Tuple
from llm.grok_client import ask_grok_json
from api.logger import get_logger

logger = get_logger("ingestion.domain_classifier")


DOMAINS = [
    "equipment_manual",
    "safety_procedure",
    "workorders",
    "procedure_documents",
    "other",
]



def classify_document(text: str) -> str:
    """
    Returns:
        domain (str)
    """
    prompt = f"""
You are an industrial document classifier.

Classify the document into ONE domain.

Domains:
{DOMAINS}

Return ONLY valid JSON:
{{"domain": "..."}}

Document Content:
{text[:4000]}
"""
    try:
        result = ask_grok_json(prompt, temperature=0.0)

        domain = result.get("domain", "other")
        if domain not in DOMAINS:
            domain = "other"

        logger.info("Document classified", extra={"domain": domain})
        return domain

    except Exception:
        logger.exception("Document classification failed")
        return "other"
