"""Emails sent when an alert rule triggers.

Recipients are organization members chosen on the rule. Their addresses are
looked up when the alert fires, so people who have left the organization or
been deactivated are skipped automatically.
"""

import asyncio
import html
import logging
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.email.sender import EmailMessage, EmailSender
from app.models.alert import AlertEvent, AlertRule
from app.models.dataset import Dataset
from app.models.membership import Membership
from app.models.user import User

logger = logging.getLogger("nexus.alerts")

MAX_RECIPIENTS = 20


async def member_ids(session: AsyncSession, organization_id: uuid.UUID, user_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Which of `user_ids` are currently members of the organization."""
    if not user_ids:
        return set()
    result = await session.execute(
        select(Membership.user_id).where(
            Membership.organization_id == organization_id, Membership.user_id.in_(user_ids)
        )
    )
    return set(result.scalars())


async def recipient_addresses(session: AsyncSession, rule: AlertRule) -> list[str]:
    ids = [uuid.UUID(str(i)) for i in (rule.email_recipient_ids or [])]
    if not ids:
        return []
    result = await session.execute(
        select(User.email)
        .join(Membership, Membership.user_id == User.id)
        .where(
            Membership.organization_id == rule.organization_id,
            User.id.in_(ids),
            User.is_active.is_(True),
        )
    )
    return sorted(set(result.scalars()))


def build_alert_email(to: str, rule: AlertRule, event: AlertEvent, dataset_name: str) -> EmailMessage:
    link = f"{get_settings().frontend_base_url.rstrip('/')}/dashboard/alerts"
    severity = rule.severity.value.capitalize()
    observed = f"{event.observed_value:,.2f}" if event.observed_value is not None else "n/a"
    subject = f"[NEXUS AI] {severity} alert: {rule.name}"
    text = (
        f"{rule.name} triggered on {dataset_name}.\n\n"
        f"{event.message}\n"
        f"Observed value: {observed}\n"
        f"Severity: {severity}\n\n"
        f"Review and acknowledge it: {link}\n\n"
        "You get this email because you were added to this alert rule in NEXUS AI."
    )
    e = html.escape
    body = (
        f"<p><strong>{e(rule.name)}</strong> triggered on <strong>{e(dataset_name)}</strong>.</p>"
        f"<p>{e(event.message)}</p>"
        f"<p>Observed value: {e(observed)}<br>Severity: {e(severity)}</p>"
        f'<p><a href="{e(link)}">Review and acknowledge it</a></p>'
        '<p style="color:#666;font-size:12px">You get this email because you were added to this alert rule '
        "in NEXUS AI.</p>"
    )
    return EmailMessage(to=to, subject=subject, text=text, html=body)


async def send_alert_emails(
    session: AsyncSession, sender: EmailSender, rule: AlertRule, event: AlertEvent
) -> dict:
    """Sends one email per recipient. Never raises: a failed email must not
    undo the alert. Returns {"sent", "failed"} counts."""
    addresses = await recipient_addresses(session, rule)
    if not addresses:
        return {"sent": 0, "failed": 0}
    dataset = await session.get(Dataset, rule.dataset_id)
    dataset_name = dataset.name if dataset else "a dataset"
    messages = [build_alert_email(a, rule, event, dataset_name) for a in addresses]
    results = await asyncio.gather(*(sender.send(m) for m in messages), return_exceptions=True)
    sent = sum(1 for r in results if r is True)
    failed = len(results) - sent
    if failed:
        logger.warning("Alert %s: %d of %d emails failed", rule.id, failed, len(results))
    return {"sent": sent, "failed": failed}
