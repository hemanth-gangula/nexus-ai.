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
        <h1 className="mb-1 text-2xl font-semibold">Multi-Agent Activity</h1>
        <p className="text-sm text-foreground/60">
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
        className="flex flex-col gap-3"
      >
        <label className="flex flex-col gap-1 text-sm">
          <span>Dataset (optional)</span>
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
            className="rounded-md bg-white/90 px-4 py-2 text-sm font-medium text-background disabled:opacity-50"
          >
            {mutation.isPending ? "Working…" : "Ask the team"}
          </button>
        </div>
      </form>

      {result?.blocked && (
        <div data-testid="agent-blocked-notice" className="rounded-md border border-yellow-500/30 bg-yellow-500/10 p-4 text-sm">
          The agent system is not configured on this deployment yet (no Groq API key set).
        </div>
      )}

      {result && !result.blocked && (
        <div className="flex flex-col gap-4">
          <div>
            <h2 className="mb-2 text-sm font-medium text-foreground/70">Execution trace</h2>
            <ul className="flex flex-col gap-1 text-xs" data-testid="agent-execution-log">
              {result.execution_log.map((entry, i) => (
                <li key={i} className="flex justify-between rounded-md bg-white/5 px-3 py-2">
                  <span>
                    <span
                      className={
                        entry.status === "ok"
                          ? "text-emerald-300"
                          : entry.status === "error"
                            ? "text-red-300"
                            : "text-yellow-300"
                      }
                    >
                      {entry.status}
                    </span>{" "}
                    {entry.agent} — {entry.detail}
                  </span>
                  <span className="text-foreground/50">{entry.duration_ms}ms</span>
                </li>
              ))}
            </ul>
          </div>

          {result.final_answer && (
            <div data-testid="agent-final-answer" className="whitespace-pre-wrap rounded-md border border-white/10 p-4 text-sm">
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
