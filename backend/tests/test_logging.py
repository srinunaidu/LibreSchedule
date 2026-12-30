# SPDX-License-Identifier: Apache-2.0
"""Structured JSON logging: request_id propagation and redaction."""

from __future__ import annotations

import json
import logging

from fastapi.testclient import TestClient
from libreschedule.logging import (
    REDACTED,
    JsonFormatter,
    redact_mapping,
)

from tests.logging_utils import ListHandler


def test_redact_mapping_hides_secret_keys_recursively() -> None:
    payload = {
        "email": "analyst@example.com",
        "password": "hunter2",
        "password_hash": "$argon2id$...",
        "token": "abc",
        "access_token": "xyz",
        "authorization": "Bearer abc",
        "cookie": "ls_session=abc",
        "set-cookie": "ls_session=abc",
        "session_id": "s1",
        "csrf_token": "c1",
        "api_key": "k1",
        "nested": {"session_secret": "shh", "safe": 1},
        "items": [{"token": "t1"}, {"safe": 2}],
    }
    redacted = redact_mapping(payload)
    assert redacted["email"] == "analyst@example.com"
    for key in (
        "password",
        "password_hash",
        "token",
        "access_token",
        "authorization",
        "cookie",
        "set-cookie",
        "session_id",
        "csrf_token",
        "api_key",
    ):
        assert redacted[key] == REDACTED, key
    assert redacted["nested"] == {"session_secret": REDACTED, "safe": 1}
    assert redacted["items"] == [{"token": REDACTED}, {"safe": 2}]
    # The original mapping is not mutated.
    assert payload["password"] == "hunter2"


def test_json_formatter_emits_request_id_and_redacts_extras() -> None:
    record = logging.LogRecord(
        name="libreschedule.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="http_request",
        args=(),
        exc_info=None,
    )
    record.request_id = "req-123"
    record.method = "GET"
    record.password_hash = "$argon2id$..."
    record.token = "secret-token"
    output = JsonFormatter().format(record)
    assert "\n" not in output
    parsed = json.loads(output)
    assert parsed["message"] == "http_request"
    assert parsed["request_id"] == "req-123"
    assert parsed["level"] == "INFO"
    assert parsed["logger"] == "libreschedule.access"
    assert parsed["method"] == "GET"
    assert parsed["password_hash"] == REDACTED
    assert parsed["token"] == REDACTED
    assert "secret-token" not in output
    assert "$argon2id$" not in output


def _capture_access_logs() -> ListHandler:
    handler = ListHandler()
    handler.setFormatter(JsonFormatter())
    logging.getLogger("libreschedule.access").addHandler(handler)
    return handler


def test_access_log_contains_request_id_and_echoes_header(client: TestClient) -> None:
    handler = _capture_access_logs()
    try:
        response = client.get("/healthz", headers={"X-Request-ID": "req-abc-123"})
    finally:
        logging.getLogger("libreschedule.access").removeHandler(handler)
    assert response.status_code == 200
    assert response.headers["x-request-id"] == "req-abc-123"
    entries = [json.loads(line) for line in handler.messages]
    matching = [entry for entry in entries if entry.get("request_id") == "req-abc-123"]
    assert matching, handler.messages
    entry = matching[0]
    assert entry["message"] == "http_request"
    assert entry["path"] == "/healthz"
    assert entry["method"] == "GET"
    assert entry["status_code"] == 200
    assert isinstance(entry["duration_ms"], int | float)


def test_access_log_generates_request_id_when_header_invalid(client: TestClient) -> None:
    handler = _capture_access_logs()
    try:
        response = client.get("/healthz", headers={"X-Request-ID": "has spaces <script>"})
    finally:
        logging.getLogger("libreschedule.access").removeHandler(handler)
    generated = response.headers["x-request-id"]
    assert generated != "has spaces <script>"
    assert len(generated) == 32
    entries = [json.loads(line) for line in handler.messages]
    assert any(entry.get("request_id") == generated for entry in entries)


def test_access_log_never_records_query_string_secrets(client: TestClient) -> None:
    handler = _capture_access_logs()
    try:
        response = client.get("/healthz?token=super-secret-value")
    finally:
        logging.getLogger("libreschedule.access").removeHandler(handler)
    assert response.status_code == 200
    combined = "\n".join(handler.messages)
    assert "super-secret-value" not in combined
    entries = [json.loads(line) for line in handler.messages]
    assert entries[-1]["path"] == "/healthz"
