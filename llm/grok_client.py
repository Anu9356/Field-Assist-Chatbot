# llm/grok_client.py
import os
import time
import json
import random
import requests
from typing import Dict, Any, Optional
from requests.exceptions import RequestException, Timeout, ConnectionError

from config import GROK_API_KEY
from api.logger import get_logger

logger = get_logger("llm.grok_client")

GROK_API_URL = "https://api.groq.com/openai/v1/chat/completions"

DEFAULT_MODEL = "llama-3.1-8b-instant"
DEFAULT_TEMPERATURE = 0.2
DEFAULT_MAX_RETRIES = 3
DEFAULT_TIMEOUT = 45


def _backoff_seconds(attempt: int) -> float:
    """
    Exponential backoff with jitter.
    attempt is 1..N
    """
    base = 1.6 ** (attempt - 1)  # 1.0, 1.6, 2.56...
    jitter = random.uniform(0.0, 0.6)
    return min(12.0, base + jitter)


def _safe_preview(text: str, n: int = 800) -> str:
    return (text or "")[:n]


def ask_grok(
    prompt: str,
    temperature: float = DEFAULT_TEMPERATURE,
    max_tokens: int = 512,
    response_format: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Calls Groq Chat Completions (OpenAI-compatible) and returns message.content as a string.
    - Retries transient failures (timeouts, 429, 5xx).
    - Logs useful diagnostics.
    - Never returns an empty string silently: raises RuntimeError after retries.
    """
    api_key = os.getenv("GROK_API_KEY") or GROK_API_KEY
    if not api_key:
        raise RuntimeError("GROK_API_KEY is missing. Set it in .env or config.py")

    model = os.getenv("GROK_MODEL", DEFAULT_MODEL)

    payload: Dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are a precise assistant. Follow instructions exactly."},
            {"role": "user", "content": prompt},
        ],
        "temperature": float(temperature),
        "max_tokens": int(max_tokens),
    }

    # Optional: Structured Outputs / JSON mode
    if response_format is not None:
        payload["response_format"] = response_format

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    last_err: Optional[str] = None

    for attempt in range(1, DEFAULT_MAX_RETRIES + 1):
        t0 = time.perf_counter()
        try:
            resp = requests.post(
                GROK_API_URL,
                headers=headers,
                json=payload,
                timeout=DEFAULT_TIMEOUT,
            )
            latency = round(time.perf_counter() - t0, 3)

            logger.info(
                "Groq API response",
                extra={"status": resp.status_code, "latency_s": latency, "attempt": attempt, "model": model},
            )

            # Handle non-2xx
            if resp.status_code < 200 or resp.status_code >= 300:
                body_preview = _safe_preview(resp.text, 1200)
                last_err = f"HTTP {resp.status_code}: {body_preview}"

                logger.error(
                    "Groq API error",
                    extra={"status": resp.status_code, "attempt": attempt, "body_preview": body_preview},
                )

                # Retry transient status codes
                if resp.status_code in (408, 429, 500, 502, 503, 504):
                    time.sleep(_backoff_seconds(attempt))
                    continue

                # Non-retryable errors: e.g. 400, 401, 403
                raise RuntimeError(f"Groq API non-retryable error: {last_err}")

            # Parse JSON
            try:
                data = resp.json()
            except Exception:
                body_preview = _safe_preview(resp.text, 1200)
                last_err = f"Invalid JSON response: {body_preview}"
                logger.error("Groq returned invalid JSON", extra={"attempt": attempt, "body_preview": body_preview})
                time.sleep(_backoff_seconds(attempt))
                continue

            choices = data.get("choices") or []
            if not choices:
                last_err = f"No choices in response: {_safe_preview(json.dumps(data), 1200)}"
                logger.error("Groq returned no choices", extra={"attempt": attempt})
                time.sleep(_backoff_seconds(attempt))
                continue

            message = (choices[0] or {}).get("message") or {}
            content = message.get("content")

            if content is None:
                last_err = f"Missing message.content: {_safe_preview(json.dumps(data), 1200)}"
                logger.error("Groq missing message.content", extra={"attempt": attempt})
                time.sleep(_backoff_seconds(attempt))
                continue

            content = str(content).strip()
            if not content:
                last_err = f"Empty content returned: {_safe_preview(json.dumps(data), 1200)}"
                logger.error("Groq returned empty content", extra={"attempt": attempt})
                time.sleep(_backoff_seconds(attempt))
                continue

            return content

        except (Timeout, ConnectionError) as e:
            last_err = f"Network error: {repr(e)}"
            logger.warning("Groq network error", extra={"attempt": attempt, "error": last_err})
            time.sleep(_backoff_seconds(attempt))
            continue
        except RequestException as e:
            last_err = f"Request error: {repr(e)}"
            logger.warning("Groq request exception", extra={"attempt": attempt, "error": last_err})
            time.sleep(_backoff_seconds(attempt))
            continue
        except Exception as e:
            last_err = f"Unexpected error: {repr(e)}"
            logger.exception("Groq unexpected exception", extra={"attempt": attempt})
            time.sleep(_backoff_seconds(attempt))
            continue

    raise RuntimeError(f"Groq failed after {DEFAULT_MAX_RETRIES} attempts. Last error: {last_err}")


def ask_grok_json(prompt: str, temperature: float = 0.0, max_tokens: int = 300) -> Dict[str, Any]:
    """
    JSON mode helper: requests JSON object output and parses it.
    Raises RuntimeError if parsing fails.
    """
    raw = ask_grok(
        prompt=prompt,
        temperature=temperature,
        max_tokens=max_tokens,
        response_format={"type": "json_object"},
    )

    cleaned = (raw or "").strip()

    # Fence stripping as safeguard
    if cleaned.startswith("```"):
        cleaned = cleaned.replace("```json", "").replace("```", "").strip()

    try:
        return json.loads(cleaned)
    except Exception:
        logger.error("Invalid JSON from LLM: %s", _safe_preview(cleaned, 1200))
        raise RuntimeError("LLM did not return valid JSON")
