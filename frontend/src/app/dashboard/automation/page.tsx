"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Play, RefreshCw, Send, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { useOrgMembers } from "@/components/alert-recipients";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { timeAgo } from "@/lib/overview";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { N8nStatus, WorkflowDefinition, WorkflowExecutionOut } from "@/types/automation";

const STATUS_LABEL: Record<WorkflowExecutionOut["status"], string> = {
  pending_approval: "Needs approval",
  success: "Sent to n8n",
  failed: "Failed",
  dismissed: "Dismissed",
};

const STATUS_STYLE: Record<WorkflowExecutionOut["status"], string> = {
  pending_approval: "bg-warning/10 text-warning",
  success: "bg-success/10 text-success",
  failed: "bg-danger/10 text-danger",
  dismissed: "bg-muted text-muted-foreground",
};

export default function AutomationPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const role = useActiveMembership()?.role;
  const canRequest = roleAtLeast(role, "analyst");
  const canRun = roleAtLeast(role, "admin");
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);
  const [question, setQuestion] = useState("");
  const myId = useAuthStore((s) => s.user?.id);
  const members = useOrgMembers(organizationId);
  const nameOf = (userId: string | null) => {
    if (!userId) return "someone";
    if (userId === myId) return "you";
    const m = members.data?.find((x) => x.user_id === userId);
    return m ? m.full_name || m.email : "a former member";
  };
  const [dismissing, setDismissing] = useState<string | null>(null);
  const [dismissReason, setDismissReason] = useState("");

  const workflowsQuery = useQuery({
    queryKey: ["automation-workflows", organizationId],
    queryFn: async () =>
      (await apiClient.get<WorkflowDefinition[]>("/automation/workflows", { params: { organization_id: organizationId } }))
        .data,
    enabled: !!organizationId,
    staleTime: Infinity,
  });

  const statusQuery = useQuery({
    queryKey: ["automation-status", organizationId],
    queryFn: async () =>
      (await apiClient.get<N8nStatus>("/automation/status", { params: { organization_id: organizationId } })).data,
    enabled: !!organizationId,
    refetchInterval: 30_000,
  });

  const historyQuery = useQuery({
    queryKey: ["automation-history", organizationId],
    queryFn: async () =>
      (await apiClient.get<WorkflowExecutionOut[]>("/automation/history", { params: { organization_id: organizationId } }))
        .data,
    enabled: !!organizationId,
    // n8n's reply arrives a few seconds after a run: keep checking for a minute after one.
    refetchInterval: (query) => {
      const latestRun = query.state.data?.find((e) => e.direction === "outbound" && e.status === "success");
      return latestRun && Date.now() - new Date(latestRun.created_at).getTime() < 60_000 ? 3_000 : false;
    },
  });

  const workflows = workflowsQuery.data ?? [];
  const current = workflows.find((w) => w.name === selected) ?? workflows[0];
  const titleOf = (name: string) =>
    workflows.find((w) => w.name === name)?.title ??
    name.replace(/[_-]+/g, " ").replace(/^\w/, (c) => c.toUpperCase());
  const n8nDown = statusQuery.data ? !statusQuery.data.reachable : false;
  // "Ask the AI agents" sends a question to n8n, which passes it to /agents/ask.
  const needsQuestion = current?.name === "webhook_triggered_task";
  const missingQuestion = needsQuestion && !question.trim();
  const runPayload = (): Record<string, unknown> => (needsQuestion ? { question: question.trim() } : {});

  const triggerMutation = useMutation({
    mutationFn: async ({
      name,
      approved,
      payload,
    }: {
      name: string;
      approved: boolean;
      payload: Record<string, unknown>;
    }) =>
      (
        await apiClient.post<WorkflowExecutionOut>(
          "/automation/trigger",
          { workflow_name: name, payload, approved },
          { params: { organization_id: organizationId }, timeout: 100_000 }
        )
      ).data,
    onSuccess: (data) => {
      if (data.status === "pending_approval") {
        toast.message("Requested. An admin can approve and run it from the history below.");
      } else if (data.status === "success") {
        toast.success("Sent to n8n");
      } else {
        toast.error(data.error_message || "The workflow could not be started");
      }
      queryClient.invalidateQueries({ queryKey: ["automation-history", organizationId] });
      queryClient.invalidateQueries({ queryKey: ["automation-status", organizationId] });
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  // Approving updates the pending request itself (sent with its saved payload), so it can't run twice.
  const approveMutation = useMutation({
    mutationFn: async (executionId: string) =>
      (
        await apiClient.post<WorkflowExecutionOut>(
          `/automation/executions/${executionId}/approve`,
          {},
          { params: { organization_id: organizationId }, timeout: 100_000 }
        )
      ).data,
    onSuccess: (data) => {
      if (data.status === "success") toast.success("Sent to n8n");
      else toast.error(data.error_message || "The workflow could not be started");
      queryClient.invalidateQueries({ queryKey: ["automation-history", organizationId] });
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  // Admins turn down any pending request; the person who asked can withdraw their own.
  const dismissMutation = useMutation({
    mutationFn: async ({ id, reason }: { id: string; reason: string }) =>
      (
        await apiClient.post<WorkflowExecutionOut>(
          `/automation/executions/${id}/dismiss`,
          { reason: reason.trim() || null },
          { params: { organization_id: organizationId } }
        )
      ).data,
    onSuccess: (data) => {
      toast.success(data.triggered_by_user_id === myId ? "Request withdrawn" : "Request dismissed");
      setDismissing(null);
      setDismissReason("");
      // Show it closed right away rather than after the history refetch.
      queryClient.setQueryData<WorkflowExecutionOut[]>(["automation-history", organizationId], (old) =>
        old?.map((e) => (e.id === data.id ? data : e))
      );
      queryClient.invalidateQueries({ queryKey: ["automation-history", organizationId] });
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  return (
    <div className="flex flex-col gap-6">
      <div>
        <div className="eyebrow mb-3">AI &amp; automation</div>
        <h1 className="text-[1.75rem] font-semibold leading-tight sm:text-3xl">
          Workflow <em className="accent-word">automation</em>
        </h1>
        <p className="mt-2 max-w-3xl text-[15px] leading-relaxed text-muted-foreground">
          Start n8n workflows from NEXUS AI. Anyone with analyst access can request a run; only admins can send it to
          n8n.
        </p>
      </div>

      <N8nStatusBanner
        status={statusQuery.data}
        loading={statusQuery.isLoading}
        failed={statusQuery.isError}
        checking={statusQuery.isFetching}
        onRecheck={() => statusQuery.refetch()}
      />

      <div className="card-pad flex flex-col gap-4">
        <div className="grid gap-3 md:grid-cols-3" role="radiogroup" aria-label="Workflow">
          {workflows.map((w) => {
            const active = current?.name === w.name;
            return (
              <button
                key={w.name}
                type="button"
                role="radio"
                aria-checked={active}
                data-testid="workflow-option"
                onClick={() => setSelected(w.name)}
                className={`rounded-lg border p-4 text-left transition-colors ${
                  active ? "border-primary bg-primary/5" : "border-border hover:border-foreground/20"
                }`}
              >
                <div className="font-medium">{w.title}</div>
                <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{w.description}</p>
                <code className="mt-2 block text-[11px] text-muted-foreground">/webhook/{w.path}</code>
              </button>
            );
          })}
          {workflowsQuery.isLoading &&
            [0, 1, 2].map((i) => <div key={i} className="h-28 animate-pulse rounded-lg bg-muted/40" />)}
        </div>

        {canRequest && needsQuestion && (
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Question for the AI agents
            <input
              className="input text-sm"
              data-testid="workflow-question"
              maxLength={1000}
              placeholder="Which region had the highest revenue last month?"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
            />
          </label>
        )}

        {canRequest ? (
          <div className="flex flex-wrap items-center gap-3">
            <button
              onClick={() =>
                current && triggerMutation.mutate({ name: current.name, approved: false, payload: runPayload() })
              }
              data-testid="trigger-workflow-button"
              disabled={!current || triggerMutation.isPending || missingQuestion}
              className="btn-secondary"
            >
              <Send className="h-4 w-4" /> Request run
            </button>
            {canRun && (
              <button
                onClick={() =>
                  current && triggerMutation.mutate({ name: current.name, approved: true, payload: runPayload() })
                }
                data-testid="approve-trigger-button"
                disabled={!current || triggerMutation.isPending || n8nDown || missingQuestion}
                title={n8nDown ? "n8n isn't reachable, so the run would fail" : undefined}
                className="btn-primary"
              >
                <Play className="h-4 w-4" /> Run now
              </button>
            )}
            {canRun && n8nDown && (
              <span className="text-xs text-muted-foreground">&ldquo;Run now&rdquo; is off until n8n is reachable.</span>
            )}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">Viewers can see the history. Analysts and admins can start runs.</p>
        )}
      </div>

      <div>
        <h2 className="eyebrow-plain mb-3 text-foreground/70">History</h2>
        {historyQuery.data?.length === 0 && (
          <p className="text-sm text-muted-foreground" data-testid="automation-history-empty">
            No runs yet.
          </p>
        )}
        <ul className="flex flex-col gap-2" data-testid="automation-history-list">
          {historyQuery.data?.map((exec) => (
            <li
              key={exec.id}
              data-testid="automation-history-row"
              data-status={exec.status}
              className="flex items-center justify-between gap-4 rounded-lg border border-border bg-card px-4 py-3 text-sm shadow-card"
            >
              <div className="min-w-0">
                <div className="font-medium">
                  {titleOf(exec.workflow_name)}
                  <span className="ml-2 text-xs font-normal text-muted-foreground">
                    {exec.direction === "inbound" ? "received from n8n" : "to n8n"} · {timeAgo(exec.created_at)}
                  </span>
                </div>
                {typeof exec.payload?.question === "string" && (
                  <div className="mt-0.5 text-xs text-muted-foreground">Asked: {exec.payload.question}</div>
                )}
                {typeof exec.response?.final_answer === "string" && <WorkflowAnswer text={exec.response.final_answer} />}
                {exec.direction === "inbound" && typeof exec.response?.action === "string" && exec.status === "success" && (
                  <ActionOutcome exec={exec} />
                )}
                {exec.direction === "inbound" && typeof exec.response?.action !== "string" && Object.keys(exec.payload ?? {}).length > 0 && (
                  <div className="mt-0.5 font-mono text-[11px] text-muted-foreground">{JSON.stringify(exec.payload)}</div>
                )}
                {exec.status === "failed" && exec.error_message && (
                  <div className="mt-0.5 text-xs text-danger/90">{exec.error_message}</div>
                )}
                {exec.status === "pending_approval" && exec.direction === "outbound" && (
                  <div className="mt-0.5 text-xs text-muted-foreground" data-testid="automation-requested-by">
                    Requested by {nameOf(exec.triggered_by_user_id)}
                    {exec.payload?.requested_by === "ai_agents" && " through the AI agents"}
                  </div>
                )}
                {exec.status === "dismissed" && (
                  <div className="mt-0.5 text-xs text-muted-foreground" data-testid="automation-dismissed-by">
                    {exec.decided_by_user_id && exec.decided_by_user_id === exec.triggered_by_user_id
                      ? `Withdrawn by ${nameOf(exec.decided_by_user_id)}`
                      : `Dismissed by ${nameOf(exec.decided_by_user_id)}`}
                    {exec.decided_at && ` · ${timeAgo(exec.decided_at)}`}
                    {exec.dismiss_reason && <> · &ldquo;{exec.dismiss_reason}&rdquo;</>}
                  </div>
                )}
                {dismissing === exec.id && (
                  <form
                    className="mt-2 flex flex-wrap items-center gap-2"
                    onSubmit={(e) => {
                      e.preventDefault();
                      dismissMutation.mutate({ id: exec.id, reason: dismissReason });
                    }}
                  >
                    <input
                      className="input h-8 w-64 max-w-full text-xs"
                      data-testid="dismiss-reason-input"
                      placeholder={exec.triggered_by_user_id === myId ? "Why (optional)" : "Reason for the requester (optional)"}
                      maxLength={500}
                      autoFocus
                      value={dismissReason}
                      onChange={(e) => setDismissReason(e.target.value)}
                    />
                    <button type="submit" className="btn-danger btn-sm" data-testid="confirm-dismiss-button" disabled={dismissMutation.isPending}>
                      {exec.triggered_by_user_id === myId ? "Withdraw request" : "Dismiss request"}
                    </button>
                    <button type="button" className="btn-ghost btn-sm" onClick={() => setDismissing(null)}>
                      Cancel
                    </button>
                  </form>
                )}
              </div>
              <div className="flex shrink-0 items-center gap-2">
                {exec.status === "pending_approval" && canRun && exec.direction === "outbound" && (
                  <button
                    className="btn-secondary btn-sm"
                    data-testid="approve-pending-button"
                    disabled={approveMutation.isPending || n8nDown}
                    title={n8nDown ? "n8n isn't reachable, so the run would fail" : undefined}
                    onClick={() => approveMutation.mutate(exec.id)}
                  >
                    Approve &amp; run
                  </button>
                )}
                {exec.status === "pending_approval" &&
                  exec.direction === "outbound" &&
                  (canRun || (canRequest && exec.triggered_by_user_id === myId)) &&
                  dismissing !== exec.id && (
                    <button
                      className="btn-ghost btn-sm"
                      data-testid="dismiss-pending-button"
                      onClick={() => {
                        setDismissing(exec.id);
                        setDismissReason("");
                      }}
                    >
                      {exec.triggered_by_user_id === myId ? "Withdraw" : "Dismiss"}
                    </button>
                  )}
                <span className={`rounded-full px-2 py-0.5 text-xs ${STATUS_STYLE[exec.status]}`}>
                  {exec.direction === "inbound" && exec.status === "success"
                    ? typeof exec.response?.action === "string"
                      ? "Done"
                      : "Received"
                    : STATUS_LABEL[exec.status]}
                </span>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function N8nStatusBanner({
  status,
  loading,
  failed,
  checking,
  onRecheck,
}: {
  status?: N8nStatus;
  loading: boolean;
  failed: boolean;
  checking: boolean;
  onRecheck: () => void;
}) {
  if (failed && !status) {
    status = { configured: false, reachable: false, detail: "Couldn't check n8n: the NEXUS AI server didn't answer." };
  }
  if (loading || !status) return <div className="h-14 animate-pulse rounded-xl bg-muted/40" />;
  if (status.reachable) {
    return (
      <div
        className="flex items-center gap-2.5 rounded-xl border border-success/25 bg-success/5 px-4 py-3 text-sm"
        data-testid="n8n-status"
        data-reachable="true"
      >
        <CheckCircle2 className="h-4 w-4 shrink-0 text-success" />
        {status.detail}
      </div>
    );
  }
  return (
    <div
      className="flex flex-col gap-2 rounded-xl border border-warning/30 bg-warning/5 px-4 py-3 text-sm sm:flex-row sm:items-start sm:justify-between"
      data-testid="n8n-status"
      data-reachable="false"
      role="status"
    >
      <div className="flex gap-2.5">
        <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
        <div>
          <div className="font-medium">{status.detail}</div>
          <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
            Runs will fail until n8n is running. Start it with{" "}
            <code className="text-foreground">docker compose --profile automation up n8n</code>, import the workflows
            from <code className="text-foreground">workflows/n8n/</code> and switch them to Active. Requests are still
            recorded.
          </p>
        </div>
      </div>
      <button type="button" onClick={onRecheck} disabled={checking} className="btn-secondary btn-sm shrink-0">
        <RefreshCw className={`h-3.5 w-3.5 ${checking ? "animate-spin" : ""}`} /> Check again
      </button>
    </div>
  );
}

/** The agents' answer, returned by n8n: a short preview that expands. */
/** What an inbound action (n8n asking the app to do something) actually did. */
function ActionOutcome({ exec }: { exec: WorkflowExecutionOut }) {
  const action = exec.response?.action as string;
  const result = (exec.response?.result ?? {}) as Record<string, unknown>;
  const payload = exec.payload ?? {};
  let text: React.ReactNode;
  if (action === "notify") {
    const n = Number(result.notified ?? 0);
    text = (
      <>
        Notified {n} {n === 1 ? "member" : "members"}: “{String(payload.title ?? "")}”
      </>
    );
  } else if (action === "check_alerts") {
    text = (
      <>
        Checked {String(result.checked ?? 0)} alert rules: {String(result.triggered ?? 0)} triggered,{" "}
        {String(result.new_alerts ?? 0)} new
        {Number(result.failed ?? 0) > 0 && `, ${result.failed} could not be checked`} ·{" "}
        <Link href="/dashboard/alerts" className="link">
          Alerts
        </Link>
      </>
    );
  } else if (action === "generate_report") {
    text = (
      <>
        {String(result.format ?? "").toUpperCase()} report generated for {String(result.dataset ?? "the dataset")} ·{" "}
        <Link href="/dashboard/reports" className="link">
          Reports
        </Link>
      </>
    );
  } else {
    text = <>Ran {action}</>;
  }
  return (
    <div className="mt-0.5 text-xs text-muted-foreground" data-testid="automation-action-outcome" data-action={action}>
      {text}
    </div>
  );
}

function WorkflowAnswer({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const plain = text.replace(/\*\*/g, "").trim();
  const long = plain.length > 280;
  return (
    <div className="mt-1 text-xs leading-relaxed text-foreground/80" data-testid="workflow-answer">
      <div className={`whitespace-pre-line ${open || !long ? "" : "line-clamp-3"}`}>{plain}</div>
      {long && (
        <button
          type="button"
          className="mt-1 text-muted-foreground underline hover:text-foreground"
          onClick={() => setOpen((v) => !v)}
        >
          {open ? "Show less" : "Show full answer"}
        </button>
      )}
    </div>
  );
}
