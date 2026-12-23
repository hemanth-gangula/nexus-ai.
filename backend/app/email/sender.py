"""Outgoing email. Resend when RESEND_API_KEY is set; otherwise, outside
production, the message is written to the server log so the flow can be
tested locally. In production without a key nothing is sent (and a warning
is logged), rather than pretending an email went out."""

import logging
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import get_settings

logger = logging.getLogger("nexus.email")

RESEND_URL = "https://api.resend.com/emails"


@dataclass
class EmailMessage:
    to: str
    subject: str
    text: str
    html: str


class EmailSender(Protocol):
    async def send(self, message: EmailMessage) -> bool: ...


class ResendSender:
    def __init__(self, api_key: str, sender: str):
        self.api_key = api_key
        self.sender = sender

    async def send(self, message: EmailMessage) -> bool:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.post(
                    RESEND_URL,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={
                        "from": self.sender,
                        "to": [message.to],
                        "subject": message.subject,
                        "text": message.text,
                        "html": message.html,
                    },
                )
        except httpx.HTTPError as exc:
            logger.warning("Email to %s failed: %s", _mask(message.to), exc)
            return False
        if response.status_code >= 300:
            logger.warning("Email to %s rejected by Resend: %s", _mask(message.to), response.status_code)
            return False
        return True


class LogSender:
    """Development only: logs the message instead of sending it."""

    async def send(self, message: EmailMessage) -> bool:
        logger.info("[dev email] to=%s subject=%s\n%s", message.to, message.subject, message.text)
        return True


class DisabledSender:
    async def send(self, message: EmailMessage) -> bool:
        logger.warning("Email not sent to %s: no email provider configured (set RESEND_API_KEY)", _mask(message.to))
        return False


def _mask(address: str) -> str:
    name, _, domain = address.partition("@")
    return f"{name[:2]}***@{domain}"


def get_email_sender() -> EmailSender:
    settings = get_settings()
    if settings.resend_api_key:
        return ResendSender(settings.resend_api_key, settings.email_from)
    return DisabledSender() if settings.is_production else LogSender()
