import os
import time
import requests
import logging
from fastapi import HTTPException

logger = logging.getLogger("integration.n8n")

N8N_URL = os.getenv("N8N_WEBHOOK_URL", "http://n8n:5678/webhook/backend/agentic-action")
N8N_TOKEN = os.getenv("N8N_WEBHOOK_TOKEN", "super-secret-token")
N8N_FIELD_ASSIST_URL = os.getenv("N8N_FIELD_ASSIST_WEBHOOK_URL", "http://n8n:5678/webhook/field-assist")
TIMEOUT = int(os.getenv("N8N_TIMEOUT_SECONDS", "120"))  # increase timeout
MAX_RETRIES = int(os.getenv("N8N_MAX_RETRIES", "3"))


def _post_to_n8n(url: str, token: str, payload: dict, label: str):
    """POST a payload to n8n with retries and basic error handling."""
    if not url:
        raise HTTPException(status_code=500, detail=f"{label} not configured")

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}"
    }

    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.post(
                url,
                json=payload,
                headers=headers,
                timeout=TIMEOUT
            )

            if 200 <= response.status_code < 300:
                logger.info(f"{label} delivered successfully")

                try:
                    return response.json()
                except ValueError:
                    return {"message": "n8n responded but no JSON body returned"}

            last_error = f"HTTP {response.status_code}: {response.text}"
            logger.error(last_error)

        except Exception as e:
            last_error = str(e)
            logger.exception(f"N8N EXCEPTION -> {last_error}")

        time.sleep(2 ** (attempt - 1))

    logger.warning(
        f"{label} failed after all retries - continuing without n8n analysis",
        extra={"last_error": last_error}
    )
    return None


def send_to_n8n(payload: dict):
    """Send a payload to the main n8n webhook."""
    return _post_to_n8n(N8N_URL, N8N_TOKEN, payload, "N8N_WEBHOOK_URL")


def send_to_n8n_field_assist(payload: dict):
    """Send a payload to the field-assist n8n webhook."""
    return _post_to_n8n(N8N_FIELD_ASSIST_URL, N8N_TOKEN, payload, "N8N_FIELD_ASSIST_WEBHOOK_URL")
