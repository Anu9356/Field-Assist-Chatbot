# llm/grok_client.py
import os
import time
import json
import requests
from typing import Optional, Dict, Any, Tuple
from requests.exceptions import RequestException, Timeout, ConnectionError
from config import GROK_API_KEY
from api.logger import get_logger
import random

logger = get_logger("llm.grok_client")

GROK_API_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "llama-3.1-8b-instant"   # <-- set to a currently supported Groq model in your env/config
DEFAULT_TEMPERATURE = 0.2
DEFAULT_MAX_RETRIES = 3
DEFAULT_TIMEOUT = 45

DEFAULT_SYSTEM_PROMPT = (
    "You are a helpful technical assistant. "
    "Answer ONLY using the provided context from documents. "
    "If the answer is not clearly and directly supported by the context, "
    "reply exactly: 'Insufficient information in the available documents.' "
    "Do not make up facts, speculate, or use external knowledge. "
    "Be concise, accurate, and professional."
)


def ask_grok(prompt: str, temperature: float = 0.2, max_tokens: int = 512):
    payload = {
        "model": os.getenv("GROK_MODEL", DEFAULT_MODEL),
        "messages": [{"role":"user","content": prompt}],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    for attempt in range(1, DEFAULT_MAX_RETRIES + 1):
        try:
            r = requests.post(
                GROK_API_URL,
                headers={
                    "Authorization": f"Bearer {GROK_API_KEY}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=DEFAULT_TIMEOUT,
            )

            if r.status_code == 429:
                # backoff with jitter
                wait = min(8.0, 0.5 * (2 ** (attempt - 1))) + random.uniform(0, 0.25)
                logger.warning(f"Groq 429 rate limit. Backing off {wait:.2f}s (attempt {attempt}/{DEFAULT_MAX_RETRIES})")
                time.sleep(wait)
                continue

            r.raise_for_status()
            data = r.json()
            return data["choices"][0]["message"]["content"]

        except (Timeout, ConnectionError) as e:
            wait = min(8.0, 0.5 * (2 ** (attempt - 1)))
            logger.warning(f"Groq transient error: {e}. Retrying in {wait:.2f}s")
            time.sleep(wait)
        except RequestException as e:
            # non-retryable
            logger.error(f"Groq API HTTP error {getattr(r,'status_code',None)}: {getattr(r,'text','')}")
            raise



def ask_grok_json(prompt: str, temperature: float = 0.0, max_tokens: int = 300) -> Dict[str, Any]:
    raw = ask_grok(prompt=prompt, temperature=temperature, max_tokens=max_tokens)

    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.replace("```json", "").replace("```", "").strip()

    try:
        return json.loads(cleaned)
    except Exception as e:
        logger.error("Invalid JSON from LLM: %s", cleaned)
        raise RuntimeError("LLM did not return valid JSON") from e
