"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, Hash, Mail } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { AlertRecipientPicker, recipientSummary, useOrgMembers } from "@/components/alert-recipients";
import { SlackSettingsCard, slackChannelName, useSlackSettings } from "@/components/slack-settings";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { timeAgo } from "@/lib/overview";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { AlertEventOut, AlertEventStatus, AlertRuleOut, AlertSeverity, EvaluateAlertResponse } from "@/types/alerts";
import type { DatasetOut } from "@/types/dataset";

const CONDITION_SYMBOL: Record<string, string> = { gt: ">", gte: "≥", lt: "<", lte: "≤", eq: "=" };
const SEVERITY_STYLE: Record<AlertSeverity, string> = {
  critical: "border-danger/30 bg-danger/10 text-danger",
  warning: "border-warning/30 bg-warning/10 text-warning",
  info: "border-border bg-muted/40 text-muted-foreground",
};
type SlackOutcome = { sent: boolean; error: string | null };

const STATUS_FILTERS: { value: "open" | "all" | AlertEventStatus; label: string }[] = [
  { value: "open", label: "Open" },
  { value: "acknowledged", label: "Acknowledged" },
  { value: "resolved", label: "Resolved" },
  { value: "all", label: "All" },
];

function describeRule(rule: AlertRuleOut): string {
  return rule.metric_type === "threshold"
    ? `${rule.aggregation} of ${rule.metric_column} ${CONDITION_SYMBOL[rule.condition ?? ""] ?? rule.condition} ${rule.threshold_value?.toLocaleString()}`
    : `unusual values in ${rule.anomaly_columns.join(", ")}`;
}

function SeverityBadge({ severity }: { severity: AlertSeverity }) {
  return <span className={`rounded-full border px-2 py-0.5 text-[11px] capitalize ${SEVERITY_STYLE[severity]}`}>{severity}</span>;
}

export default function AlertsPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const membership = useActiveMembership();
  const canEdit = roleAtLeast(membership?.role, "analyst");
  const canManageSlack = roleAtLeast(membership?.role, "admin");
  const queryClient = useQueryClient();
  const [statusFilter, setStatusFilter] = useState<(typeof STATUS_FILTERS)[number]["value"]>("open");
  const [editing, setEditing] = useState<string | null>(null);
  const [draftRecipients, setDraftRecipients] = useState<string[]>([]);
  const orgParams = { params: { organization_id: organizationId } };

  const rules = useQuery({
    queryKey: ["alert-rules", organizationId, "all"],
    queryFn: async () => (await apiClient.get<AlertRuleOut[]>("/alerts/rules", orgParams)).data,
    enabled: !!organizationId,
  });
  const events = useQuery({
    queryKey: ["alert-events", organizationId],
    queryFn: async () => (await apiClient.get<AlertEventOut[]>("/alerts/events", orgParams)).data,
    enabled: !!organizationId,
  });
  const datasets = useQuery({
    queryKey: ["datasets", organizationId],
    queryFn: async () => (await apiClient.get<DatasetOut[]>("/ingestion/datasets", orgParams)).data,
    enabled: !!organizationId,
  });
  const members = useOrgMembers(organizationId);
  const slack = useSlackSettings(organizationId, canEdit);

  const ruleById = useMemo(() => new Map((rules.data ?? []).map((r) => [r.id, r] as const)), [rules.data]);
  const datasetName = useMemo(
    () => new Map((datasets.data ?? []).map((d) => [d.id, d.name] as const)),
    [datasets.data]
  );

  const allEvents = (events.data ?? []).slice().sort((a, b) => b.created_at.localeCompare(a.created_at));
  const open = allEvents.filter((e) => e.status === "triggered");
  const visibleEvents = allEvents.filter((e) =>
    statusFilter === "all" ? true : statusFilter === "open" ? e.status === "triggered" : e.status === statusFilter
  );
  const activeRules = (rules.data ?? []).filter((r) => r.is_active);
  const emailingRules = (rules.data ?? []).filter((r) => (r.email_recipient_ids ?? []).length > 0);

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["alert-events", organizationId] });
    queryClient.invalidateQueries({ queryKey: ["alert-rules", organizationId] });
  };

  const setEventStatus = useMutation({
    mutationFn: async ({ id, status }: { id: string; status: "acknowledged" | "resolved" }) =>
      (await apiClient.patch<AlertEventOut>(`/alerts/events/${id}`, { status }, orgParams)).data,
    onSuccess: invalidate,
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const evaluate = useMutation({
    mutationFn: async (ruleId: string) =>
      (await apiClient.post<EvaluateAlertResponse>(`/alerts/rules/${ruleId}/evaluate`, {}, orgParams)).data,
    onSuccess: (data) => {
      const emails = data.event?.details?.emails as { sent: number; failed: number } | undefined;
      const slackOutcome = data.event?.details?.slack as SlackOutcome | undefined;
      if (data.triggered) {
        const parts = [data.event ? data.message : `${data.message} (already open — not repeated)`];
        if (emails) parts.push(`emailed ${emails.sent}${emails.failed ? `, ${emails.failed} failed` : ""}`);
        if (slackOutcome) parts.push(slackOutcome.sent ? "posted to Slack" : `Slack failed: ${slackOutcome.error}`);
        toast.error(parts.join(" · "));
      } else {
        toast.success(data.message);
      }
      invalidate();
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const updateRule = useMutation({
    mutationFn: async ({ id, body }: { id: string; body: Record<string, unknown> }) =>
      (await apiClient.patch<AlertRuleOut>(`/alerts/rules/${id}`, body, orgParams)).data,
    onSuccess: (rule, vars) => {
      if ("email_recipient_ids" in vars.body) {
        toast.success(`Saved who gets emails for “${rule.name}”`);
        setEditing(null);
      }
      if ("notify_slack" in vars.body) {
        toast.success(rule.notify_slack ? `“${rule.name}” will post to Slack` : `“${rule.name}” stopped posting to Slack`);
        queryClient.invalidateQueries({ queryKey: ["slack-settings", organizationId] });
      }
      invalidate();
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  return (
    <div className="flex flex-col gap-6">
      <div>
        <div className="eyebrow mb-3">Workspace</div>
        <h1 className="text-[1.75rem] font-semibold leading-tight sm:text-3xl">Alerts</h1>
        <p className="mt-2 max-w-3xl text-[15px] leading-relaxed text-muted-foreground">
          Every alert rule and triggered alert in this organization. Rules are checked automatically on a schedule;
          create new ones from a dataset&apos;s Alerts tab.
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        <Tile label="Open alerts" value={events.data ? open.length : null} tone={open.length ? "text-danger" : undefined} testId="tile-open-alerts" />
        <Tile label="Active rules" value={rules.data ? `${activeRules.length} of ${rules.data.length}` : null} testId="tile-active-rules" />
        <Tile label="Rules that send email" value={rules.data ? emailingRules.length : null} testId="tile-email-rules" />
      </div>

      <section className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="eyebrow-plain text-foreground/70">Triggered alerts</h2>
          <div className="flex gap-1" role="radiogroup" aria-label="Filter alerts">
            {STATUS_FILTERS.map((f) => (
              <button
                key={f.value}
                type="button"
                role="radio"
                aria-checked={statusFilter === f.value}
                data-testid="alert-status-filter"
                onClick={() => setStatusFilter(f.value)}
                className={`rounded-md px-2.5 py-1 text-xs ${
                  statusFilter === f.value ? "bg-primary/10 text-foreground" : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {f.label}
                {f.value === "open" && open.length > 0 && ` (${open.length})`}
              </button>
            ))}
          </div>
        </div>
        {events.isLoading && <div className="h-24 animate-pulse rounded-lg bg-muted/40" />}
        {events.error && <p className="text-sm text-danger">{extractErrorMessage(events.error)}</p>}
        {events.data && visibleEvents.length === 0 && (
          <p className="rounded-lg border border-dashed border-border px-4 py-6 text-center text-sm text-muted-foreground" data-testid="org-alert-events-empty">
            {statusFilter === "open" ? "Nothing needs attention right now." : "No alerts here."}
          </p>
        )}
        <ul className="flex flex-col gap-2" data-testid="org-alert-events">
          {visibleEvents.map((event) => {
            const rule = ruleById.get(event.alert_rule_id);
            const emails = event.details?.emails as { sent: number; failed: number } | undefined;
            const slackOutcome = event.details?.slack as SlackOutcome | undefined;
            return (
              <li
                key={event.id}
                data-testid="org-alert-event-row"
                data-status={event.status}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card px-4 py-3 text-sm shadow-card"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <SeverityBadge severity={event.severity} />
                    <span className="font-medium">{rule?.name ?? "Deleted rule"}</span>
                    {rule && (
                      <Link href={`/dashboard/datasets/${rule.dataset_id}/alerts`} className="text-xs text-muted-foreground hover:text-foreground">
                        on {datasetName.get(rule.dataset_id) ?? "a dataset"}
                      </Link>
                    )}
                  </div>
                  <div className="mt-1 text-xs text-muted-foreground">
                    {event.message} · {timeAgo(event.created_at)}
                    {event.status !== "triggered" && ` · ${event.status}`}
                    {emails && (
                      <span className="ml-1 inline-flex items-center gap-1">
                        · <Mail className="h-3 w-3" /> {emails.sent} sent{emails.failed ? `, ${emails.failed} failed` : ""}
                      </span>
                    )}
                    {slackOutcome && (
                      <span
                        className={`ml-1 inline-flex items-center gap-1 ${slackOutcome.sent ? "" : "text-danger"}`}
                        data-testid="org-alert-slack"
                        title={slackOutcome.error ?? undefined}
                      >
                        · <Hash className="h-3 w-3" /> {slackOutcome.sent ? "posted to Slack" : "Slack failed"}
                      </span>
                    )}
                  </div>
                </div>
                {canEdit && event.status === "triggered" && (
                  <div className="flex gap-2">
                    <button
                      type="button"
                      className="btn-secondary btn-sm"
                      data-testid="org-acknowledge-alert"
                      disabled={setEventStatus.isPending}
                      onClick={() => setEventStatus.mutate({ id: event.id, status: "acknowledged" })}
                    >
                      Acknowledge
                    </button>
                    <button
                      type="button"
                      className="btn-secondary btn-sm"
                      data-testid="org-resolve-alert"
                      disabled={setEventStatus.isPending}
                      onClick={() => setEventStatus.mutate({ id: event.id, status: "resolved" })}
                    >
                      Resolve
                    </button>
                  </div>
                )}
                {canEdit && event.status === "acknowledged" && (
                  <button
                    type="button"
                    className="btn-secondary btn-sm"
                    disabled={setEventStatus.isPending}
                    onClick={() => setEventStatus.mutate({ id: event.id, status: "resolved" })}
                  >
                    Resolve
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      </section>

      {canEdit && organizationId && <SlackSettingsCard organizationId={organizationId} canManage={canManageSlack} />}

      <section className="flex flex-col gap-3">
        <h2 className="eyebrow-plain text-foreground/70">Rules {rules.data && `(${rules.data.length})`}</h2>
        {rules.data?.length === 0 && (
          <div className="card-pad flex flex-col items-center gap-3 py-10 text-center" data-testid="org-alert-rules-empty">
            <BellRing className="h-8 w-8 text-muted-foreground" />
            <p className="font-medium">No alert rules yet</p>
            <p className="max-w-md text-sm text-muted-foreground">
              Open a dataset and use its Alerts tab to watch a number (like total revenue) or unusual values.
            </p>
            <Link href="/dashboard/datasets" className="btn-secondary btn-sm">
              Go to datasets
            </Link>
          </div>
        )}
        <ul className="flex flex-col gap-2" data-testid="org-alert-rules">
          {rules.data?.map((rule) => (
            <li
              key={rule.id}
              data-testid="org-alert-rule-row"
              className="flex flex-col gap-3 rounded-lg border border-border bg-card px-4 py-3 text-sm shadow-card"
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{rule.name}</span>
                    <SeverityBadge severity={rule.severity} />
                    {!rule.is_active && <span className="text-[11px] text-muted-foreground">Paused</span>}
                  </div>
                  <div className="mt-1 text-xs text-muted-foreground">
                    <Link href={`/dashboard/datasets/${rule.dataset_id}/alerts`} className="hover:text-foreground">
                      {datasetName.get(rule.dataset_id) ?? "Dataset"}
                    </Link>{" "}
                    · {describeRule(rule)} · <span data-testid="org-rule-recipients">{recipientSummary(rule.email_recipient_ids ?? [], members.data)}</span>
                    {rule.notify_slack && (
                      <span data-testid="org-rule-slack">
                        {" "}· posts to {slackChannelName(slack.data)}
                        {slack.data && !slack.data.connected && " (not connected)"}
                      </span>
                    )}
                  </div>
                </div>
                {canEdit && (
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      className="btn-secondary btn-sm"
                      data-testid="org-evaluate-rule"
                      disabled={evaluate.isPending}
                      onClick={() => evaluate.mutate(rule.id)}
                    >
                      Check now
                    </button>
                    <button
                      type="button"
                      className="btn-secondary btn-sm"
                      data-testid="org-edit-recipients"
                      onClick={() => {
                        setEditing(editing === rule.id ? null : rule.id);
                        setDraftRecipients(rule.email_recipient_ids ?? []);
                      }}
                    >
                      <Mail className="h-3.5 w-3.5" /> Emails
                    </button>
                    <button
                      type="button"
                      className="btn-secondary btn-sm"
                      data-testid="org-toggle-slack"
                      aria-pressed={rule.notify_slack}
                      disabled={updateRule.isPending || (!rule.notify_slack && !slack.data?.connected)}
                      title={!rule.notify_slack && !slack.data?.connected ? "Connect Slack first" : undefined}
                      onClick={() => updateRule.mutate({ id: rule.id, body: { notify_slack: !rule.notify_slack } })}
                    >
                      <Hash className="h-3.5 w-3.5" /> {rule.notify_slack ? "Slack on" : "Slack off"}
                    </button>
                    <button
                      type="button"
                      className="btn-secondary btn-sm"
                      disabled={updateRule.isPending}
                      onClick={() => updateRule.mutate({ id: rule.id, body: { is_active: !rule.is_active } })}
                    >
                      {rule.is_active ? "Pause" : "Resume"}
                    </button>
                  </div>
                )}
              </div>
              {editing === rule.id && (
                <div className="flex flex-col gap-3 border-t border-border pt-3">
                  <AlertRecipientPicker organizationId={organizationId} value={draftRecipients} onChange={setDraftRecipients} />
                  <div className="flex gap-2">
                    <button
                      type="button"
                      className="btn-primary btn-sm"
                      data-testid="org-save-recipients"
                      disabled={updateRule.isPending}
                      onClick={() => updateRule.mutate({ id: rule.id, body: { email_recipient_ids: draftRecipients } })}
                    >
                      Save
                    </button>
                    <button type="button" className="btn-secondary btn-sm" onClick={() => setEditing(null)}>
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function Tile({ label, value, tone, testId }: { label: string; value: number | string | null; tone?: string; testId: string }) {
  return (
    <div className="card p-4">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className={`mt-1 text-2xl font-semibold tabular-nums ${tone ?? ""}`} data-testid={testId}>
        {value ?? "—"}
      </div>
    </div>
  );
}
