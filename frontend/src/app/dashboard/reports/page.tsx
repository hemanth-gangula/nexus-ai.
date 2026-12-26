"use client";

import { useQuery } from "@tanstack/react-query";
import { Download, FileChartColumn } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { timeAgo } from "@/lib/overview";
import { downloadReport, REPORT_FORMAT_LABEL } from "@/lib/reports";
import type { DatasetOut } from "@/types/dataset";
import type { ReportOut } from "@/types/reports";

const FORMATS = ["", "pdf", "excel", "csv", "json"] as const;

function describeParameters(parameters: Record<string, unknown>): string {
  const parts: string[] = [];
  if (parameters.metric_column) parts.push(`metric ${parameters.metric_column}`);
  if (parameters.groupby_column) parts.push(`by ${parameters.groupby_column}`);
  if (parameters.date_column) parts.push(`over ${parameters.date_column}`);
  if (parameters.include_forecast) parts.push("with forecast");
  if (parameters.schedule_id) parts.push("scheduled");
  return parts.join(" · ");
}

export default function ReportsPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const [format, setFormat] = useState<(typeof FORMATS)[number]>("");
  const [datasetId, setDatasetId] = useState("");
  const params = { params: { organization_id: organizationId } };

  const reports = useQuery({
    queryKey: ["reports", organizationId],
    queryFn: async () => (await apiClient.get<ReportOut[]>("/reports", params)).data,
    enabled: !!organizationId,
  });
  const datasets = useQuery({
    queryKey: ["datasets", organizationId],
    queryFn: async () => (await apiClient.get<DatasetOut[]>("/ingestion/datasets", params)).data,
    enabled: !!organizationId,
  });

  const datasetName = useMemo(
    () => new Map((datasets.data ?? []).map((d) => [d.id, d.name] as const)),
    [datasets.data]
  );
  const usedDatasets = useMemo(() => {
    const ids = new Set((reports.data ?? []).map((r) => r.dataset_id));
    return (datasets.data ?? []).filter((d) => ids.has(d.id));
  }, [reports.data, datasets.data]);

  const visible = (reports.data ?? [])
    .filter((r) => !format || r.format === format)
    .filter((r) => !datasetId || r.dataset_id === datasetId)
    .sort((a, b) => b.created_at.localeCompare(a.created_at));

  return (
    <div className="flex flex-col gap-6">
      <div>
        <div className="eyebrow mb-3">Workspace</div>
        <h1 className="text-[1.75rem] font-semibold leading-tight sm:text-3xl">Reports</h1>
        <p className="mt-2 max-w-3xl text-[15px] leading-relaxed text-muted-foreground">
          Every report generated in this organization. To make a new one or schedule one, open a dataset and use its Reports tab.
        </p>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Dataset
          <select
            className="input min-w-48"
            data-testid="reports-dataset-filter"
            value={datasetId}
            onChange={(e) => setDatasetId(e.target.value)}
          >
            <option value="">All datasets</option>
            {usedDatasets.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Format
          <select
            className="input"
            data-testid="reports-format-filter"
            value={format}
            onChange={(e) => setFormat(e.target.value as (typeof FORMATS)[number])}
          >
            {FORMATS.map((f) => (
              <option key={f} value={f}>
                {f ? REPORT_FORMAT_LABEL[f] : "All formats"}
              </option>
            ))}
          </select>
        </label>
        {reports.data && (
          <span className="pb-2 text-xs text-muted-foreground">
            {visible.length} of {reports.data.length}
          </span>
        )}
      </div>

      {reports.isLoading && <div className="h-40 animate-pulse rounded-lg bg-muted/40" />}
      {reports.error && <p className="text-sm text-danger">{extractErrorMessage(reports.error)}</p>}

      {reports.data?.length === 0 && (
        <div className="card-pad flex flex-col items-center gap-3 py-12 text-center" data-testid="reports-empty-state">
          <FileChartColumn className="h-8 w-8 text-muted-foreground" />
          <p className="font-medium">No reports yet</p>
          <p className="max-w-md text-sm text-muted-foreground">
            Open a dataset, go to its Reports tab and generate a PDF, Excel, CSV or JSON report.
          </p>
          <Link href="/dashboard/datasets" className="btn-secondary btn-sm">
            Go to datasets
          </Link>
        </div>
      )}

      {visible.length > 0 && (
        <div className="card overflow-x-auto">
          <table className="data-table" data-testid="org-reports-table">
            <thead>
              <tr>
                <th>Dataset</th>
                <th>Format</th>
                <th>Contents</th>
                <th>Created</th>
                <th className="text-right">File</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((r) => (
                <tr key={r.id} data-testid="org-report-row">
                  <td>
                    <Link href={`/dashboard/datasets/${r.dataset_id}/reports`} className="link">
                      {datasetName.get(r.dataset_id) ?? "Deleted dataset"}
                    </Link>
                  </td>
                  <td>
                    <span className="rounded bg-primary/10 px-1.5 py-0.5 text-xs">{REPORT_FORMAT_LABEL[r.format]}</span>
                  </td>
                  <td className="text-xs text-muted-foreground">{describeParameters(r.parameters) || "Standard report"}</td>
                  <td className="whitespace-nowrap text-xs text-muted-foreground" title={new Date(r.created_at).toLocaleString()}>
                    {timeAgo(r.created_at)}
                  </td>
                  <td className="text-right">
                    <button
                      type="button"
                      className="btn-secondary btn-sm"
                      data-testid="org-report-download"
                      onClick={() => downloadReport(r, organizationId)}
                    >
                      <Download className="h-3.5 w-3.5" /> Download
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
