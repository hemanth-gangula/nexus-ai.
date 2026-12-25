export type AlertMetricType = "threshold" | "anomaly";
export type AlertAggregation = "sum" | "mean";
export type AlertCondition = "gt" | "gte" | "lt" | "lte" | "eq";
export type AlertSeverity = "info" | "warning" | "critical";
export type AlertEventStatus = "triggered" | "acknowledged" | "resolved";

export interface AlertRuleOut {
  id: string;
  dataset_id: string;
  name: string;
  metric_type: AlertMetricType;
  metric_column: string | null;
  aggregation: AlertAggregation | null;
  condition: AlertCondition | null;
  threshold_value: number | null;
  anomaly_columns: string[];
  email_recipient_ids: string[];
  notify_slack: boolean;
  severity: AlertSeverity;
  is_active: boolean;
  created_at: string;
}

export interface AlertEventOut {
  id: string;
  alert_rule_id: string;
  observed_value: number | null;
  message: string;
  severity: AlertSeverity;
  status: AlertEventStatus;
  details: Record<string, unknown>;
  created_at: string;
}

export interface EvaluateAlertResponse {
  triggered: boolean;
  message: string;
  observed_value: number | null;
  event: AlertEventOut | null;
}
