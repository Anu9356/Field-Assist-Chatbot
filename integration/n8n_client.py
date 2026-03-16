import os
import time
import requests
import logging
from fastapi import HTTPException

logger = logging.getLogger("integration.n8n")

N8N_URL = os.getenv("N8N_WEBHOOK_URL", "http://n8n:5678/webhook/backend/agentic-action")
N8N_TOKEN = os.getenv("N8N_WEBHOOK_TOKEN", "super-secret-token")
TIMEOUT = int(os.getenv("N8N_TIMEOUT_SECONDS", "120"))  # increase timeout
MAX_RETRIES = int(os.getenv("N8N_MAX_RETRIES", "3"))


def send_to_n8n(payload: dict):
    if not N8N_URL:
        raise HTTPException(status_code=500, detail="N8N_WEBHOOK_URL not configured")

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {N8N_TOKEN}"
    }

    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.post(
                N8N_URL,
                json=payload,
                headers=headers,
                timeout=TIMEOUT
            )

            if 200 <= response.status_code < 300:
                logger.info("n8n webhook delivered successfully")
                
                # 🔥 Return JSON response to FastAPI
                try:
                    return response.json()
                except ValueError:
                    return {"message": "n8n responded but no JSON body returned"}

            last_error = f"HTTP {response.status_code}: {response.text}"
            logger.error(last_error)

        except Exception as e:
            last_error = str(e)
            logger.exception(f"N8N EXCEPTION → {last_error}")

        time.sleep(2 ** (attempt - 1))

    # If all retries fail — return None so the caller can continue gracefully.
    # n8n is optional analysis; it must never crash the main RAG response.
    logger.warning(
        "n8n webhook failed after all retries — continuing without n8n analysis",
        extra={"last_error": last_error}
    )
    return None