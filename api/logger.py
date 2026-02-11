# api/logger.py
import logging
import sys
import os
from typing import Optional

class RequestIdAdapter(logging.LoggerAdapter):
    """Adapter to inject request_id and other extras into log records"""
    def process(self, msg, kwargs):
        extra = kwargs.get('extra', {})
        request_id = self.extra.get('request_id', '-----')
        extra['request_id'] = request_id
        kwargs['extra'] = extra
        return msg, kwargs


def get_logger(
    name: str,
    request_id: Optional[str] = None,
    level: Optional[int] = None
) -> logging.LoggerAdapter:
    """
    Get a logger with optional request_id prefix.
    Uses JSON-like format in production, human-readable in dev.
    """
    logger = logging.getLogger(name)

    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)

        is_prod = os.getenv("ENVIRONMENT", "development").lower() in ("prod", "production")

        if is_prod:
            formatter = logging.Formatter(
                '{"time":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","request_id":"%(request_id)s","message":"%(message)s"}',
                datefmt="%Y-%m-%dT%H:%M:%S"
            )
        else:
            formatter = logging.Formatter(
                "%(asctime)s  %(levelname)-7s  %(name)-28s  [%(request_id)s]  %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S"
            )

        handler.setFormatter(formatter)
        logger.addHandler(handler)

        log_level = level or logging.INFO
        if os.getenv("LOG_LEVEL"):
            log_level = getattr(logging, os.getenv("LOG_LEVEL").upper(), logging.INFO)
        logger.setLevel(log_level)

    adapter = RequestIdAdapter(logger, {"request_id": request_id or "-----"})
    return adapter