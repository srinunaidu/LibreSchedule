# SPDX-License-Identifier: Apache-2.0
"""Unit tests for optional SMTP mailer (B03a)."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from typing import Literal

import pytest
from libreschedule.config import get_settings
from libreschedule.core import mailer


def _body_text(msg: EmailMessage) -> str:
    part = msg.get_body(preferencelist=("plain",))
    assert part is not None
    content = part.get_content()
    assert isinstance(content, str)
    return content


def _body_html(msg: EmailMessage) -> str:
    part = msg.get_body(preferencelist=("html",))
    assert part is not None
    content = part.get_content()
    assert isinstance(content, str)
    return content


def _reset_settings(monkeypatch: pytest.MonkeyPatch, **env: str) -> None:
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()


def test_smtp_disabled_skips_send(monkeypatch: pytest.MonkeyPatch) -> None:
    _reset_settings(monkeypatch, SMTP_ENABLED="false")

    class BadSMTP:
        def __init__(self, *args: object, **kwargs: object) -> None:
            raise AssertionError("SMTP should not be contacted when disabled")

    monkeypatch.setattr(smtplib, "SMTP", BadSMTP)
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
        def __init__(self, *args: object, **kwargs: object) -> None:
            raise OSError("nope")

    monkeypatch.setattr(smtplib, "SMTP", BadSMTP)
    result = mailer.send_test(to_email="a@example.com")
    assert result.ok is False
    assert "OSError" in result.detail
    get_settings.cache_clear()


def test_smtp_data_error_surfaces_server_response(monkeypatch: pytest.MonkeyPatch) -> None:
    _reset_settings(
        monkeypatch,
        SMTP_ENABLED="true",
        SMTP_HOST="localhost",
        SMTP_PORT="2525",
        SMTP_FROM="noreply@example.test",
        SMTP_TLS="false",
    )

    class RejectingSMTP:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def __enter__(self) -> RejectingSMTP:
            return self

        def __exit__(self, *args: object) -> Literal[False]:
            return False

        def ehlo(self) -> None:
            return None

        def starttls(self) -> None:
            return None

        def login(self, *args: object) -> None:
            return None

        def send_message(self, msg: EmailMessage) -> None:
            raise smtplib.SMTPDataError(
                550, b"The example.test domain is not verified.\nPlease verify."
            )

    monkeypatch.setattr(smtplib, "SMTP", RejectingSMTP)
    result = mailer.send_test(to_email="a@example.com")
    assert result.ok is False
    assert "SMTPDataError" in result.detail
    assert "550" in result.detail
    assert "not verified" in result.detail
    assert "\n" not in result.detail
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
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def __enter__(self) -> FakeSMTP:
            return self

        def __exit__(self, *args: object) -> Literal[False]:
            return False

        def ehlo(self) -> None:
            return None

        def starttls(self) -> None:
            return None

        def login(self, *args: object) -> None:
            return None

        def send_message(self, msg: EmailMessage) -> None:
            sent.append(msg)

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    result = mailer.send_signup_approved(
        to_email="user@example.com", display_name="User", login_url="http://localhost/signin"
    )
    assert result.ok is True
    assert len(sent) == 1
    assert sent[0]["To"] == "user@example.com"
    assert "approved" in sent[0]["Subject"].lower()
    assert "http://localhost/signin" in _body_text(sent[0])
    assert "https://discord.gg/mjJUwZjWEw" in _body_text(sent[0])
    assert "Sign in to OpenSchedule" in _body_html(sent[0])
    get_settings.cache_clear()


def test_signup_confirmation_includes_product_and_discord(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[EmailMessage] = []

    def fake_send(msg: EmailMessage) -> mailer.MailResult:
        sent.append(msg)
        return mailer.MailResult(ok=True, detail="sent")

    monkeypatch.setattr(mailer, "_send", fake_send)
    result = mailer.send_signup_confirmation(
        to_email="new@example.com",
        display_name="New Person",
        reference_id=42,
        site_url="https://app.openschedule.in/",
        discord_url="https://discord.gg/mjJUwZjWEw",
    )
    assert result.ok is True
    assert len(sent) == 1
    msg = sent[0]
    assert msg["To"] == "new@example.com"
    assert "OpenSchedule" in str(msg["From"])
    assert "received" in msg["Subject"].lower()
    body = _body_text(msg)
    assert "New Person" in body
    assert "#42" in body
    assert "https://app.openschedule.in/" in body
    assert "self-hosted, open-source" in body
    assert "Forecast demand" in body
    assert "What happens next" in body
    assert "https://discord.gg/mjJUwZjWEw" in body
    assert "contribute" in body


def test_signup_email_html_template_is_detailed_and_escapes_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[EmailMessage] = []

    def fake_send(msg: EmailMessage) -> mailer.MailResult:
        sent.append(msg)
        return mailer.MailResult(ok=True, detail="sent")

    monkeypatch.setattr(mailer, "_send", fake_send)
    result = mailer.send_signup_confirmation(
        to_email="new@example.com",
        display_name="<b>New Person</b>",
        reference_id=42,
        site_url="https://app.openschedule.in/",
        discord_url="https://discord.gg/mjJUwZjWEw",
    )
    assert result.ok is True
    html_body = _body_html(sent[0])
    assert "<b>New Person</b>" not in html_body
    assert "&lt;b&gt;New Person&lt;/b&gt;" in html_body
    assert "What happens next" in html_body
    assert "About OpenSchedule" in html_body
    assert "Forecast demand" in html_body
    assert "Join the OpenSchedule community" in html_body
    assert "https://discord.gg/mjJUwZjWEw" in html_body
    assert "brand/openschedule-logo-dark.png" in html_body
    assert "https://app.openschedule.in/" in html_body


def test_smtp_enabled_but_not_configured_is_noop(monkeypatch: pytest.MonkeyPatch) -> None:
    # Default-on but placeholder from / missing real config must not attempt SMTP.
    _reset_settings(
        monkeypatch,
        SMTP_ENABLED="true",
        SMTP_HOST="localhost",
        SMTP_FROM="noreply@example.invalid",
    )

    class BadSMTP:
        def __init__(self, *args: object, **kwargs: object) -> None:
            raise AssertionError("SMTP should not be contacted when not configured")

    monkeypatch.setattr(smtplib, "SMTP", BadSMTP)
    result = mailer.send_signup_approved(
        to_email="a@example.com", display_name="A", login_url="http://localhost/signin"
    )
    assert result.ok is False
    assert "not configured" in result.detail.lower()
    get_settings.cache_clear()


def test_smtp_enabled_empty_host_is_noop(monkeypatch: pytest.MonkeyPatch) -> None:
    _reset_settings(
        monkeypatch,
        SMTP_ENABLED="true",
        SMTP_HOST="",
        SMTP_FROM="real@example.com",
    )

    class BadSMTP:
        def __init__(self, *args: object, **kwargs: object) -> None:
            raise AssertionError("SMTP should not be contacted when host is empty")

    monkeypatch.setattr(smtplib, "SMTP", BadSMTP)
    result = mailer.send_test(to_email="a@example.com")
    assert result.ok is False
    assert "not configured" in result.detail.lower()
    get_settings.cache_clear()
