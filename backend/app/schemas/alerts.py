import uuid
from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from app.models.alert import AlertAggregation, AlertCondition, AlertEventStatus, AlertMetricType, AlertSeverity


class CreateAlertRuleRequest(BaseModel):
    name: str
    metric_type: AlertMetricType
    severity: AlertSeverity = AlertSeverity.WARNING
    metric_column: str | None = None
    aggregation: AlertAggregation = AlertAggregation.SUM
    condition: AlertCondition | None = None
    threshold_value: float | None = None
    anomaly_columns: list[str] = []
    email_recipient_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    notify_slack: bool = False

    @model_validator(mode="after")
    def _validate_shape_matches_metric_type(self):
        if self.metric_type == AlertMetricType.THRESHOLD:
            if not self.metric_column or self.condition is None or self.threshold_value is None:
                raise ValueError(
                    "Threshold alerts require metric_column, condition, and threshold_value"
                )
        else:
            if not self.anomaly_columns:
                raise ValueError("Anomaly alerts require at least one column in anomaly_columns")
        return self


class UpdateAlertRuleRequest(BaseModel):
    is_active: bool | None = None
    threshold_value: float | None = None
    severity: AlertSeverity | None = None
    # An empty list stops the emails; omit it to leave recipients unchanged.
    email_recipient_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)
    notify_slack: bool | None = None


class AlertRuleOut(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    name: str
    metric_type: AlertMetricType
    metric_column: str | None
    aggregation: AlertAggregation | None
    condition: AlertCondition | None
    threshold_value: float | None
    anomaly_columns: list[str]
    email_recipient_ids: list[uuid.UUID] = []
    notify_slack: bool = False
    severity: AlertSeverity
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class AlertEventOut(BaseModel):
    id: uuid.UUID
    alert_rule_id: uuid.UUID
    observed_value: float | None
    message: str
    severity: AlertSeverity
    status: AlertEventStatus
    details: dict
    created_at: datetime

    model_config = {"from_attributes": True}


class EvaluateAlertResponse(BaseModel):
    triggered: bool
    message: str
    observed_value: float | None
    event: AlertEventOut | None


class AcknowledgeAlertEventRequest(BaseModel):
    status: AlertEventStatus
