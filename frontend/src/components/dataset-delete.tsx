"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import type { DatasetDeletionImpactOut, DatasetOut } from "@/types/dataset";

function plural(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}

/** What goes with the dataset, in words: "2 reports, 1 alert rule". */
function describeImpact(impact: DatasetDeletionImpactOut): string[] {
  return [
    impact.reports && plural(impact.reports, "report"),
    impact.report_schedules && plural(impact.report_schedules, "report schedule"),
    impact.alert_rules && plural(impact.alert_rules, "alert rule"),
    impact.chats && plural(impact.chats, "data chat"),
    impact.ml_models && plural(impact.ml_models, "saved model"),
    impact.saved_analyses && plural(impact.saved_analyses, "saved analysis", "saved analyses"),
    impact.transformations && plural(impact.transformations, "Clean / Transform record"),
  ].filter((x): x is string => !!x);
}

/** Shown in a dataset's row once Delete is pressed: what goes with it, then confirm. */
export function DatasetDeleteConfirm({
  organizationId,
  dataset,
  onClose,
}: {
  organizationId: string;
  dataset: DatasetOut;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const params = { organization_id: organizationId };

  const impactQuery = useQuery({
    queryKey: ["dataset-deletion-impact", dataset.id],
    queryFn: async () =>
      (await apiClient.get<DatasetDeletionImpactOut>(`/ingestion/datasets/${dataset.id}/deletion-impact`, { params })).data,
    staleTime: 0,
  });

  const remove = useMutation({
    mutationFn: async () => apiClient.delete(`/ingestion/datasets/${dataset.id}`, { params }),
    onSuccess: () => {
      toast.success(`Deleted ${dataset.name}`);
      onClose();
      // Lists that may show the dataset or what went with it.
      for (const key of ["datasets", "import-history", "reports", "report-schedules", "alert-rules", "alert-events", "ml-models", "chat-conversations", "overview-activity", "ai-summary"]) {
        queryClient.invalidateQueries({ queryKey: [key] });
      }
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const impact = impactQuery.data;
  const blockedBy = impact?.derived_datasets ?? [];
  const goes = impact ? describeImpact(impact) : [];

  return (
    <div className="w-full rounded-lg border border-danger/40 bg-danger/5 p-3 text-sm" data-testid="dataset-delete-confirm">
      {impactQuery.isLoading && <p className="text-muted-foreground">Checking what this dataset is used for…</p>}
      {impactQuery.isError && (
        <p role="alert" className="text-danger">
          {extractErrorMessage(impactQuery.error)}
        </p>
      )}
      {impact && !impact.can_delete && (
        <p data-testid="dataset-delete-not-allowed">
          Only an admin or the person who uploaded <strong>{dataset.name}</strong> can delete it.
        </p>
      )}
      {impact && impact.can_delete && blockedBy.length > 0 && (
        <p data-testid="dataset-delete-blocked">
          Clean / Transform made other datasets from this one ({blockedBy.map((d) => d.name).join(", ")}). Delete them first.
        </p>
      )}
      {impact && impact.can_delete && blockedBy.length === 0 && (
        <>
          <p className="font-medium">
            Delete <strong>{dataset.name}</strong> and its file? This can&apos;t be undone.
          </p>
          <p className="mt-1 text-xs text-muted-foreground" data-testid="dataset-delete-impact">
            {goes.length > 0 ? `Also deleted: ${goes.join(", ")}.` : "Nothing else uses it."} The upload stays in Recent
            imports, and logged AI questions are kept.
          </p>
        </>
      )}
      <div className="mt-3 flex gap-2">
        {impact?.can_delete && blockedBy.length === 0 && (
          <button
            type="button"
            className="btn-sm inline-flex items-center gap-1.5 rounded-md bg-danger px-3 py-1.5 font-medium text-white hover:bg-danger/90 disabled:opacity-60"
            data-testid="dataset-delete-confirm-button"
            disabled={remove.isPending}
            onClick={() => remove.mutate()}
          >
            <Trash2 className="h-3.5 w-3.5" />
            {remove.isPending ? "Deleting…" : "Delete dataset"}
          </button>
        )}
        <button type="button" className="btn-ghost btn-sm" onClick={onClose} disabled={remove.isPending}>
          Cancel
        </button>
      </div>
    </div>
  );
}
