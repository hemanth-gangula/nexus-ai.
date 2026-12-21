"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { AnswerQuality } from "@/components/answer-quality";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import type { AgentAskResponseOut } from "@/types/agents";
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
