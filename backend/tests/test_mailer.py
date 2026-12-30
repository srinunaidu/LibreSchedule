# SPDX-License-Identifier: Apache-2.0
"""Unit tests for optional SMTP mailer (B03a)."""

from __future__ import annotations

from email.message import EmailMessage

import pytest
from libreschedule.core import mailer
from libreschedule.config import get_settings


def _reset_settings(monkeypatch: pytest.MonkeyPatch, **env: str) -> None:
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()


def test_smtp_disabled_skips_send(monkeypatch: pytest.MonkeyPatch) -> None:
    _reset_settings(monkeypatch, SMTP_ENABLED="false")

    class BadSMTP:
        def __init__(self, *a, **k):  # noqa: ANN002, ANN003
            raise AssertionError("SMTP should not be contacted when disabled")

    monkeypatch.setattr(mailer.smtplib, "SMTP", BadSMTP)
    result = mailer.send_signup_approved(
        to_email="a@example.com", display_name="A", login_url="http://localhost/signin"
    )
    assert result.ok is False
    assert "disabled" in result.detail.lower()
    get_settings.cache_clear()


def test_smtp_failure_does_not_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    _reset_settings(
        monkeypatch,
        SMTP_ENABLED="true",
        SMTP_HOST="localhost",
        SMTP_PORT="2525",
        SMTP_FROM="noreply@example.test",
    )

    class BadSMTP:
        def __init__(self, *a, **k):  # noqa: ANN002, ANN003
            raise OSError("nope")

    monkeypatch.setattr(mailer.smtplib, "SMTP", BadSMTP)
    result = mailer.send_test(to_email="a@example.com")
    assert result.ok is False
    assert "OSError" in result.detail
    get_settings.cache_clear()


def test_smtp_enabled_sends_message(monkeypatch: pytest.MonkeyPatch) -> None:
    _reset_settings(
        monkeypatch,
        SMTP_ENABLED="true",
        SMTP_HOST="localhost",
        SMTP_PORT="2525",
        SMTP_FROM="noreply@example.test",
        SMTP_TLS="false",
    )

    sent: list[EmailMessage] = []

    class FakeSMTP:
        def __init__(self, *a, **k):  # noqa: ANN002, ANN003
            pass
        def __enter__(self):
            return self
        def __exit__(self, *a):  # noqa: ANN002
            return False
        def ehlo(self):
            return None
        def starttls(self):
            return None
        def login(self, *a):  # noqa: ANN002
            return None
        def send_message(self, msg: EmailMessage):
            sent.append(msg)

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    result = mailer.send_signup_approved(
        to_email="user@example.com", display_name="User", login_url="http://localhost/signin"
    )
    assert result.ok is True
    assert len(sent) == 1
    assert sent[0]["To"] == "user@example.com"
    assert "approved" in sent[0]["Subject"].lower()
    assert "http://localhost/signin" in sent[0].get_content()
    get_settings.cache_clear()
