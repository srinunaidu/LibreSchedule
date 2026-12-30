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
        logger.warning("smtp_send_failed", extra={"error_type": type(exc).__name__})
        return MailResult(ok=False, detail=f"{type(exc).__name__}")
    return MailResult(ok=True, detail="sent")


def send_signup_approved(*, to_email: str, display_name: str, login_url: str) -> MailResult:
    """Send an approval confirmation. Best-effort; never raises."""
    subject = "Your LibreSchedule access is approved"
    name = display_name or "there"
    body = (
        f"Hello {name},\n\n"
        "Your LibreSchedule access request was approved. You can sign in now:\n"
        f"{login_url}\n\n"
        "If you did not request access, you can ignore this message.\n"
    )
    return _send(_build_message(to_email=to_email, subject=subject, body=body))


def send_test(*, to_email: str) -> MailResult:
    """Send an admin-triggered test email. Best-effort; never raises."""
    subject = "LibreSchedule SMTP test"
    body = "This is a test message from LibreSchedule. SMTP is configured."
    return _send(_build_message(to_email=to_email, subject=subject, body=body))
