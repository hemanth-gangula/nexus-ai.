"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import type { ApplyResponseOut, PreviewResponseOut, TransformationHistoryOut, TransformationStep } from "@/types/etl";
import type { DatasetOut } from "@/types/dataset";

const STEP_TYPES = [
  "standardize_text",
  "convert_type",
  "fill_missing",
  "filter_rows",
  "drop_duplicate_rows",
  "rename_columns",
  "aggregate",
] as const;

export default function DatasetEtlPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const queryClient = useQueryClient();

  const [steps, setSteps] = useState<TransformationStep[]>([]);
  const [preview, setPreview] = useState<PreviewResponseOut | null>(null);

  const datasetQuery = useQuery({
    queryKey: ["dataset", organizationId, params.id],
    queryFn: async () => {
      const { data } = await apiClient.get<DatasetOut>(`/ingestion/datasets/${params.id}`, {
        params: { organization_id: organizationId },
      });
      return data;
    },
    enabled: !!organizationId && !!params.id,
  });

  const historyQuery = useQuery({
    queryKey: ["etl-history", organizationId, params.id],
    queryFn: async () => {
      const { data } = await apiClient.get<TransformationHistoryOut[]>(`/etl/datasets/${params.id}/history`, {
        params: { organization_id: organizationId },
      });
      return data;
    },
    enabled: !!organizationId && !!params.id,
  });

  const previewMutation = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<PreviewResponseOut>(
        `/etl/datasets/${params.id}/preview`,
        { steps },
        { params: { organization_id: organizationId } }
      );
      return data;
    },
    onSuccess: setPreview,
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const applyMutation = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<ApplyResponseOut>(
        `/etl/datasets/${params.id}/apply`,
        { steps },
        { params: { organization_id: organizationId } }
      );
      return data;
    },
    onSuccess: (data) => {
      toast.success(`Created transformed dataset with ${data.dataset.row_count} rows`);
      queryClient.invalidateQueries({ queryKey: ["datasets", organizationId] });
      queryClient.invalidateQueries({ queryKey: ["etl-history", organizationId, params.id] });
      router.push("/dashboard/datasets");
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  function addStep(type: string) {
    setSteps((prev) => [...prev, { type, params: {} }]);
    setPreview(null);
  }

  function updateStepParam(index: number, key: string, value: unknown) {
    setSteps((prev) =>
      prev.map((step, i) => (i === index ? { ...step, params: { ...step.params, [key]: value } } : step))
    );
  }

  function removeStep(index: number) {
    setSteps((prev) => prev.filter((_, i) => i !== index));
    setPreview(null);
  }

  const columnNames = datasetQuery.data?.columns.map((c) => c.name) ?? [];

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="mb-1 text-xl font-semibold">Clean &amp; Transform</h1>
        <p className="text-sm text-muted-foreground">
          Preview is non-destructive. Applying creates a brand-new versioned dataset — the original is never modified.
        </p>
      </div>

      <div className="card-pad flex flex-wrap gap-2" data-testid="step-type-picker">
        {STEP_TYPES.map((type) => (
          <button
            key={type}
            type="button"
            onClick={() => addStep(type)}
            data-testid={`add-step-${type}`}
            className="btn-secondary btn-sm rounded-full"
          >
            + {type}
          </button>
        ))}
      </div>

      <ul className="flex flex-col gap-2" data-testid="step-list">
        {steps.map((step, index) => (
          <li key={index} className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-card shadow-card p-3 text-sm">
            <span className="font-medium">{step.type}</span>
            {(step.type === "standardize_text" ||
              step.type === "convert_type" ||
              step.type === "fill_missing" ||
              step.type === "filter_rows" ||
              step.type === "rename_columns") && (
              <select
                className="input"
                value={(step.params.column as string) ?? ""}
                onChange={(e) => updateStepParam(index, "column", e.target.value)}
              >
                <option value="">column…</option>
                {columnNames.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            )}
            <button
              type="button"
              onClick={() => removeStep(index)}
              data-testid={`remove-step-${index}`}
              className="ml-auto text-xs text-danger underline"
            >
              Remove
            </button>
          </li>
        ))}
      </ul>

      <div className="flex gap-3">
        <button
          onClick={() => previewMutation.mutate()}
          data-testid="preview-button"
          disabled={steps.length === 0 || previewMutation.isPending}
          className="btn-secondary"
        >
          {previewMutation.isPending ? "Previewing…" : "Preview"}
        </button>
        <button
          onClick={() => applyMutation.mutate()}
          data-testid="apply-button"
          disabled={steps.length === 0 || applyMutation.isPending}
          className="btn-primary"
        >
          {applyMutation.isPending ? "Applying…" : "Apply (creates a new dataset)"}
        </button>
      </div>

      {preview && (
        <div data-testid="preview-result" className="card-pad text-sm">
          <p className="mb-2 text-muted-foreground">
            {preview.row_count_before} → {preview.row_count_after} rows
          </p>
          <ul className="mb-3 list-inside list-disc text-xs text-muted-foreground">
            {preview.step_summaries.map((s, i) => (
              <li key={i}>{s}</li>
            ))}
          </ul>
        </div>
      )}

      {historyQuery.data && historyQuery.data.length > 0 && (
        <div>
          <h2 className="eyebrow-plain mb-3 text-foreground/70">Transformation history</h2>
          <ul className="flex flex-col gap-1 text-xs text-muted-foreground" data-testid="etl-history-list">
            {historyQuery.data.map((h) => (
              <li key={h.id}>
                {h.row_count_before} → {h.row_count_after} rows: {h.step_summaries.join("; ")}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
