"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { ReportSchedules } from "@/components/report-schedules";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { downloadReport } from "@/lib/reports";
import type { DatasetOut } from "@/types/dataset";
import type { ReportOut } from "@/types/reports";

const FORMATS: ReportOut["format"][] = ["pdf", "excel", "csv", "json"];

export default function DatasetReportsPage() {
  const params = useParams<{ id: string }>();
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const queryClient = useQueryClient();

  const [format, setFormat] = useState<ReportOut["format"]>("pdf");
  const [metricColumn, setMetricColumn] = useState("");
  const [groupbyColumn, setGroupbyColumn] = useState("");
  const [dateColumn, setDateColumn] = useState("");
  const [includeForecast, setIncludeForecast] = useState(false);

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

  const reportsQuery = useQuery({
    queryKey: ["reports", organizationId, params.id],
    queryFn: async () => {
      const { data } = await apiClient.get<ReportOut[]>("/reports", { params: { organization_id: organizationId } });
      return data.filter((r) => r.dataset_id === params.id);
    },
    enabled: !!organizationId && !!params.id,
  });

  const generateMutation = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<ReportOut>(
        `/reports/datasets/${params.id}/generate`,
        {
          format,
          metric_column: metricColumn || null,
          groupby_column: groupbyColumn || null,
          date_column: dateColumn || null,
          include_forecast: includeForecast,
        },
        { params: { organization_id: organizationId } }
      );
      return data;
    },
    onSuccess: () => {
      toast.success("Report generated");
      queryClient.invalidateQueries({ queryKey: ["reports", organizationId, params.id] });
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const columnNames = datasetQuery.data?.columns.map((c) => c.name) ?? [];

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="mb-1 text-xl font-semibold">Reports</h1>
        <p className="text-sm text-muted-foreground">
          Every report separates facts, predictions, assumptions, and recommendations — nothing is presented as
          certain unless it&apos;s directly observed in the data.
        </p>
      </div>

      <div className="card-pad flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="label">Format</span>
          <select className="input" data-testid="report-format-select" value={format} onChange={(e) => setFormat(e.target.value as ReportOut["format"])}>
            {FORMATS.map((f) => (
              <option key={f} value={f}>
                {f.toUpperCase()}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="label">Metric column</span>
          <select className="input" value={metricColumn} onChange={(e) => setMetricColumn(e.target.value)}>
            <option value="">None</option>
            {columnNames.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="label">Group by</span>
          <select className="input" value={groupbyColumn} onChange={(e) => setGroupbyColumn(e.target.value)}>
            <option value="">None</option>
            {columnNames.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="label">Date column</span>
          <select className="input" value={dateColumn} onChange={(e) => setDateColumn(e.target.value)}>
            <option value="">None</option>
            {columnNames.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={includeForecast} onChange={(e) => setIncludeForecast(e.target.checked)} />
          Include forecast
        </label>
        <button
          onClick={() => generateMutation.mutate()}
          data-testid="generate-report-button"
          disabled={generateMutation.isPending}
          className="btn-primary"
        >
          {generateMutation.isPending ? "Generating…" : "Generate report"}
        </button>
      </div>

      <ReportSchedules
        datasetId={params.id}
        settings={{
          format,
          metric_column: metricColumn || null,
          groupby_column: groupbyColumn || null,
          date_column: dateColumn || null,
          include_forecast: includeForecast,
        }}
      />

      <div>
        <h2 className="eyebrow-plain mb-3 text-foreground/70">Generated reports</h2>
        {reportsQuery.data?.length === 0 && (
          <p className="text-sm text-muted-foreground" data-testid="reports-empty-state">
            No reports yet for this dataset.
          </p>
        )}
        <ul className="flex flex-col gap-2" data-testid="reports-list">
          {reportsQuery.data?.map((report) => (
            <li
              key={report.id}
              data-testid="report-row"
              className="flex items-center justify-between rounded-lg border border-border bg-card shadow-card px-4 py-3 text-sm"
            >
              <span className="flex items-center gap-2">
                <span className="uppercase text-foreground/75">{report.format}</span>
                {report.parameters.schedule_id ? <span className="badge" data-testid="report-scheduled-badge">Scheduled</span> : null}
                <span className="text-xs text-muted-foreground">{new Date(report.created_at).toLocaleString()}</span>
              </span>
              <button onClick={() => downloadReport(report, organizationId)} data-testid="download-report-button" className="link">
                Download
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
