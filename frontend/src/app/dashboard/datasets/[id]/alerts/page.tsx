"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { AlertRecipientPicker, recipientSummary, useOrgMembers } from "@/components/alert-recipients";
import { slackChannelName, useSlackSettings } from "@/components/slack-settings";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type {
  AlertAggregation,
  AlertCondition,
  AlertEventOut,
  AlertMetricType,
  AlertRuleOut,
  AlertSeverity,
  EvaluateAlertResponse,
} from "@/types/alerts";
import type { DatasetOut } from "@/types/dataset";

const CONDITIONS: { value: AlertCondition; label: string }[] = [
  { value: "gt", label: "greater than" },
  { value: "gte", label: "greater than or equal to" },
  { value: "lt", label: "less than" },
  { value: "lte", label: "less than or equal to" },
  { value: "eq", label: "equal to" },
];

const SEVERITIES: AlertSeverity[] = ["info", "warning", "critical"];

export default function DatasetAlertsPage() {
  const params = useParams<{ id: string }>();
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const queryClient = useQueryClient();
  const orgParams = { params: { organization_id: organizationId } };

  const [metricType, setMetricType] = useState<AlertMetricType>("threshold");
  const [name, setName] = useState("");
  const [severity, setSeverity] = useState<AlertSeverity>("warning");
  const [metricColumn, setMetricColumn] = useState("");
  const [aggregation, setAggregation] = useState<AlertAggregation>("sum");
  const [condition, setCondition] = useState<AlertCondition>("gt");
  const [thresholdValue, setThresholdValue] = useState("");
  const [anomalyColumns, setAnomalyColumns] = useState<string[]>([]);
  const [recipients, setRecipients] = useState<string[]>([]);
  const [notifySlack, setNotifySlack] = useState(false);
  const members = useOrgMembers(organizationId);
  const membership = useActiveMembership();
  const slack = useSlackSettings(organizationId, roleAtLeast(membership?.role, "analyst"));

  const datasetQuery = useQuery({
    queryKey: ["dataset", organizationId, params.id],
    queryFn: async () => {
      const { data } = await apiClient.get<DatasetOut>(`/ingestion/datasets/${params.id}`, orgParams);
      return data;
    },
    enabled: !!organizationId && !!params.id,
  });

  const rulesQuery = useQuery({
    queryKey: ["alert-rules", organizationId, params.id],
    queryFn: async () => {
      const { data } = await apiClient.get<AlertRuleOut[]>("/alerts/rules", {
        params: { organization_id: organizationId, dataset_id: params.id },
      });
      return data;
    },
    enabled: !!organizationId && !!params.id,
  });

  const eventsQuery = useQuery({
    queryKey: ["alert-events", organizationId],
    queryFn: async () => {
      const { data } = await apiClient.get<AlertEventOut[]>("/alerts/events", orgParams);
      return data;
    },
    enabled: !!organizationId,
  });

  const ruleEventCounts = new Map<string, number>();
  const ruleIds = new Set((rulesQuery.data ?? []).map((r) => r.id));
  for (const event of eventsQuery.data ?? []) {
    if (ruleIds.has(event.alert_rule_id)) {
      ruleEventCounts.set(event.alert_rule_id, (ruleEventCounts.get(event.alert_rule_id) ?? 0) + 1);
    }
  }
  const datasetEvents = (eventsQuery.data ?? []).filter((e) => ruleIds.has(e.alert_rule_id));

  const createMutation = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<AlertRuleOut>(
        `/alerts/datasets/${params.id}/rules`,
        {
          name,
          metric_type: metricType,
          severity,
          email_recipient_ids: recipients,
          notify_slack: notifySlack,
          ...(metricType === "threshold"
            ? {
                metric_column: metricColumn,
                aggregation,
                condition,
                threshold_value: Number(thresholdValue),
              }
            : { anomaly_columns: anomalyColumns }),
        },
        orgParams
      );
      return data;
    },
    onSuccess: () => {
      toast.success("Alert rule created");
      setName("");
      setThresholdValue("");
      setAnomalyColumns([]);
      setRecipients([]);
      setNotifySlack(false);
      queryClient.invalidateQueries({ queryKey: ["alert-rules", organizationId, params.id] });
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const evaluateMutation = useMutation({
    mutationFn: async (ruleId: string) => {
      const { data } = await apiClient.post<EvaluateAlertResponse>(
        `/alerts/rules/${ruleId}/evaluate`,
        {},
        orgParams
      );
      return data;
    },
    onSuccess: (data) => {
      if (data.triggered) {
        toast.error(data.message);
      } else {
        toast.success(data.message);
      }
      queryClient.invalidateQueries({ queryKey: ["alert-events", organizationId] });
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const toggleActiveMutation = useMutation({
    mutationFn: async ({ ruleId, isActive }: { ruleId: string; isActive: boolean }) => {
      const { data } = await apiClient.patch<AlertRuleOut>(
        `/alerts/rules/${ruleId}`,
        { is_active: isActive },
        orgParams
      );
      return data;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["alert-rules", organizationId, params.id] }),
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const deleteMutation = useMutation({
    mutationFn: async (ruleId: string) => {
      await apiClient.delete(`/alerts/rules/${ruleId}`, orgParams);
    },
    onSuccess: () => {
      toast.success("Alert rule deleted");
      queryClient.invalidateQueries({ queryKey: ["alert-rules", organizationId, params.id] });
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const acknowledgeMutation = useMutation({
    mutationFn: async ({ eventId, status }: { eventId: string; status: "acknowledged" | "resolved" }) => {
      const { data } = await apiClient.patch<AlertEventOut>(`/alerts/events/${eventId}`, { status }, orgParams);
      return data;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["alert-events", organizationId] }),
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const numericColumns = datasetQuery.data?.columns.filter(
    (c) => c.inferred_type === "integer" || c.inferred_type === "float"
  ) ?? [];
  const allColumnNames = datasetQuery.data?.columns.map((c) => c.name) ?? [];
  const numericColumnNames = numericColumns.map((c) => c.name);

  const canCreate =
    name.trim().length > 0 &&
    (metricType === "threshold" ? !!metricColumn && thresholdValue !== "" : anomalyColumns.length > 0);

  return (
    <div className="flex flex-col gap-8">
      <div>
        <h1 className="mb-1 text-xl font-semibold">Alerts &amp; Monitoring</h1>
        <p className="text-sm text-muted-foreground">
          Threshold rules reuse the same aggregation logic as Analytics &amp; BI; anomaly rules reuse the same Local
          Outlier Factor detector as Machine Learning. Evaluating a rule always re-reads the dataset&apos;s current
          data - never a cached value.
        </p>
      </div>

      <section className="card-pad">
        <h2 className="mb-4 text-base font-semibold">New alert rule</h2>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMutation.mutate();
          }}
          className="flex flex-col gap-3"
        >
          <div className="flex flex-wrap items-end gap-3">
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="label">Name</span>
              <input
                className="input"
                data-testid="alert-name-input"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Revenue drop"
              />
            </label>
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="label">Type</span>
              <select
                className="input"
                data-testid="alert-metric-type-select"
                value={metricType}
                onChange={(e) => setMetricType(e.target.value as AlertMetricType)}
              >
                <option value="threshold">Threshold</option>
                <option value="anomaly">Anomaly</option>
              </select>
            </label>
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="label">Severity</span>
              <select
                className="input"
                data-testid="alert-severity-select"
                value={severity}
                onChange={(e) => setSeverity(e.target.value as AlertSeverity)}
              >
                {SEVERITIES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {metricType === "threshold" ? (
            <div className="flex flex-wrap items-end gap-3">
              <label className="flex flex-col gap-1.5 text-sm">
                <span className="label">Metric column</span>
                <select
                  className="input"
                  data-testid="alert-metric-column-select"
                  value={metricColumn}
                  onChange={(e) => setMetricColumn(e.target.value)}
                >
                  <option value="">Select…</option>
                  {allColumnNames.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1.5 text-sm">
                <span className="label">Aggregation</span>
                <select
                  className="input"
                  value={aggregation}
                  onChange={(e) => setAggregation(e.target.value as AlertAggregation)}
                >
                  <option value="sum">Sum</option>
                  <option value="mean">Mean</option>
                </select>
              </label>
              <label className="flex flex-col gap-1.5 text-sm">
                <span className="label">Condition</span>
                <select
                  className="input"
                  data-testid="alert-condition-select"
                  value={condition}
                  onChange={(e) => setCondition(e.target.value as AlertCondition)}
                >
                  {CONDITIONS.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1.5 text-sm">
                <span className="label">Threshold value</span>
                <input
                  type="number"
                  className="input w-32"
                  data-testid="alert-threshold-value-input"
                  value={thresholdValue}
                  onChange={(e) => setThresholdValue(e.target.value)}
                />
              </label>
            </div>
          ) : (
            <div data-testid="alert-anomaly-columns" className="flex flex-wrap gap-2">
              {numericColumnNames.map((col) => (
                <button
                  key={col}
                  type="button"
                  onClick={() =>
                    setAnomalyColumns((prev) =>
                      prev.includes(col) ? prev.filter((c) => c !== col) : [...prev, col]
                    )
                  }
                  className={`rounded-full border px-3 py-1 text-xs ${
                    anomalyColumns.includes(col) ? "border-primary/50 bg-primary/10" : "border-border text-muted-foreground"
                  }`}
                >
                  {col}
                </button>
              ))}
            </div>
          )}

          <AlertRecipientPicker organizationId={organizationId} value={recipients} onChange={setRecipients} />

          {slack.data?.connected ? (
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                data-testid="alert-notify-slack"
                checked={notifySlack}
                onChange={(e) => setNotifySlack(e.target.checked)}
              />
              Also post to {slackChannelName(slack.data)}
            </label>
          ) : (
            slack.data && (
              <p className="text-xs text-muted-foreground">
                To post alerts to Slack, an admin can connect it on the <Link href="/dashboard/alerts" className="link">Alerts page</Link>.
              </p>
            )
          )}

          <button
            type="submit"
            data-testid="create-alert-rule-button"
            disabled={!canCreate || createMutation.isPending}
            className="w-fit btn-primary"
          >
            {createMutation.isPending ? "Creating…" : "Create rule"}
          </button>
        </form>
      </section>

      <section className="card-pad">
        <h2 className="mb-4 text-base font-semibold">Rules</h2>
        {rulesQuery.data?.length === 0 && (
          <p className="text-sm text-muted-foreground" data-testid="alert-rules-empty-state">
            No alert rules yet for this dataset.
          </p>
        )}
        <ul className="flex flex-col gap-2" data-testid="alert-rules-list">
          {rulesQuery.data?.map((rule) => (
            <li
              key={rule.id}
              data-testid="alert-rule-row"
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card shadow-card px-4 py-3 text-sm"
            >
              <div>
                <div className="font-medium">{rule.name}</div>
                <div className="text-xs text-muted-foreground">
                  {rule.metric_type === "threshold"
                    ? `${rule.metric_column} (${rule.aggregation}) ${rule.condition} ${rule.threshold_value}`
                    : `anomaly across ${rule.anomaly_columns.join(", ")}`}{" "}
                  · {rule.severity} · {rule.is_active ? "active" : "paused"} ·{" "}
                  {recipientSummary(rule.email_recipient_ids ?? [], members.data)}
                  {(ruleEventCounts.get(rule.id) ?? 0) > 0 && ` · ${ruleEventCounts.get(rule.id)} triggered`}
                </div>
              </div>
              <div className="flex gap-2">
                <button
                  onClick={() => evaluateMutation.mutate(rule.id)}
                  data-testid="evaluate-alert-rule-button"
                  disabled={evaluateMutation.isPending}
                  className="btn-secondary btn-sm"
                >
                  Evaluate now
                </button>
                <button
                  onClick={() => toggleActiveMutation.mutate({ ruleId: rule.id, isActive: !rule.is_active })}
                  className="btn-secondary btn-sm"
                >
                  {rule.is_active ? "Pause" : "Resume"}
                </button>
                <button
                  onClick={() => deleteMutation.mutate(rule.id)}
                  className="btn-danger btn-sm"
                >
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section className="card-pad">
        <h2 className="mb-4 text-base font-semibold">Triggered events</h2>
        {datasetEvents.length === 0 && (
          <p className="text-sm text-muted-foreground" data-testid="alert-events-empty-state">
            No alerts have triggered yet.
          </p>
        )}
        <ul className="flex flex-col gap-2" data-testid="alert-events-list">
          {datasetEvents.map((event) => (
            <li
              key={event.id}
              data-testid="alert-event-row"
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card shadow-card px-4 py-3 text-sm"
            >
              <div>
                <div>{event.message}</div>
                <div className="text-xs text-muted-foreground">
                  {event.severity} · {event.status}
                </div>
              </div>
              {event.status === "triggered" && (
                <div className="flex gap-2">
                  <button
                    onClick={() => acknowledgeMutation.mutate({ eventId: event.id, status: "acknowledged" })}
                    data-testid="acknowledge-alert-event-button"
                    className="btn-secondary btn-sm"
                  >
                    Acknowledge
                  </button>
                  <button
                    onClick={() => acknowledgeMutation.mutate({ eventId: event.id, status: "resolved" })}
                    className="btn-secondary btn-sm"
                  >
                    Resolve
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
