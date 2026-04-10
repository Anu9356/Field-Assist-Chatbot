# api/logger.py
import logging
import sys
import os
import json
from typing import Optional

# Standard LogRecord attributes that should NOT be printed as extra fields
_STDLIB_ATTRS = frozenset({
    "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
    "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
    "created", "msecs", "relativeCreated", "thread", "threadName",
    "processName", "process", "message", "asctime", "request_id", "taskName",
})


class ExtraFieldFormatter(logging.Formatter):
    """
    Extends the standard formatter by appending all extra={} fields
    to the end of each log line as  key=value  pairs.

    Example output:
        2026-02-26 11:00:08  INFO     ingestion.loader_factory  [-----]  Loading document | file=myfile.pdf ext=.pdf
        2026-02-26 11:00:08  INFO     startup                   [-----]  Replaced existing document | file=report.xlsx deleted_chunks=5
        2026-02-26 11:00:08  INFO     startup                   [-----]  Ingestion done | file=report.xlsx chunks=24 domain=maintenance
    """

    def format(self, record: logging.LogRecord) -> str:
        """Format log records and append extra fields as key=value pairs."""
        # Let the parent build the base message string
        base = super().format(record)

        # Collect any extra fields the caller passed in
        extras = {
            k: v
            for k, v in record.__dict__.items()
            if k not in _STDLIB_ATTRS and not k.startswith("_")
        }

        if not extras:
            return base

        # Format extras as  key=value  pairs, quoting strings with spaces
        parts = []
        for k, v in extras.items():
            if isinstance(v, str) and (" " in v or v == ""):
                parts.append(f'{k}="{v}"')
            else:
                parts.append(f"{k}={v}")

        return f"{base} | {', '.join(parts)}"


class JsonFormatter(logging.Formatter):
    """
    Production JSON formatter – includes all extra fields as top-level keys.
    """

    def format(self, record: logging.LogRecord) -> str:
        """Render the log record as a JSON object string."""
        record.message = record.getMessage()

        payload = {
            "time":       self.formatTime(record, self.datefmt),
            "level":      record.levelname,
            "logger":     record.name,
            "request_id": getattr(record, "request_id", "-----"),
            "message":    record.message,
        }

        # Merge all extra fields
        for k, v in record.__dict__.items():
            if k not in _STDLIB_ATTRS and not k.startswith("_") and k not in payload:
                payload[k] = v

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, default=str)


class RequestIdAdapter(logging.LoggerAdapter):
    """Injects request_id and any adapter-level extras into every log record."""

    def process(self, msg, kwargs):
        """Attach request_id to every log record via extra fields."""
        extra = kwargs.get("extra", {})
        extra["request_id"] = self.extra.get("request_id", "-----")
        kwargs["extra"] = extra
        return msg, kwargs


def get_logger(
    name: str,
    request_id: Optional[str] = None,
    level: Optional[int] = None,
) -> logging.LoggerAdapter:
    """
    Return a logger that prints the message AND all extra={} fields.

    Dev format (default):
        2026-02-26 11:00:08  INFO     startup  [-----]  Ingestion done | file=eq001.pdf chunks=24

    Prod format (ENVIRONMENT=production):
        {"time":"...","level":"INFO","logger":"startup","message":"Ingestion done","file":"eq001.pdf","chunks":24}
    """
    logger = logging.getLogger(name)

    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)

        is_prod = os.getenv("ENVIRONMENT", "development").lower() in ("prod", "production")

        if is_prod:
            formatter = JsonFormatter(datefmt="%Y-%m-%dT%H:%M:%S")
        else:
            formatter = ExtraFieldFormatter(
                fmt="%(asctime)s  %(levelname)-7s  %(name)-28s  [%(request_id)s]  %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )

        handler.setFormatter(formatter)

        log_level = level or logging.INFO
        if os.getenv("LOG_LEVEL"):
            log_level = getattr(logging, os.getenv("LOG_LEVEL").upper(), logging.INFO)
        logger.setLevel(log_level)
        logger.addHandler(handler)

    return RequestIdAdapter(logger, {"request_id": request_id or "-----"})
