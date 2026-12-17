"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { PlotlyChart } from "@/components/plotly-chart";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import type { AnomalyDetectionResultOut, ForecastResultOut, SegmentationResultOut } from "@/types/ml";
import type { DatasetOut } from "@/types/dataset";

export default function DatasetMlPage() {
  const params = useParams<{ id: string }>();
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const orgParams = { params: { organization_id: organizationId } };

  const datasetQuery = useQuery({
    queryKey: ["dataset", organizationId, params.id],
    queryFn: async () => {
      const { data } = await apiClient.get<DatasetOut>(`/ingestion/datasets/${params.id}`, orgParams);
      return data;
    },
    enabled: !!organizationId && !!params.id,
  });

  const numericColumns = datasetQuery.data?.columns.filter((c) => c.inferred_type === "integer" || c.inferred_type === "float") ?? [];
  const allColumns = datasetQuery.data?.columns ?? [];

  return (
    <div className="flex flex-col gap-10">
      <div>
        <h1 className="mb-1 text-2xl font-semibold">Machine Learning</h1>
        <p className="text-sm text-foreground/60">
          Forecasting, anomaly detection, and segmentation - computed from this dataset&apos;s real values.
        </p>
      </div>

      <ForecastSection datasetId={params.id} organizationId={organizationId} allColumns={allColumns.map((c) => c.name)} numericColumns={numericColumns.map((c) => c.name)} />
      <AnomalySection datasetId={params.id} organizationId={organizationId} numericColumns={numericColumns.map((c) => c.name)} />
      <SegmentationSection datasetId={params.id} organizationId={organizationId} numericColumns={numericColumns.map((c) => c.name)} />
    </div>
  );
}

function ForecastSection({
  datasetId,
  organizationId,
  allColumns,
  numericColumns,
}: {
  datasetId: string;
  organizationId: string | null;
  allColumns: string[];
  numericColumns: string[];
}) {
  const [dateColumn, setDateColumn] = useState("");
  const [metricColumn, setMetricColumn] = useState("");

  const mutation = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<ForecastResultOut>(
        `/ml/datasets/${datasetId}/forecast`,
        { date_column: dateColumn, metric_column: metricColumn, periods_ahead: 3 },
        { params: { organization_id: organizationId } }
      );
      return data;
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const result = mutation.data;
  const figure = result && {
    data: [
      {
        type: "scatter",
        mode: "lines+markers",
        name: "Observed",
        x: result.history.map((p) => p.period),
        y: result.history.map((p) => p.value),
      },
      {
        type: "scatter",
        mode: "lines+markers",
        name: "Forecast",
        line: { dash: "dash" },
        x: result.forecast.map((p) => p.period),
        y: result.forecast.map((p) => p.value),
      },
    ],
  };

  return (
    <section>
      <h2 className="mb-3 text-lg font-medium">Forecast</h2>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
        className="mb-4 flex flex-wrap items-end gap-3"
      >
        <ColumnSelect label="Date column" testId="forecast-date-column" value={dateColumn} onChange={setDateColumn} options={allColumns} />
        <ColumnSelect label="Metric column" testId="forecast-metric-column" value={metricColumn} onChange={setMetricColumn} options={numericColumns} />
        <button
          type="submit"
          data-testid="run-forecast-button"
          disabled={!dateColumn || !metricColumn || mutation.isPending}
          className="rounded-md bg-white/90 px-4 py-2 text-sm font-medium text-background disabled:opacity-50"
        >
          {mutation.isPending ? "Forecasting…" : "Forecast"}
        </button>
      </form>

      {result && (
        <div data-testid="forecast-result" className="flex flex-col gap-3">
          {result.warning && <p className="text-xs text-yellow-300">{result.warning}</p>}
          <p className="text-xs text-foreground/60">
            Backtest MAE: {result.evaluation.backtest_mae} ({result.evaluation.method})
          </p>
          {figure && (
            <div className="rounded-lg border border-white/10 p-4">
              <PlotlyChart figure={figure} />
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function AnomalySection({
  datasetId,
  organizationId,
  numericColumns,
}: {
  datasetId: string;
  organizationId: string | null;
  numericColumns: string[];
}) {
  const [selected, setSelected] = useState<string[]>([]);

  const mutation = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<AnomalyDetectionResultOut>(
        `/ml/datasets/${datasetId}/anomalies`,
        { columns: selected },
        { params: { organization_id: organizationId } }
      );
      return data;
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  return (
    <section>
      <h2 className="mb-3 text-lg font-medium">Anomaly Detection</h2>
      <MultiColumnPicker testId="anomaly-columns" options={numericColumns} selected={selected} onChange={setSelected} />
      <button
        onClick={() => mutation.mutate()}
        data-testid="run-anomaly-button"
        disabled={selected.length === 0 || mutation.isPending}
        className="mt-3 rounded-md bg-white/90 px-4 py-2 text-sm font-medium text-background disabled:opacity-50"
      >
        {mutation.isPending ? "Detecting…" : "Detect anomalies"}
      </button>

      {mutation.data && (
        <div data-testid="anomaly-result" className="mt-4">
          <p className="mb-2 text-sm text-foreground/60">
            {mutation.data.anomaly_count} anomalies found across {mutation.data.rows_evaluated} rows ({mutation.data.method})
          </p>
          <ul className="flex flex-col gap-1 text-sm">
            {mutation.data.anomalies.slice(0, 10).map((a) => (
              <li key={a.row_index} className="flex justify-between rounded-md bg-white/5 px-3 py-2">
                <span>Row {a.row_index}</span>
                <span className="text-foreground/60">score {a.anomaly_score}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function SegmentationSection({
  datasetId,
  organizationId,
  numericColumns,
}: {
  datasetId: string;
  organizationId: string | null;
  numericColumns: string[];
}) {
  const [selected, setSelected] = useState<string[]>([]);
  const [nClusters, setNClusters] = useState(3);

  const mutation = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<SegmentationResultOut>(
        `/ml/datasets/${datasetId}/segments`,
        { columns: selected, n_clusters: nClusters },
        { params: { organization_id: organizationId } }
      );
      return data;
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  return (
    <section>
      <h2 className="mb-3 text-lg font-medium">Segmentation</h2>
      <MultiColumnPicker testId="segmentation-columns" options={numericColumns} selected={selected} onChange={setSelected} />
      <label className="mt-3 flex items-center gap-2 text-sm">
        Clusters:
        <input
          type="number"
          min={2}
          max={10}
          value={nClusters}
          onChange={(e) => setNClusters(Number(e.target.value))}
          className="input w-20"
          data-testid="n-clusters-input"
        />
      </label>
      <button
        onClick={() => mutation.mutate()}
        data-testid="run-segmentation-button"
        disabled={selected.length === 0 || mutation.isPending}
        className="mt-3 rounded-md bg-white/90 px-4 py-2 text-sm font-medium text-background disabled:opacity-50"
      >
        {mutation.isPending ? "Segmenting…" : "Segment"}
      </button>

      {mutation.data && (
        <div data-testid="segmentation-result" className="mt-4">
          <p className="mb-2 text-xs text-foreground/50">{mutation.data.silhouette_score_explanation}</p>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            {mutation.data.cluster_profiles.map((c) => (
              <div key={c.cluster_id} className="rounded-md bg-white/5 p-3 text-sm">
                <div className="font-medium">Cluster {c.cluster_id}</div>
                <div className="text-xs text-foreground/60">{c.size} rows</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}

function ColumnSelect({
  label,
  testId,
  value,
  onChange,
  options,
}: {
  label: string;
  testId: string;
  value: string;
  onChange: (v: string) => void;
  options: string[];
}) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      <span>{label}</span>
      <select data-testid={testId} value={value} onChange={(e) => onChange(e.target.value)} className="input">
        <option value="">Select…</option>
        {options.map((c) => (
          <option key={c} value={c}>
            {c}
          </option>
        ))}
      </select>
    </label>
  );
}

function MultiColumnPicker({
  testId,
  options,
  selected,
  onChange,
}: {
  testId: string;
  options: string[];
  selected: string[];
  onChange: (v: string[]) => void;
}) {
  function toggle(col: string) {
    onChange(selected.includes(col) ? selected.filter((c) => c !== col) : [...selected, col]);
  }
  return (
    <div data-testid={testId} className="flex flex-wrap gap-2">
      {options.map((col) => (
        <button
          key={col}
          type="button"
          onClick={() => toggle(col)}
          className={`rounded-full border px-3 py-1 text-xs ${
            selected.includes(col) ? "border-white/60 bg-white/10" : "border-white/15 text-foreground/60"
          }`}
        >
          {col}
        </button>
      ))}
    </div>
  );
}
