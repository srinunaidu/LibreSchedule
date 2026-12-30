# SPDX-License-Identifier: Apache-2.0
"""Structured JSON logging with request ids and redaction."""

from __future__ import annotations

import contextvars
import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any, TextIO

REDACTED = "[REDACTED]"

# Keys whose values must never be logged (case-insensitive substring match).
SENSITIVE_KEY_PATTERN = re.compile(
    r"(password|passwd|secret|token|authorization|cookie|session|api[_-]?key|csrf|hash)",
    re.IGNORECASE,
)

# Keys that belong to the standard LogRecord and are not emitted as extras.
_RESERVED_RECORD_KEYS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "message",
        "module",
        "msecs",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "request_id",
        "stack_info",
        "taskName",
        "thread",
        "threadName",
    }
)

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "libreschedule_request_id", default=None
)


def is_sensitive_key(key: str) -> bool:
    """Return True when a log field name looks like a secret."""
    return bool(SENSITIVE_KEY_PATTERN.search(key))


def redact(key: str, value: Any) -> Any:
    """Redact a single log field value when its key is sensitive."""
    if is_sensitive_key(key):
        return REDACTED
    if isinstance(value, dict):
        return redact_mapping(value)
    if isinstance(value, list | tuple):
        return [redact(key, item) for item in value]
    return value


def redact_mapping(mapping: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of ``mapping`` with sensitive keys/values redacted."""
    return {str(key): redact(str(key), value) for key, value in mapping.items()}


class JsonFormatter(logging.Formatter):
    """Format log records as single-line JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = getattr(record, "request_id", None) or request_id_var.get()
        if request_id:
            payload["request_id"] = request_id
        for key, value in record.__dict__.items():
            if key in _RESERVED_RECORD_KEYS:
                continue
            payload[key] = redact(key, value)
        if record.exc_info and "exc_info" not in payload:
            # Exception text is logged server-side only; responses never include it.
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, separators=(",", ":"))


_CONFIGURED = False


def configure_logging(
    level: str = "INFO",
    *,
    force: bool = False,
    stream: TextIO | None = None,
) -> None:
    """Configure the ``libreschedule`` logger to emit JSON to stdout."""
    global _CONFIGURED
    logger = logging.getLogger("libreschedule")
    if _CONFIGURED and not force:
        logger.setLevel(level.upper())
        return
    handler = logging.StreamHandler(stream if stream is not None else sys.stdout)
    handler.setFormatter(JsonFormatter())
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(level.upper())
    logger.propagate = False
    _CONFIGURED = True
