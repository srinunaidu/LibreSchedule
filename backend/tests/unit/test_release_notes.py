# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import io
from email.message import Message
from typing import Any
from urllib.error import HTTPError

from libreschedule.services import system_ops


def test_release_notes_falls_back_to_docs_releases(monkeypatch: Any) -> None:
    calls: list[str] = []

    def fake_fetch_json(url: str, timeout: float) -> Any:
        calls.append(url)
        if url.endswith("/releases/latest"):
            raise HTTPError(url, 404, "Not Found", Message(), io.BytesIO(b"{}"))
        if url.endswith("/contents/docs/releases?ref=main"):
            return [
                {"name": "v0.4.0.md", "type": "file", "download_url": "http://raw/v0.4.0.md"},
                {"name": "v0.5.0.md", "type": "file", "download_url": "http://raw/v0.5.0.md"},
                {"name": "README.md", "type": "file", "download_url": "http://raw/README.md"},
            ]
        raise AssertionError(f"unexpected URL: {url}")

    def fake_fetch_text(url: str, timeout: float) -> str:
        assert url == "http://raw/v0.5.0.md"
        return "# v0.5.0\n\n## Highlights\n- New things\n"

    monkeypatch.setattr(system_ops, "_fetch_github_json", fake_fetch_json)
    monkeypatch.setattr(system_ops, "_fetch_text", fake_fetch_text)
    notes = system_ops.get_release_notes(repo="example/repo")
    assert notes["status"] == "ok"
    assert notes["tag"] == "v0.5.0"
    assert notes["body"].startswith("# v0.5.0")
    assert notes["html_url"].endswith("/docs/releases/v0.5.0.md")
    assert any("contents/docs/releases" in url for url in calls)
