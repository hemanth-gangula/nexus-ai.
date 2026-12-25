"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Workflow } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { AnswerQuality } from "@/components/answer-quality";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { AgentAskResponseOut } from "@/types/agents";
import type { WorkflowExecutionOut } from "@/types/automation";
import type { DatasetOut } from "@/types/dataset";

export default function AgentsPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const [question, setQuestion] = useState("");
  const [datasetId, setDatasetId] = useState("");

  const datasetsQuery = useQuery({
    queryKey: ["datasets", organizationId],
    queryFn: async () => {
      const { data } = await apiClient.get<DatasetOut[]>("/ingestion/datasets", {
        params: { organization_id: organizationId },
      });
      return data;
    },
    enabled: !!organizationId,
  });

  const mutation = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<AgentAskResponseOut>(
        "/agents/ask",
        { question, dataset_id: datasetId || null },
        { params: { organization_id: organizationId }, timeout: 180_000 }
      );
      return data;
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const result = mutation.data;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <div className="eyebrow mb-3">AI &amp; automation</div>
        <h1 className="text-[1.75rem] font-semibold leading-tight sm:text-3xl">Multi-agent <em className="accent-word">activity</em></h1>
        <p className="mt-2 max-w-3xl text-[15px] leading-relaxed text-muted-foreground">
          A supervisor routes your question to specialist agents (data engineer, SQL analyst, business analyst,
          forecasting, document research) and synthesizes a final answer with facts, predictions, assumptions, and
          recommendations clearly separated.
        </p>
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
        className="card-pad flex flex-col gap-3"
      >
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="label">Dataset (optional)</span>
          <select
            className="input"
            data-testid="agent-dataset-select"
            value={datasetId}
            onChange={(e) => setDatasetId(e.target.value)}
          >
            <option value="">None</option>
            {datasetsQuery.data
              ?.filter((d) => d.status === "ready")
              .map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
          </select>
        </label>
        <div className="flex gap-3">
          <input
            className="input flex-1"
            data-testid="agent-question-input"
            placeholder="e.g. Why did revenue decrease this month?"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
          <button
            type="submit"
            data-testid="agent-ask-button"
            disabled={!question || mutation.isPending}
            className="btn-primary"
          >
            {mutation.isPending ? "Working…" : "Ask the team"}
          </button>
        </div>
      </form>

      {result?.blocked && (
        <div data-testid="agent-blocked-notice" className="rounded-lg border border-warning/30 bg-warning/10 p-4 text-sm text-foreground">
          The agent system is not configured on this deployment yet (no Groq API key set).
        </div>
      )}

      {result && !result.blocked && (
        <div className="flex flex-col gap-4">
          <div>
            <h2 className="eyebrow-plain mb-3 text-foreground/70">Execution trace</h2>
            <ul className="flex flex-col gap-1 text-xs" data-testid="agent-execution-log">
              {result.execution_log.map((entry, i) => (
                <li key={i} className="flex justify-between rounded-md bg-muted/60 px-3 py-2">
                  <span>
                    <span
                      className={
                        entry.status === "ok"
                          ? "text-success"
                          : entry.status === "error"
                            ? "text-danger"
                            : "text-warning"
                      }
                    >
                      {entry.status}
                    </span>{" "}
                    {entry.agent} — {entry.detail}
                  </span>
                  <span className="text-muted-foreground">{entry.duration_ms}ms</span>
                </li>
              ))}
            </ul>
          </div>

          {result.automation_result && organizationId && (
            <AutomationRequest
              key={String(result.automation_result.execution_id ?? result.interaction_id ?? "none")}
              organizationId={organizationId}
              result={result.automation_result}
            />
          )}

          {result.final_answer && (
            <div data-testid="agent-final-answer" className="whitespace-pre-wrap rounded-lg border border-border bg-card shadow-card p-4 text-sm">
              {result.final_answer}
            </div>
          )}

          {organizationId && (
            <AnswerQuality
              key={result.interaction_id ?? "none"}
              organizationId={organizationId}
              interactionId={result.interaction_id}
              checks={result.checks}
            />
          )}
        </div>
      )}
    </div>
  );
}

/** What the automation agent asked for. It never runs a workflow itself: an admin approves it here or on the Automation page. */
function AutomationRequest({ organizationId, result }: { organizationId: string; result: Record<string, unknown> }) {
  const membership = useActiveMembership();
  const isAdmin = roleAtLeast(membership?.role, "admin");
  const queryClient = useQueryClient();
  const status = String(result.status ?? "");
  const title = typeof result.workflow_title === "string" ? result.workflow_title : null;

  const approve = useMutation({
    mutationFn: async () =>
      (
        await apiClient.post<WorkflowExecutionOut>(
          `/automation/executions/${result.execution_id}/approve`,
          {},
          { params: { organization_id: organizationId }, timeout: 100_000 }
        )
      ).data,
    onSuccess: (exec) => {
      queryClient.invalidateQueries({ queryKey: ["automation-history", organizationId] });
      if (exec.status === "success") toast.success(`Sent “${title}” to n8n`);
      else toast.error(exec.error_message || "The workflow could not be sent to n8n");
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });
  const sent = approve.data?.status === "success";

  return (
    <div
      data-testid="agent-automation-request"
      data-status={status}
      className="flex flex-col gap-3 rounded-lg border border-border bg-card p-4 text-sm shadow-card"
    >
      <div className="flex items-start gap-3">
        <Workflow className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
        <div className="min-w-0">
          <div className="font-medium">
            {status === "awaiting_approval" && (sent ? `“${title}” sent to n8n` : `Requested “${title}” — waiting for approval`)}
            {status === "not_allowed" && `Suggested “${title}”, not requested`}
            {status === "no_match" && "No workflow requested"}
          </div>
          <p className="mt-1 text-muted-foreground">
            {sent
              ? "Results from n8n appear on the Automation page."
              : status === "awaiting_approval"
                ? isAdmin
                  ? "Nothing has run yet. Approve it to send it to n8n."
                  : "Nothing has run yet. An admin can approve it on the Automation page."
                : String(result.message ?? "")}
          </p>
          {typeof result.reason === "string" && result.reason && !sent && (
            <p className="mt-1 text-xs text-muted-foreground">Why: {result.reason}</p>
          )}
        </div>
      </div>
      {status === "awaiting_approval" && (
        <div className="flex flex-wrap gap-2 pl-7">
          {isAdmin && !sent && (
            <button
              type="button"
              className="btn-primary btn-sm"
              data-testid="agent-approve-workflow"
              disabled={approve.isPending}
              onClick={() => approve.mutate()}
            >
              {approve.isPending ? "Sending…" : "Approve & run"}
            </button>
          )}
          <Link href="/dashboard/automation" className="btn-secondary btn-sm">
            Open Automation
          </Link>
        </div>
      )}
    </div>
  );
}
