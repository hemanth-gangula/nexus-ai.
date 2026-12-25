import uuid

import pandas as pd
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.alerts import slack
from app.alerts.emails import member_ids, send_alert_emails
from app.alerts.evaluator import evaluate_anomaly_rule, evaluate_threshold_rule
from app.email.sender import EmailSender
from app.models.alert import AlertEvent, AlertEventStatus, AlertMetricType, AlertRule
from app.repositories.alert_repository import AlertEventRepository, AlertRuleRepository
from app.services.notification_service import NotificationService


class InvalidRecipientsError(ValueError):
    pass


class AlertService:
    def __init__(
        self,
        session: AsyncSession,
        email_sender: EmailSender | None = None,
        slack_sender: "slack.SlackSender | None" = None,
    ):
        self.session = session
        self.rules = AlertRuleRepository(session)
        self.events = AlertEventRepository(session)
        # None: no emails or Slack messages (e.g. a caller that only manages
        # rules). Callers that notify pass an email sender; Slack then uses
        # `slack_sender`, or the real webhook client.
        self.email_sender = email_sender
        self.slack_sender = slack_sender

    async def clean_recipients(self, organization_id: uuid.UUID, user_ids: list[uuid.UUID]) -> list[str]:
        """Recipients must be current members of the organization: a rule
        can't be used to email arbitrary addresses."""
        unique = list(dict.fromkeys(user_ids))
        members = await member_ids(self.session, organization_id, unique)
        if len(members) != len(unique):
            raise InvalidRecipientsError("Alert emails can only go to members of this organization.")
        return [str(u) for u in unique]

    async def create_rule(
        self,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        dataset_id: uuid.UUID,
        rule_data: dict,
    ) -> AlertRule:
        rule_data = dict(rule_data)
        rule_data["email_recipient_ids"] = await self.clean_recipients(
            organization_id, rule_data.get("email_recipient_ids") or []
        )
        rule = AlertRule(
            organization_id=organization_id,
            dataset_id=dataset_id,
            created_by_user_id=user_id,
            **rule_data,
        )
        self.rules.add(rule)
        await self.session.commit()
        return rule

    async def update_rule(self, rule: AlertRule, updates: dict) -> AlertRule:
        updates = dict(updates)
        if updates.get("email_recipient_ids") is not None:
            updates["email_recipient_ids"] = await self.clean_recipients(
                rule.organization_id, updates["email_recipient_ids"]
            )
        for field, value in updates.items():
            if value is not None:
                setattr(rule, field, value)
        await self.session.commit()
        return rule

    async def delete_rule(self, rule: AlertRule) -> None:
        await self.rules.delete(rule)
        await self.session.commit()

    async def has_open_event(self, rule: AlertRule) -> bool:
        result = await self.session.execute(
            select(AlertEvent.id)
            .where(AlertEvent.alert_rule_id == rule.id, AlertEvent.status == AlertEventStatus.TRIGGERED)
            .limit(1)
        )
        return result.first() is not None

    async def evaluate_rule(
        self, rule: AlertRule, df: pd.DataFrame, *, skip_if_open: bool = False
    ) -> tuple[bool, str, float | None, AlertEvent | None]:
        """Evaluates against the dataset's current data - never a cached
        value. Raises AlertEvaluationError (propagated from app.alerts.
        evaluator) if the rule's configured column(s) no longer exist, so a
        broken rule is never silently reported as "fine"."""
        if rule.metric_type == AlertMetricType.THRESHOLD:
            result = evaluate_threshold_rule(
                df, rule.metric_column, rule.aggregation.value, rule.condition.value, rule.threshold_value
            )
        else:
            result = evaluate_anomaly_rule(df, rule.anomaly_columns)

        if not result["triggered"]:
            return False, result["message"], result["observed_value"], None
        # Scheduled checks don't repeat an alert nobody has acknowledged yet.
        if skip_if_open and await self.has_open_event(rule):
            return True, result["message"], result["observed_value"], None

        event = AlertEvent(
            alert_rule_id=rule.id,
            organization_id=rule.organization_id,
            observed_value=result["observed_value"],
            message=result["message"],
            severity=rule.severity,
            status=AlertEventStatus.TRIGGERED,
            details=result["details"],
        )
        self.events.add(event)
        await NotificationService(self.session).notify_members(
            rule.organization_id,
            kind="alert.triggered",
            title=f"Alert: {rule.name}",
            body=result["message"],
            link="/dashboard/alerts",
        )
        await self.session.commit()
        if self.email_sender is not None and rule.email_recipient_ids:
            outcome = await send_alert_emails(self.session, self.email_sender, rule, event)
            event.details = {**(event.details or {}), "emails": outcome}
            await self.session.commit()
        if self.email_sender is not None and rule.notify_slack:
            sender = self.slack_sender or slack.get_slack_sender()
            outcome = await slack.send_alert_to_slack(self.session, sender, rule, event)
            event.details = {**(event.details or {}), "slack": outcome}
            await self.session.commit()
        return True, result["message"], result["observed_value"], event

    async def set_event_status(self, event: AlertEvent, new_status: AlertEventStatus) -> AlertEvent:
        event.status = new_status
        await self.session.commit()
        return event
