"""Slack messages for triggered alerts, through the organization's incoming
webhook (https://api.slack.com/messaging/webhooks).

The webhook URL is a secret (anyone holding it can post to the channel): it
is stored encrypted and only its last characters are ever shown. URLs are
limited to SLACK_WEBHOOK_HOSTS over https, so the setting can't be used to
make the server call arbitrary addresses."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from urllib.parse import urlparse

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.alert import AlertEvent, AlertRule, AlertSeverity
from app.models.dataset import Dataset
from app.models.organization import Organization
from app.security.secret_box import SecretUnreadable, decrypt

logger = logging.getLogger("nexus.alerts")

SEVERITY_EMOJI = {
    AlertSeverity.INFO: ":information_source:",
    AlertSeverity.WARNING: ":warning:",
    AlertSeverity.CRITICAL: ":rotating_light:",
}

# What Slack's webhook errors mean, in words an admin can act on.
SLACK_ERRORS = {
    "invalid_token": "Slack doesn't recognise this webhook. Create a new one and reconnect.",
    "no_service": "This webhook was removed in Slack. Create a new one and reconnect.",
    "no_team": "The Slack workspace for this webhook no longer exists.",
    "team_disabled": "The Slack workspace for this webhook is disabled.",
    "channel_is_archived": "The Slack channel is archived. Unarchive it or connect another channel.",
    "action_prohibited": "A Slack admin has blocked this webhook.",
    "posting_to_general_channel_denied": "Only Slack admins can post to this channel.",
    "invalid_payload": "Slack rejected the message format.",
}


class InvalidWebhookError(ValueError):
    pass


def validate_webhook_url(url: str) -> str:
    url = url.strip()
    parsed = urlparse(url)
    hosts = [h.strip().lower() for h in get_settings().slack_webhook_hosts.split(",") if h.strip()]
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in hosts:
        raise InvalidWebhookError("Paste a Slack incoming webhook URL (https://hooks.slack.com/services/...).")
    if not parsed.path.startswith("/services/") or parsed.username or parsed.password or parsed.port:
        raise InvalidWebhookError("Paste a Slack incoming webhook URL (https://hooks.slack.com/services/...).")
    if len(url) > 500:
        raise InvalidWebhookError("That URL is too long to be a Slack webhook.")
    return url


def webhook_hint(url: str) -> str:
    """Enough to recognise the webhook without revealing it."""
    return f"hooks.slack.com/services/…{url[-4:]}"


def escape(text: str) -> str:
    # Slack mrkdwn control characters.
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


@dataclass
class SlackResult:
    ok: bool
    error: str | None = None


class SlackSender(Protocol):
    async def post(self, webhook_url: str, payload: dict) -> SlackResult: ...


class HttpSlackSender:
    async def post(self, webhook_url: str, payload: dict) -> SlackResult:
        try:
            async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
                response = await client.post(webhook_url, json=payload)
        except httpx.HTTPError as exc:
            logger.warning("Slack post failed: %s", type(exc).__name__)
            return SlackResult(False, "Couldn't reach Slack. Try again later.")
        if response.status_code == 200:
            return SlackResult(True)
        code = response.text.strip()[:60]
        logger.warning("Slack rejected the alert message: %s %s", response.status_code, code)
        return SlackResult(False, SLACK_ERRORS.get(code, f"Slack answered {response.status_code} ({code or 'no reason given'})."))


def get_slack_sender() -> SlackSender:
    return HttpSlackSender()


def alert_payload(rule: AlertRule, event: AlertEvent, dataset_name: str) -> dict:
    link = f"{get_settings().frontend_base_url.rstrip('/')}/dashboard/alerts"
    severity = rule.severity.value.capitalize()
    observed = f"{event.observed_value:,.2f}" if event.observed_value is not None else "n/a"
    emoji = SEVERITY_EMOJI.get(rule.severity, ":bell:")
    title = f"{emoji} {severity} alert: {escape(rule.name)}"
    return {
        # Shown in notifications and by clients that can't render blocks.
        "text": f"{severity} alert: {rule.name}. {event.message}",
        "blocks": [
            {"type": "section", "text": {"type": "mrkdwn", "text": f"*{title}*\n{escape(event.message)}"}},
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Dataset*\n{escape(dataset_name)}"},
                    {"type": "mrkdwn", "text": f"*Observed value*\n{observed}"},
                ],
            },
            {
                "type": "actions",
                "elements": [
                    {"type": "button", "text": {"type": "plain_text", "text": "Review in NEXUS AI"}, "url": link}
                ],
            },
        ],
    }


def test_payload(organization_name: str) -> dict:
    text = f"NEXUS AI is connected. Alerts from {organization_name} that have Slack turned on will appear here."
    return {"text": text, "blocks": [{"type": "section", "text": {"type": "mrkdwn", "text": f":white_check_mark: {escape(text)}"}}]}


async def organization_webhook(session: AsyncSession, organization_id) -> tuple[str | None, str | None]:
    """(webhook URL, problem). Both None when Slack isn't connected."""
    org = await session.get(Organization, organization_id)
    if org is None or not org.slack_webhook_encrypted:
        return None, None
    try:
        return decrypt(org.slack_webhook_encrypted), None
    except SecretUnreadable:
        return None, "The saved Slack webhook can't be read (the encryption key changed). Reconnect Slack."


async def send_alert_to_slack(session: AsyncSession, sender: SlackSender, rule: AlertRule, event: AlertEvent) -> dict:
    """Posts the alert. Returns what happened, for the event's details; never raises."""
    url, problem = await organization_webhook(session, rule.organization_id)
    at = datetime.now(UTC).isoformat()
    if url is None:
        return {"sent": False, "error": problem or "Slack isn't connected for this organization.", "at": at}
    dataset = await session.get(Dataset, rule.dataset_id)
    result = await sender.post(url, alert_payload(rule, event, dataset.name if dataset else "a dataset"))
    return {"sent": result.ok, "error": result.error, "at": at}
