"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import type { WorkflowExecutionOut } from "@/types/automation";

const WORKFLOW_PRESETS = [
  { name: "scheduled_dataset_analysis", path: "scheduled-dataset-analysis" },
  { name: "revenue_threshold_alert", path: "revenue-alert" },
  { name: "scheduled_report", path: "scheduled-report" },
];

export default function AutomationPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const queryClient = useQueryClient();
  const [workflowName, setWorkflowName] = useState(WORKFLOW_PRESETS[0].name);

  const historyQuery = useQuery({
    queryKey: ["automation-history", organizationId],
    queryFn: async () => {
      const { data } = await apiClient.get<WorkflowExecutionOut[]>("/automation/history", {
        params: { organization_id: organizationId },
      });
      return data;
    },
    enabled: !!organizationId,
  });

  const triggerMutation = useMutation({
    mutationFn: async (approved: boolean) => {
      const preset = WORKFLOW_PRESETS.find((p) => p.name === workflowName)!;
      const { data } = await apiClient.post<WorkflowExecutionOut>(
        "/automation/trigger",
        { workflow_name: preset.name, workflow_path: preset.path, payload: {}, approved },
        { params: { organization_id: organizationId } }
      );
      return data;
    },
    onSuccess: (data) => {
      if (data.status === "pending_approval") {
        toast.message("Requires approval — click “Trigger (approved)” to actually run it");
      } else if (data.status === "success") {
        toast.success("Workflow triggered successfully");
      } else {
        toast.error(data.error_message || "Workflow trigger failed");
      }
      queryClient.invalidateQueries({ queryKey: ["automation-history", organizationId] });
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="mb-1 text-2xl font-semibold">Workflow Automation</h1>
        <p className="text-sm text-foreground/60">
          Triggers an n8n workflow. Sensitive actions require explicit approval before anything is actually sent.
        </p>
      </div>

      <div className="flex items-end gap-3">
        <label className="flex flex-col gap-1 text-sm">
          <span>Workflow</span>
          <select className="input" value={workflowName} onChange={(e) => setWorkflowName(e.target.value)}>
            {WORKFLOW_PRESETS.map((p) => (
              <option key={p.name} value={p.name}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <button
          onClick={() => triggerMutation.mutate(false)}
          data-testid="trigger-workflow-button"
          disabled={triggerMutation.isPending}
          className="rounded-md border border-white/20 px-4 py-2 text-sm disabled:opacity-50"
        >
          Request trigger
        </button>
        <button
          onClick={() => triggerMutation.mutate(true)}
          data-testid="approve-trigger-button"
          disabled={triggerMutation.isPending}
          className="rounded-md bg-white/90 px-4 py-2 text-sm font-medium text-background disabled:opacity-50"
        >
          Trigger (approved)
        </button>
      </div>

      <div>
        <h2 className="mb-2 text-sm font-medium text-foreground/70">Execution history</h2>
        {historyQuery.data?.length === 0 && (
          <p className="text-sm text-foreground/60" data-testid="automation-history-empty">
            No workflow executions yet.
          </p>
        )}
        <ul className="flex flex-col gap-2" data-testid="automation-history-list">
          {historyQuery.data?.map((exec) => (
            <li
              key={exec.id}
              data-testid="automation-history-row"
              className="flex items-center justify-between rounded-md border border-white/10 px-4 py-3 text-sm"
            >
              <div>
                <div className="font-medium">{exec.workflow_name}</div>
                <div className="text-xs text-foreground/50">
                  {exec.direction} · {exec.error_message || "—"}
                </div>
              </div>
              <span
                className={`rounded-full px-2 py-0.5 text-xs ${
                  exec.status === "success"
                    ? "bg-emerald-500/20 text-emerald-300"
                    : exec.status === "failed"
                      ? "bg-red-500/20 text-red-300"
                      : "bg-yellow-500/20 text-yellow-300"
                }`}
              >
                {exec.status}
              </span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
