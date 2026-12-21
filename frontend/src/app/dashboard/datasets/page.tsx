"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";

import { DatasetUploadDropzone } from "@/components/dataset-upload-dropzone";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import type { DatasetOut, ImportResultOut } from "@/types/dataset";

export default function DatasetsPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const membership = useActiveMembership();
  const queryClient = useQueryClient();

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

  function handleUploaded(_result: ImportResultOut) {
    queryClient.invalidateQueries({ queryKey: ["datasets", organizationId] });
  }

  if (!organizationId) {
    return <p className="text-sm text-foreground/60">No active organization selected.</p>;
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="mb-1 text-2xl font-semibold">Datasets</h1>
        <p className="text-sm text-foreground/60">Upload a CSV or Excel file to get started.</p>
      </div>

      {roleAtLeast(membership?.role, "analyst") ? (
        <DatasetUploadDropzone organizationId={organizationId} onUploaded={handleUploaded} />
      ) : (
        <p className="rounded-md border border-white/10 p-4 text-sm text-foreground/60" data-testid="upload-not-permitted">
          Your role (viewer) can browse and analyze datasets, but uploading needs the analyst role or higher.
        </p>
      )}

      <div>
        <h2 className="mb-2 text-sm font-medium text-foreground/70">Imported datasets</h2>
        {datasetsQuery.isLoading && <p className="text-sm text-foreground/60">Loading…</p>}
        {datasetsQuery.isError && (
          <p role="alert" className="text-sm text-red-400">
            {extractErrorMessage(datasetsQuery.error)}
          </p>
        )}
        {datasetsQuery.data && datasetsQuery.data.length === 0 && (
          <p className="text-sm text-foreground/60" data-testid="datasets-empty-state">
            No datasets yet. Upload a file above.
          </p>
        )}
        <ul className="flex flex-col gap-2" data-testid="dataset-list">
          {datasetsQuery.data?.map((dataset) => (
            <li
              key={dataset.id}
              data-testid="dataset-row"
              className="flex items-center justify-between rounded-md border border-white/10 px-4 py-3 text-sm"
            >
              <div>
                <div className="font-medium">{dataset.name}</div>
                <div className="text-xs text-foreground/50">
                  {dataset.row_count} rows · {dataset.column_count} columns
                </div>
              </div>
              <div className="flex items-center gap-3">
                {dataset.status === "ready" && (
                  <>
                    <Link
                      href={`/dashboard/datasets/${dataset.id}/profile`}
                      data-testid="view-profile-link"
                      className="text-xs underline text-foreground/70"
                    >
                      View profile
                    </Link>
                    <Link
                      href={`/dashboard/datasets/${dataset.id}/etl`}
                      data-testid="view-etl-link"
                      className="text-xs underline text-foreground/70"
                    >
                      Clean / Transform
                    </Link>
                    <Link
                      href={`/dashboard/datasets/${dataset.id}/analytics`}
                      data-testid="view-analytics-link"
                      className="text-xs underline text-foreground/70"
                    >
                      Analytics
                    </Link>
                    <Link
                      href={`/dashboard/datasets/${dataset.id}/ml`}
                      data-testid="view-ml-link"
                      className="text-xs underline text-foreground/70"
                    >
                      ML
                    </Link>
                    <Link
                      href={`/dashboard/datasets/${dataset.id}/ai`}
                      data-testid="view-ai-link"
                      className="text-xs underline text-foreground/70"
                    >
                      Ask AI
                    </Link>
                    <Link
                      href={`/dashboard/datasets/${dataset.id}/reports`}
                      data-testid="view-reports-link"
                      className="text-xs underline text-foreground/70"
                    >
                      Reports
                    </Link>
                    <Link
                      href={`/dashboard/datasets/${dataset.id}/alerts`}
                      data-testid="view-alerts-link"
                      className="text-xs underline text-foreground/70"
                    >
                      Alerts
                    </Link>
                  </>
                )}
                <span
                  className={`rounded-full px-2 py-0.5 text-xs ${
                    dataset.status === "ready"
                      ? "bg-emerald-500/20 text-emerald-300"
                      : dataset.status === "failed"
                        ? "bg-red-500/20 text-red-300"
                        : "bg-yellow-500/20 text-yellow-300"
                  }`}
                >
                  {dataset.status}
                </span>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
