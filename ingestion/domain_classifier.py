import os
from api.logger import get_logger

logger = get_logger("ingestion.domain_classifier")

# must match domain_schema.py
DEFAULT_DOMAIN = os.getenv("DEFAULT_DOMAIN", "equipment_manual")

def infer_domain_with_llm(_: str) -> str:
    logger.info("Domain detection disabled for POC; using DEFAULT_DOMAIN", extra={"domain": DEFAULT_DOMAIN})
    return DEFAULT_DOMAIN
