"""Sending email: verification and password-reset links, through Resend's HTTP API."""

import logging

import httpx

from app.config import settings

log = logging.getLogger("app.email")


def email_enabled() -> bool:
    return bool(settings.resend_api_key) or settings.email_log


def app_url() -> str:
    """Links in emails point at the web app: the first allowed origin."""
    return settings.allowed_origins.split(",")[0].strip().rstrip("/")


def send_email(to: str, subject: str, text: str) -> None:
    """Send a plain-text email. Raises if Resend refuses it, so the caller can say so."""
    if not settings.resend_api_key:
        if settings.email_log:  # local development: read the link in the API's log
            log.info("email to %s: %s\n%s", to, subject, text)
        return
    response = httpx.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {settings.resend_api_key}"},
        json={"from": settings.email_from, "to": [to], "subject": subject, "text": text},
        timeout=10,
    )
    response.raise_for_status()
