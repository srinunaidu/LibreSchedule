# SPDX-License-Identifier: Apache-2.0
"""Optional SMTP mailer (B03a). Default-on but a no-op when not configured."""

from __future__ import annotations

import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage

from libreschedule.config import get_settings

logger = logging.getLogger("libreschedule.mailer")

_PLACEHOLDER_FROM = "noreply@example.invalid"


@dataclass(frozen=True)
class MailResult:
    ok: bool
    detail: str = ""


def _smtp_ready() -> tuple[bool, str]:
    """Return (ready, reason) for whether SMTP can actually send."""
    settings = get_settings()
    if not settings.smtp_enabled:
        return False, "SMTP is disabled."
    host = (settings.smtp_host or "").strip()
    from_addr = (settings.smtp_from or "").strip()
    if not host:
        return False, "SMTP is enabled but not configured."
    if not from_addr or from_addr.lower() == _PLACEHOLDER_FROM:
        return False, "SMTP is enabled but not configured."
    return True, ""


def smtp_configured() -> bool:
    ready, _ = _smtp_ready()
    return ready


def _build_message(*, to_email: str, subject: str, body: str) -> EmailMessage:
    settings = get_settings()
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)
    return msg


def _clean_smtp_text(value: object) -> str:
    """Normalise an SMTP error payload to a single short, safe line."""
    text = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else str(value)
    text = " ".join(text.split())
    return text[:300]


def _describe_exception(exc: Exception) -> str:
    """Return an actionable, sanitised description of an SMTP failure."""
    name = type(exc).__name__
    response = getattr(exc, "smtp_error", None)
    code = getattr(exc, "smtp_code", None)
    if response is not None:
        message = _clean_smtp_text(response)
        if code is not None and not message.startswith(str(code)):
            return f"{name} ({code}): {message}"
        return f"{name}: {message}"
    # smtplib.SMTPRecipientsRefused carries a mapping of recipient -> (code, msg).
    recipients = getattr(exc, "recipients", None)
    if isinstance(recipients, dict) and recipients:
        parts = []
        for recipient, payload in list(recipients.items())[:3]:
            if isinstance(payload, tuple) and len(payload) >= 2:
                line = f"{recipient}: {_clean_smtp_text(payload[0])} {_clean_smtp_text(payload[1])}"
                parts.append(line.strip())
            else:
                parts.append(f"{recipient}: {_clean_smtp_text(payload)}")
        return f"{name}: {'; '.join(parts)}"
    message = _clean_smtp_text(exc)
    return f"{name}: {message}" if message else name


def _send(msg: EmailMessage) -> MailResult:
    settings = get_settings()
    ready, reason = _smtp_ready()
    if not ready:
        if settings.smtp_enabled:
            logger.info("smtp_send_skipped", extra={"reason": reason})
        return MailResult(ok=False, detail=reason)
    try:
        with smtplib.SMTP(
            settings.smtp_host,
            settings.smtp_port,
            timeout=settings.smtp_timeout_seconds,
        ) as smtp:
            smtp.ehlo()
            if settings.smtp_tls:
                smtp.starttls()
                smtp.ehlo()
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password or "")
            smtp.send_message(msg)
    except Exception as exc:  # noqa: BLE001 - mail failures must never block approval
        detail = _describe_exception(exc)
        logger.warning("smtp_send_failed", extra={"error_type": type(exc).__name__})
        return MailResult(ok=False, detail=detail)
    return MailResult(ok=True, detail="sent")


def send_signup_approved(*, to_email: str, display_name: str, login_url: str) -> MailResult:
    """Send an approval confirmation. Best-effort; never raises."""
    subject = "Your OpenSchedule access is approved"
    name = display_name or "there"
    body = (
        f"Hello {name},\n\n"
        "Your OpenSchedule access request was approved. You can sign in now:\n"
        f"{login_url}\n\n"
        "If you did not request access, you can ignore this message.\n"
    )
    return _send(_build_message(to_email=to_email, subject=subject, body=body))


def send_test(*, to_email: str) -> MailResult:
    """Send an admin-triggered test email. Best-effort; never raises."""
    subject = "OpenSchedule SMTP test"
    body = "This is a test message from OpenSchedule. SMTP is configured."
    return _send(_build_message(to_email=to_email, subject=subject, body=body))
