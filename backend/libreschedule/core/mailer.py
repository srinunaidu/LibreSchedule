# SPDX-License-Identifier: Apache-2.0
"""Optional SMTP mailer (B03a). Default-on but a no-op when not configured."""

from __future__ import annotations

import html
import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr

from libreschedule.config import get_settings

logger = logging.getLogger("libreschedule.mailer")

_PLACEHOLDER_FROM = "noreply@example.invalid"

_H2 = "margin:28px 0 10px;font-size:18px;line-height:26px;color:#0f172a;"
_P = "margin:0 0 16px;font-size:15px;line-height:24px;color:#334155;"
_MUTED = "margin:0 0 16px;font-size:14px;line-height:22px;color:#64748b;"
_LINK = "color:#2563eb;text-decoration:underline;"
_SMALL = "margin:0;font-size:13px;line-height:20px;color:#64748b;"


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


def _from_header(from_addr: str) -> str:
    if "<" in from_addr:
        return from_addr
    return formataddr(("OpenSchedule", from_addr))


def _build_message(
    *,
    to_email: str,
    subject: str,
    body: str,
    html_body: str | None = None,
) -> EmailMessage:
    settings = get_settings()
    msg = EmailMessage()
    msg["From"] = _from_header(settings.smtp_from)
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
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


def _site_url(site_url: str | None) -> str:
    if site_url:
        return site_url if site_url.endswith("/") else f"{site_url}/"
    return get_settings().base_url.rstrip("/") + "/"


def _absolute_url(site_url: str, path: str) -> str:
    return _site_url(site_url).rstrip("/") + "/" + path.lstrip("/")


def _html_button(url: str, label: str) -> str:
    safe_url = html.escape(url, quote=True)
    safe_label = html.escape(label)
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" '
        'style="margin:22px 0;">'
        '<tr><td style="border-radius:10px;background-color:#2563eb;">'
        f'<a href="{safe_url}" style="display:inline-block;padding:13px 22px;'
        "font-size:15px;font-weight:600;color:#ffffff;text-decoration:none;"
        f'border-radius:10px;">{safe_label}</a>'
        "</td></tr></table>"
    )


def _email_html(
    *,
    title: str,
    preheader: str,
    heading: str,
    lead: str,
    content: str,
    footer: str,
    site_url: str | None,
) -> str:
    safe_title = html.escape(title)
    safe_preheader = html.escape(preheader)
    safe_heading = html.escape(heading)
    safe_lead = html.escape(lead)
    logo_url = html.escape(
        _absolute_url(site_url or "", "brand/openschedule-logo-dark.png"), quote=True
    )
    return (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"  <title>{safe_title}</title>\n"
        "</head>\n"
        '<body style="margin:0;padding:0;background-color:#f4f6fb;'
        "font-family:'Google Sans','Inter',-apple-system,BlinkMacSystemFont,"
        "'Segoe UI',Roboto,Arial,sans-serif;color:#0f172a;\">\n"
        '  <div style="display:none;max-height:0;overflow:hidden;opacity:0;">'
        f"{safe_preheader}</div>\n"
        '  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'border="0" style="background-color:#f4f6fb;padding:32px 16px;">\n'
        "    <tr>\n"
        '      <td align="center">\n'
        '        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'border="0" style="max-width:640px;background-color:#ffffff;'
        'border:1px solid #e2e8f0;border-radius:16px;overflow:hidden;">\n'
        "          <tr>\n"
        '            <td style="padding:28px 32px 20px;border-bottom:1px solid #e2e8f0;">\n'
        f'              <img src="{logo_url}" alt="OpenSchedule" width="190" '
        'style="display:block;border:0;max-width:100%;height:auto;">\n'
        "            </td>\n"
        "          </tr>\n"
        "          <tr>\n"
        '            <td style="padding:32px 32px 8px;">\n'
        '              <h1 style="margin:0 0 12px;font-size:26px;line-height:34px;'
        f'color:#0f172a;">{safe_heading}</h1>\n'
        '              <p style="margin:0;font-size:16px;line-height:25px;'
        f'color:#475569;">{safe_lead}</p>\n'
        "            </td>\n"
        "          </tr>\n"
        "          <tr>\n"
        f'            <td style="padding:8px 32px 28px;">{content}</td>\n'
        "          </tr>\n"
        "          <tr>\n"
        '            <td style="padding:20px 32px;background-color:#f8fafc;'
        'border-top:1px solid #e2e8f0;">\n'
        f'              <p style="{_SMALL}">{footer}</p>\n'
        "            </td>\n"
        "          </tr>\n"
        "        </table>\n"
        "      </td>\n"
        "    </tr>\n"
        "  </table>\n"
        "</body>\n"
        "</html>"
    )


def _product_overview() -> str:
    return (
        "About OpenSchedule\n"
        "------------------\n"
        "OpenSchedule is a self-hosted, open-source (Apache-2.0) workforce scheduling "
        "platform for operations teams. It gives you the tools to plan shifts, match "
        "staffing to demand, and keep your data on your own infrastructure.\n\n"
        "Highlights:\n"
        "- Forecast demand: turn demand history into staffing forecasts with "
        "seasonality and trend-aware projections.\n"
        "- Build fair schedules: generate fair, constraint-aware schedules with a "
        "rules-driven scheduling engine.\n"
        "- Employee self-service: let staff view schedules, manage availability, "
        "request time off, and handle shift swaps.\n"
        "- Reports and admin: track coverage, fairness, and trends; import teams "
        "and data; manage roles, audit activity, and run backups.\n\n"
        "At a glance: Self-hosted | Open source (Apache-2.0) | Single-tenant\n\n"
    )


def _product_html() -> str:
    features = [
        (
            "Forecast demand",
            "Turn demand history into staffing forecasts with seasonality and "
            "trend-aware projections.",
        ),
        (
            "Build fair schedules",
            "Generate fair, constraint-aware schedules with a rules-driven scheduling engine.",
        ),
        (
            "Employee self-service",
            "Let staff view schedules, manage availability, request time off, "
            "and handle shift swaps.",
        ),
        (
            "Reports and admin",
            "Track coverage, fairness, and trends; import teams and data; manage "
            "roles, audit activity, and run backups.",
        ),
    ]
    rows = "".join(
        '<tr><td style="padding:10px 0;border-bottom:1px solid #eef2f8;">'
        f'<strong style="color:#0f172a;">{html.escape(title)}</strong><br>'
        f'<span style="color:#475569;font-size:14px;line-height:21px;">'
        f"{html.escape(description)}</span></td></tr>"
        for title, description in features
    )
    return (
        f'<h2 style="{_H2}">About OpenSchedule</h2>'
        f'<p style="{_P}">OpenSchedule is a self-hosted, open-source (Apache-2.0) '
        "workforce scheduling platform for operations teams. It gives you the tools "
        "to plan shifts, match staffing to demand, and keep your data on your own "
        "infrastructure.</p>"
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        f'border="0" style="margin:8px 0 14px;">{rows}</table>'
        f'<p style="{_MUTED}"><strong>At a glance:</strong> Self-hosted &middot; '
        "Open source (Apache-2.0) &middot; Single-tenant</p>"
    )


def _community_section(discord_url: str) -> str:
    url = discord_url.strip()
    if not url:
        return ""
    return (
        "Join the OpenSchedule community on Discord\n"
        "------------------------------------------\n"
        "Ask questions, follow development, share feedback, and contribute to the "
        f"project:\n{url}\n\n"
    )


def _community_html(discord_url: str) -> str:
    url = discord_url.strip()
    if not url:
        return ""
    safe_url = html.escape(url, quote=True)
    return (
        '<div style="margin:28px 0 8px;padding:22px;background-color:#eff6ff;'
        'border:1px solid #bfdbfe;border-radius:12px;">'
        f'<h2 style="margin:0 0 8px;font-size:18px;line-height:26px;color:#0f172a;">'
        "Join the OpenSchedule community</h2>"
        f'<p style="{_P}">Ask questions, follow development, share feedback, and '
        "contribute to the project on Discord.</p>"
        f"{_html_button(url, 'Join the Discord community')}"
        f'<p style="{_MUTED}"><a href="{safe_url}" style="{_LINK}">'
        f"{safe_url}</a></p>"
        "</div>"
    )


def _footer_html(site_url: str) -> str:
    safe_url = html.escape(_site_url(site_url), quote=True)
    return (
        "You received this email because you requested access to OpenSchedule. "
        "If this wasn't you, you can safely ignore this message.<br>"
        f'<a href="{safe_url}" style="{_LINK}">{safe_url}</a>'
    )


def send_signup_confirmation(
    *,
    to_email: str,
    display_name: str,
    reference_id: int,
    site_url: str,
    discord_url: str | None = None,
) -> MailResult:
    """Send a detailed request-received confirmation with product/community info."""
    subject = "We received your OpenSchedule access request"
    name = display_name or "there"
    community_url = discord_url if discord_url is not None else get_settings().discord_invite_url
    normalized_site = _site_url(site_url)
    body = (
        f"Hi {name},\n\n"
        "Thanks for requesting access to OpenSchedule! We've received your request "
        "and an administrator will review it shortly. There is nothing else you need "
        "to do right now.\n\n"
        f"Request reference: #{reference_id}\n\n"
        "What happens next\n"
        "-----------------\n"
        "1. An administrator reviews your access request.\n"
        "2. We email you again as soon as your access is approved.\n"
        "3. You sign in with the email address and password you set when requesting "
        "access.\n\n"
        f"{_product_overview()}"
        f"{_community_section(community_url)}"
        f"Learn more: {normalized_site}\n"
        "If you did not request access, you can safely ignore this message.\n"
    )
    safe_name = html.escape(name)
    safe_site = html.escape(normalized_site, quote=True)
    content = (
        f'<p style="{_P}">Hi {safe_name},</p>'
        f'<p style="{_P}">Thanks for requesting access to OpenSchedule! We\'ve '
        "received your request and an administrator will review it shortly. There "
        "is nothing else you need to do right now.</p>"
        '<div style="margin:20px 0;padding:16px 18px;background-color:#f8fafc;'
        'border:1px solid #e2e8f0;border-radius:12px;">'
        f'<div style="{_MUTED}margin:0 0 4px;">Request reference</div>'
        '<div style="font-size:18px;line-height:26px;font-weight:600;'
        f'color:#0f172a;">#{reference_id}</div></div>'
        f'<h2 style="{_H2}">What happens next</h2>'
        f'<ol style="{_P}padding-left:20px;">'
        '<li style="margin:0 0 8px;">An administrator reviews your access request.</li>'
        '<li style="margin:0 0 8px;">We email you again as soon as your access is '
        "approved.</li>"
        '<li style="margin:0 0 8px;">You sign in with the email address and password '
        "you set when requesting access.</li></ol>"
        f"{_product_html()}"
        f"{_community_html(community_url)}"
        f'<p style="{_MUTED}">Learn more at <a href="{safe_site}" style="{_LINK}">'
        f"{safe_site}</a>.</p>"
    )
    html_body = _email_html(
        title=subject,
        preheader=f"Your OpenSchedule access request is in — reference #{reference_id}.",
        heading="Your access request is in",
        lead="Thanks for your interest in OpenSchedule. We'll keep you posted as soon "
        "as an administrator reviews your request.",
        content=content,
        footer=_footer_html(normalized_site),
        site_url=normalized_site,
    )
    return _send(_build_message(to_email=to_email, subject=subject, body=body, html_body=html_body))


def send_signup_approved(
    *,
    to_email: str,
    display_name: str,
    login_url: str,
    discord_url: str | None = None,
    site_url: str | None = None,
) -> MailResult:
    """Send a detailed approval confirmation. Best-effort; never raises."""
    subject = "You're in — your OpenSchedule access is approved"
    name = display_name or "there"
    community_url = discord_url if discord_url is not None else get_settings().discord_invite_url
    normalized_site = _site_url(site_url)
    body = (
        f"Hi {name},\n\n"
        "Great news — your OpenSchedule access request has been approved. Your "
        "account is ready.\n\n"
        f"Sign in to OpenSchedule: {login_url}\n\n"
        "Get started\n"
        "-----------\n"
        "1. Sign in with the email address and password you used when requesting "
        "access.\n"
        "2. Explore your dashboard, schedules, and workspace.\n"
        "3. Join the OpenSchedule Discord community for updates and support.\n\n"
        f"{_product_overview()}"
        f"{_community_section(community_url)}"
        f"Explore OpenSchedule: {normalized_site}\n"
        "If you did not request access, you can safely ignore this message.\n"
    )
    safe_name = html.escape(name)
    safe_login = html.escape(login_url, quote=True)
    safe_site = html.escape(normalized_site, quote=True)
    content = (
        f'<p style="{_P}">Hi {safe_name},</p>'
        f'<p style="{_P}">Great news — your OpenSchedule access request has been '
        "approved. Your account is ready, and you can sign in with the email address "
        "and password you used when requesting access.</p>"
        f"{_html_button(login_url, 'Sign in to OpenSchedule')}"
        f'<p style="{_MUTED}">Or open this link: <a href="{safe_login}" '
        f'style="{_LINK}">{safe_login}</a></p>'
        f'<h2 style="{_H2}">Get started</h2>'
        f'<ol style="{_P}padding-left:20px;">'
        '<li style="margin:0 0 8px;">Sign in with the email address and password you '
        "used when requesting access.</li>"
        '<li style="margin:0 0 8px;">Explore your dashboard, schedules, and '
        "workspace.</li>"
        '<li style="margin:0 0 8px;">Join the OpenSchedule Discord community for '
        "updates and support.</li></ol>"
        f"{_product_html()}"
        f"{_community_html(community_url)}"
        f'<p style="{_MUTED}">Explore OpenSchedule at <a href="{safe_site}" '
        f'style="{_LINK}">{safe_site}</a>.</p>'
    )
    html_body = _email_html(
        title=subject,
        preheader="Your OpenSchedule access is approved. Sign in and get started.",
        heading="Your access is approved",
        lead="Welcome aboard — your OpenSchedule account is ready. Sign in with the "
        "email address and password you used when requesting access.",
        content=content,
        footer=_footer_html(normalized_site),
        site_url=normalized_site,
    )
    return _send(_build_message(to_email=to_email, subject=subject, body=body, html_body=html_body))


def send_test(*, to_email: str) -> MailResult:
    """Send an admin-triggered test email. Best-effort; never raises."""
    subject = "OpenSchedule SMTP test"
    body = "This is a test message from OpenSchedule. SMTP is configured."
    return _send(_build_message(to_email=to_email, subject=subject, body=body))


def send_notification_email(
    *,
    to_email: str,
    subject: str,
    body: str,
    link: str | None = None,
    site_url: str | None = None,
) -> MailResult:
    """Send a generic in-app notification copy by email (best-effort)."""
    target = to_email.strip()
    if not target:
        return MailResult(ok=False, detail="No recipient email.")
    clean_subject = (subject or "OpenSchedule notification")[:200]
    clean_body = (body or "")[:4000]
    url = _absolute_url(site_url or "", link) if link else _site_url(site_url)
    safe_body = html.escape(clean_body).replace("\n", "<br>")
    content = f'<p style="{_P}">{safe_body}</p>'
    if link:
        content += _html_button(url, "Open OpenSchedule")
    html_body = _email_html(
        title=clean_subject,
        preheader=clean_body[:180],
        heading=clean_subject,
        lead="You have a new update in OpenSchedule.",
        content=content,
        footer=_footer_html(site_url or ""),
        site_url=site_url,
    )
    text = clean_body + (f"\n\nOpen: {url}\n" if link else "\n")
    return _send(
        _build_message(to_email=target, subject=clean_subject, body=text, html_body=html_body)
    )
