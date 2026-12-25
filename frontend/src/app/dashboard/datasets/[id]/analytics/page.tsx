"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { ChartBuilder } from "@/components/chart-builder";
import { PlotlyChart } from "@/components/plotly-chart";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import type { ChartOut, KpiResultOut } from "@/types/analytics";
import type { DatasetOut } from "@/types/dataset";

export default function DatasetAnalyticsPage() {
  const params = useParams<{ id: string }>();
  const organizationId = useAuthStore((s) => s.activeOrganizationId);

  const [metricColumn, setMetricColumn] = useState("");
  const [groupbyColumn, setGroupbyColumn] = useState("");
  const [dateColumn, setDateColumn] = useState("");
  const [kpiResult, setKpiResult] = useState<KpiResultOut | null>(null);
  const [chartFigure, setChartFigure] = useState<ChartOut["figure"] | null>(null);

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

  const kpiMutation = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<KpiResultOut>(
        `/analytics/datasets/${params.id}/kpi`,
        { metric_column: metricColumn, groupby_column: groupbyColumn || null, date_column: dateColumn || null },
        { params: { organization_id: organizationId } }
      );
      return data;
    },
    onSuccess: async (data) => {
      setKpiResult(data);
      if (groupbyColumn) {
        try {
          const { data: chart } = await apiClient.post<ChartOut>(
            `/analytics/datasets/${params.id}/chart`,
            { chart_type: "bar", x: groupbyColumn, y: metricColumn, agg: "sum" },
            { params: { organization_id: organizationId } }
          );
          setChartFigure(chart.figure);
        } catch (error) {
          toast.error(extractErrorMessage(error));
        }
      } else {
        setChartFigure(null);
      }
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const numericColumns = datasetQuery.data?.columns.filter((c) => c.inferred_type === "integer" || c.inferred_type === "float") ?? [];
  const allColumns = datasetQuery.data?.columns ?? [];

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="mb-1 text-xl font-semibold">Analytics</h1>
        <p className="text-sm text-muted-foreground">
          Compute KPIs from this dataset&apos;s actual values, or build any chart below.
        </p>
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          kpiMutation.mutate();
        }}
        className="card-pad flex flex-wrap items-end gap-3"
      >
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="label">Metric column (numeric)</span>
          <select
            data-testid="metric-column-select"
            value={metricColumn}
            onChange={(e) => setMetricColumn(e.target.value)}
            className="input"
            required
          >
            <option value="">Select…</option>
            {numericColumns.map((c) => (
              <option key={c.name} value={c.name}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="label">Group by (optional)</span>
          <select
            data-testid="groupby-column-select"
            value={groupbyColumn}
            onChange={(e) => setGroupbyColumn(e.target.value)}
            className="input"
          >
            <option value="">None</option>
            {allColumns.map((c) => (
              <option key={c.name} value={c.name}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="label">Date column (optional)</span>
          <select
            data-testid="date-column-select"
            value={dateColumn}
            onChange={(e) => setDateColumn(e.target.value)}
            className="input"
          >
            <option value="">None</option>
            {allColumns.map((c) => (
              <option key={c.name} value={c.name}>
                {c.name}
              </option>
            ))}
          </select>
        </label>
        <button
          type="submit"
          data-testid="compute-kpi-button"
          disabled={!metricColumn || kpiMutation.isPending}
          className="btn-primary"
        >
          {kpiMutation.isPending ? "Computing…" : "Compute"}
        </button>
      </form>

      {kpiResult && (
        <div data-testid="kpi-result" className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <StatCard label="Total" value={kpiResult.total.toLocaleString()} />
          <StatCard label="Mean" value={kpiResult.mean.toLocaleString()} />
          {kpiResult.period_comparison && (
            <StatCard
              label={`vs. ${kpiResult.period_comparison.previous_period}`}
              value={`${kpiResult.period_comparison.growth_rate_percent ?? "—"}%`}
              tone={kpiResult.period_comparison.trend === "decrease" ? "down" : "up"}
            />
          )}
        </div>
      )}

      {kpiResult?.top_contributors_to_change && kpiResult.top_contributors_to_change.length > 0 && (
        <div>
          <h2 className="eyebrow-plain mb-3 text-foreground/70">
            Biggest contributors to the change (correlation only — not a causal claim)
          </h2>
          <ul className="flex flex-col gap-1 text-sm" data-testid="contributors-list">
            {kpiResult.top_contributors_to_change.slice(0, 5).map((c) => (
              <li key={c.group} className="flex justify-between rounded-md bg-muted/60 px-3 py-2">
                <span>{c.group}</span>
                <span className={c.delta < 0 ? "text-danger" : "text-success"}>
                  {c.delta >= 0 ? "+" : ""}
                  {c.delta.toLocaleString()}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {chartFigure && (
        <div data-testid="analytics-chart" className="card-pad">
          <h3 className="text-sm font-medium">
            Total {metricColumn} by {groupbyColumn}
          </h3>
          <PlotlyChart figure={chartFigure} />
        </div>
      )}

      {datasetQuery.data && organizationId && (
        <ChartBuilder datasetId={params.id} organizationId={organizationId} columns={datasetQuery.data.columns} />
      )}
    </div>
  );
}

function StatCard({ label, value, tone }: { label: string; value: string; tone?: "up" | "down" }) {
  return (
    <div className="card-pad">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div
        className={`mt-1 text-xl font-semibold ${
          tone === "down" ? "text-danger" : tone === "up" ? "text-success" : ""
        }`}
      >
        {value}
      </div>
    </div>
  );
}
