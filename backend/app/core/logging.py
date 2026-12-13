"""Structured JSON logging with correlation ids and secret redaction."""

from __future__ import annotations

import contextvars
import json
import logging
import time
import uuid
from typing import Any

from app.security.redact import redact_text

correlation_id: contextvars.ContextVar[str] = contextvars.ContextVar("correlation_id", default="-")
execution_id: contextvars.ContextVar[str] = contextvars.ContextVar("execution_id", default="-")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "msg": redact_text(record.getMessage()),
            "correlation_id": correlation_id.get(),
            "execution_id": execution_id.get(),
        }
        extra = getattr(record, "ctx", None)
        if isinstance(extra, dict):
            payload.update({k: redact_text(str(v)) if isinstance(v, str) else v for k, v in extra.items()})
        if record.exc_info:
            payload["exc"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(level.upper())
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


def new_correlation_id() -> str:
    return uuid.uuid4().hex[:16]
