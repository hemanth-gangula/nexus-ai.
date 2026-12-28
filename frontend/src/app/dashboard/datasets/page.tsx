"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { DatasetDeleteConfirm } from "@/components/dataset-delete";
import { DatasetUploadDropzone } from "@/components/dataset-upload-dropzone";
import { RemoteImport } from "@/components/remote-import";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import { Database, Download, FileSpreadsheet, Trash2 } from "lucide-react";

import { DATASET_LINKS } from "@/components/dataset-tabs";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader, SectionTitle } from "@/components/ui/page-header";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { describeProblems, downloadImportProblems } from "@/lib/import-problems";
import { timeAgo } from "@/lib/overview";
import { SOURCE_LABEL } from "@/types/dataset";
import type { DatasetOut, ImportRecordOut, ImportResultOut } from "@/types/dataset";

export default function DatasetsPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const membership = useActiveMembership();
  const queryClient = useQueryClient();
  // Analysts and up see Delete; the server says whether this person may delete that dataset.
  const canUpload = roleAtLeast(membership?.role, "analyst");
  const [deletingId, setDeletingId] = useState<string | null>(null);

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

  const historyQuery = useQuery({
    queryKey: ["import-history", organizationId],
    queryFn: async () =>
      (await apiClient.get<ImportRecordOut[]>("/ingestion/history", { params: { organization_id: organizationId } })).data,
    enabled: !!organizationId,
  });

  function handleUploaded(_result: ImportResultOut) {
    queryClient.invalidateQueries({ queryKey: ["datasets", organizationId] });
    queryClient.invalidateQueries({ queryKey: ["import-history", organizationId] });
  }

  if (!organizationId) {
    return <p className="text-sm text-muted-foreground">No active organization selected.</p>;
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Datasets"
        description="Upload CSV or Excel files, or import from a database or web API, then profile, clean, analyze, forecast and query them."
      />

      {roleAtLeast(membership?.role, "analyst") ? (
        <>
          <DatasetUploadDropzone organizationId={organizationId} onUploaded={handleUploaded} />
          <RemoteImport organizationId={organizationId} onImported={handleUploaded} />
        </>
      ) : (
        <p className="card-pad text-sm text-muted-foreground" data-testid="upload-not-permitted">
          Your role (viewer) can browse and analyze datasets, but uploading needs the analyst role or higher.
        </p>
      )}

      <section>
        <SectionTitle>
          Imported datasets
          {datasetsQuery.data && datasetsQuery.data.length > 0 && (
            <span className="ml-2 font-normal text-muted-foreground">{datasetsQuery.data.length}</span>
          )}
        </SectionTitle>
        {datasetsQuery.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
        {datasetsQuery.isError && (
          <p role="alert" className="text-sm text-danger">
            {extractErrorMessage(datasetsQuery.error)}
          </p>
        )}
        {datasetsQuery.data && datasetsQuery.data.length === 0 && (
          <div data-testid="datasets-empty-state">
            <EmptyState
              icon={Database}
              title="No datasets yet"
              description="Upload a file above. It will be profiled automatically and ready to analyze."
            />
          </div>
        )}
        <ul className="flex flex-col gap-3" data-testid="dataset-list">
          {datasetsQuery.data?.map((dataset) => (
            <li
              key={dataset.id}
              data-testid="dataset-row"
              className="card flex flex-col gap-3 p-4 text-sm lg:flex-row lg:flex-wrap lg:items-center lg:justify-between"
            >
              <div className="flex min-w-0 items-center gap-3">
                <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                  <FileSpreadsheet className="h-5 w-5" />
                </span>
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate font-medium">{dataset.name}</span>
                    <span
                      className={
                        dataset.status === "ready"
                          ? "badge-success"
                          : dataset.status === "failed"
                            ? "badge-danger"
                            : "badge-warning"
                      }
                    >
                      {dataset.status}
                    </span>
                  </div>
                  <div className="mt-0.5 text-xs text-muted-foreground">
                    {dataset.row_count.toLocaleString()} rows · {dataset.column_count} columns ·{" "}
                    {dataset.source_type === "postgres" || dataset.source_type === "api"
                      ? `from ${SOURCE_LABEL[dataset.source_type]} · `
                      : ""}
                    added{" "}
                    {new Date(dataset.created_at).toLocaleDateString()}
                  </div>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-1">
                {dataset.status === "ready" &&
                  DATASET_LINKS.map(({ path, label, testId, icon: Icon }) => (
                    <Link
                      key={path}
                      href={`/dashboard/datasets/${dataset.id}/${path}`}
                      data-testid={testId}
                      className="btn-ghost btn-sm"
                    >
                      <Icon className="h-3.5 w-3.5" />
                      {label}
                    </Link>
                  ))}
                {canUpload && (
                  <button
                    type="button"
                    className="btn-ghost btn-sm text-danger"
                    data-testid="dataset-delete"
                    aria-label={`Delete ${dataset.name}`}
                    aria-expanded={deletingId === dataset.id}
                    onClick={() => setDeletingId(deletingId === dataset.id ? null : dataset.id)}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    Delete
                  </button>
                )}
              </div>
              {deletingId === dataset.id && (
                <DatasetDeleteConfirm organizationId={organizationId} dataset={dataset} onClose={() => setDeletingId(null)} />
              )}
            </li>
          ))}
        </ul>
      </section>

      {historyQuery.data && historyQuery.data.length > 0 && (
        <section>
          <SectionTitle>Recent imports</SectionTitle>
          <ul className="card divide-y divide-border text-sm" data-testid="import-history">
            {historyQuery.data.slice(0, 10).map((record) => {
              const flagged = describeProblems(record);
              return (
                <li key={record.id} data-testid="import-record" className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3">
                  <span className="min-w-0 truncate font-medium">{record.filename}</span>
                  <span
                    className={
                      record.status === "success" ? "badge-success" : record.status === "failed" ? "badge-danger" : "badge-warning"
                    }
                  >
                    {record.status === "partial" ? "imported with problems" : record.status}
                  </span>
                  <span className="text-xs text-muted-foreground">
                    {timeAgo(record.created_at)} · {record.message}
                    {flagged && <> · {flagged}</>}
                  </span>
                  {record.error_count > 0 && (
                    <button
                      type="button"
                      className="btn-ghost btn-sm ml-auto"
                      data-testid="import-problems-download"
                      onClick={() => downloadImportProblems(record, organizationId)}
                    >
                      <Download className="h-3.5 w-3.5" /> Problems (CSV)
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </div>
  );
}
