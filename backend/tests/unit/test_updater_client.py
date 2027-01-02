# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import io
from email.message import Message
from typing import Any, Literal
from urllib.error import HTTPError

import pytest
from libreschedule.config import get_settings
from libreschedule.services import system_ops


def test_call_updater_rejects_non_localhost(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "updater_url", "https://example.com")
    monkeypatch.setattr(get_settings(), "updater_token", "secret-token")
    with pytest.raises(RuntimeError):
        system_ops._updater_url("/status")


def test_call_updater_allows_docker_host_gateway(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "updater_url", "http://host.docker.internal:9123")
    assert system_ops._updater_url("/status") == "http://host.docker.internal:9123/status"


def test_call_updater_sends_token_only_to_localhost(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "updater_url", "http://127.0.0.1:9123")
    monkeypatch.setattr(get_settings(), "updater_token", "secret-token")

    captured: dict[str, object] = {}

    class _Resp:
        def read(self, _n: int = -1) -> bytes:
            return b'{"status":"idle"}'

        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *a: object) -> Literal[False]:
            return False

    def fake_urlopen(req: Any, timeout: float | None = None) -> _Resp:
        captured["url"] = req.full_url
        captured["auth"] = req.headers.get("Authorization")
        captured["timeout"] = timeout
        return _Resp()

    monkeypatch.setattr(system_ops, "urlopen", fake_urlopen)
    out = system_ops._call_updater("GET", "/status", timeout=1.0)
    assert out["status"] == "idle"
    assert captured["url"] == "http://127.0.0.1:9123/status"
    assert captured["auth"] == "Bearer secret-token"


def test_call_updater_redacts_error_body(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "updater_url", "http://localhost:9123")
    monkeypatch.setattr(get_settings(), "updater_token", "secret-token")

    def fake_urlopen(req: Any, timeout: float | None = None) -> None:
        raise HTTPError(
            req.full_url,
            500,
            "err",
            hdrs=Message(),
            fp=io.BytesIO(b'{"error":"boom","token":"secret-token"}'),
        )

    monkeypatch.setattr(system_ops, "urlopen", fake_urlopen)
    out = system_ops._call_updater("POST", "/update", timeout=1.0)
    assert out["status"] == "failed"
    assert "secret-token" not in str(out)
