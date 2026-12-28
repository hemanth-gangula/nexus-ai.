"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { ModelRegistry } from "@/components/model-registry";
import { PlotlyChart } from "@/components/plotly-chart";
import { PredictionSection } from "@/components/prediction-section";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import {
  FORECAST_METHOD_LABEL,
  type AnomalyDetectionResultOut,
  type ForecastCompareOut,
  type ForecastMethod,
  type ForecastResultOut,
  type MLModelFull,
  type ModelKind,
  type SegmentationResultOut,
} from "@/types/ml";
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

  const datasetsQuery = useQuery({
    queryKey: ["datasets", organizationId],
    queryFn: async () => (await apiClient.get<DatasetOut[]>("/ingestion/datasets", orgParams)).data,
    enabled: !!organizationId,
  });

  const numericColumns = datasetQuery.data?.columns.filter((c) => c.inferred_type === "integer" || c.inferred_type === "float") ?? [];
  const allColumns = datasetQuery.data?.columns ?? [];

  return (
    <div className="flex flex-col gap-10">
      <div>
        <h1 className="mb-1 text-xl font-semibold">Machine Learning</h1>
        <p className="text-sm text-muted-foreground">
          Prediction, forecasting, anomaly detection and segmentation, computed from this dataset&apos;s real values.
        </p>
      </div>

      <PredictionSection
        datasetId={params.id}
        organizationId={organizationId}
        columns={allColumns.map((c) => c.name)}
        datasets={datasetsQuery.data ?? []}
        renderSave={(parameters) => (
          <SaveModelButton datasetId={params.id} organizationId={organizationId} kind="prediction" parameters={{ ...parameters }} />
        )}
      />
      <ForecastSection datasetId={params.id} organizationId={organizationId} allColumns={allColumns.map((c) => c.name)} numericColumns={numericColumns.map((c) => c.name)} />
      <AnomalySection datasetId={params.id} organizationId={organizationId} numericColumns={numericColumns.map((c) => c.name)} />
      <SegmentationSection datasetId={params.id} organizationId={organizationId} numericColumns={numericColumns.map((c) => c.name)} />
      <ModelRegistry organizationId={organizationId} datasetId={params.id} datasets={datasetsQuery.data ?? []} />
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
  const [method, setMethod] = useState<ForecastMethod>("linear_trend");

  const mutation = useMutation({
    mutationFn: async (m: ForecastMethod) => {
      const { data } = await apiClient.post<ForecastResultOut>(
        `/ml/datasets/${datasetId}/forecast`,
        { date_column: dateColumn, metric_column: metricColumn, periods_ahead: 3, method: m },
        { params: { organization_id: organizationId } }
      );
      return data;
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const compare = useMutation({
    mutationFn: async () =>
      (
        await apiClient.post<ForecastCompareOut>(
          `/ml/datasets/${datasetId}/forecast/compare`,
          { date_column: dateColumn, metric_column: metricColumn },
          { params: { organization_id: organizationId } }
        )
      ).data,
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
    <section className="card-pad">
      <h2 className="mb-4 text-base font-semibold">Forecast</h2>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate(method);
        }}
        className="mb-4 flex flex-wrap items-end gap-3"
      >
        <ColumnSelect label="Date column" testId="forecast-date-column" value={dateColumn} onChange={setDateColumn} options={allColumns} />
        <ColumnSelect label="Metric column" testId="forecast-metric-column" value={metricColumn} onChange={setMetricColumn} options={numericColumns} />
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="label">Method</span>
          <select
            data-testid="forecast-method"
            value={method}
            onChange={(e) => setMethod(e.target.value as ForecastMethod)}
            className="input"
          >
            {(Object.keys(FORECAST_METHOD_LABEL) as ForecastMethod[]).map((m) => (
              <option key={m} value={m}>
                {FORECAST_METHOD_LABEL[m]}
              </option>
            ))}
          </select>
        </label>
        <button
          type="submit"
          data-testid="run-forecast-button"
          disabled={!dateColumn || !metricColumn || mutation.isPending}
          className="btn-primary"
        >
          {mutation.isPending ? "Forecasting…" : "Forecast"}
        </button>
        <button
          type="button"
          data-testid="compare-forecast-methods"
          disabled={!dateColumn || !metricColumn || compare.isPending}
          onClick={() => compare.mutate()}
          className="btn-secondary"
        >
          {compare.isPending ? "Comparing…" : "Compare methods"}
        </button>
      </form>

      {compare.data && (
        <div className="mb-4 flex flex-col gap-2" data-testid="forecast-compare-result">
          <table className="data-table text-sm">
            <thead>
              <tr>
                <th>Method</th>
                <th>Average miss (MAE)</th>
                <th>Average miss (%)</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {compare.data.methods.map((m) => (
                <tr key={m.method} data-testid="forecast-compare-row" data-best={m.method === compare.data.best_method}>
                  <td>
                    {FORECAST_METHOD_LABEL[m.method]}
                    {m.method === compare.data.best_method && <span className="ml-2 text-xs text-success">best</span>}
                  </td>
                  <td>{m.mae.toLocaleString(undefined, { maximumFractionDigits: 2 })}</td>
                  <td>{m.mape_percent == null ? "—" : `${m.mape_percent}%`}</td>
                  <td className="text-right">
                    <button
                      type="button"
                      className="link text-xs"
                      onClick={() => {
                        setMethod(m.method);
                        mutation.mutate(m.method);
                      }}
                    >
                      Use
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-xs text-muted-foreground">{compare.data.explanation}</p>
        </div>
      )}

      {result && (
        <div data-testid="forecast-result" className="flex flex-col gap-3">
          {result.warning && <p className="text-xs text-warning">{result.warning}</p>}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-muted-foreground">
              {FORECAST_METHOD_LABEL[result.method]} · backtest error{" "}
              {result.evaluation.rolling_mae ?? result.evaluation.backtest_mae} on the last{" "}
              {result.evaluation.rolling_periods ?? 1} held-out periods (each forecast only from earlier periods)
            </p>
            <SaveModelButton
              datasetId={datasetId}
              organizationId={organizationId}
              kind="forecast"
              parameters={{ date_column: dateColumn, metric_column: metricColumn, periods_ahead: 3, method: result.method }}
            />
          </div>
          {figure && (
            <div className="card-pad">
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
    <section className="card-pad">
      <h2 className="mb-4 text-base font-semibold">Anomaly Detection</h2>
      <MultiColumnPicker testId="anomaly-columns" options={numericColumns} selected={selected} onChange={setSelected} />
      <button
        onClick={() => mutation.mutate()}
        data-testid="run-anomaly-button"
        disabled={selected.length === 0 || mutation.isPending}
        className="mt-3 btn-primary"
      >
        {mutation.isPending ? "Detecting…" : "Detect anomalies"}
      </button>

      {mutation.data && (
        <div data-testid="anomaly-result" className="mt-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-muted-foreground">
              {mutation.data.anomaly_count} anomalies found across {mutation.data.rows_evaluated} rows ({mutation.data.method})
            </p>
            <SaveModelButton
              datasetId={datasetId}
              organizationId={organizationId}
              kind="anomaly"
              parameters={{ columns: mutation.data.columns_used }}
            />
          </div>
          <ul className="flex flex-col gap-1 text-sm">
            {mutation.data.anomalies.slice(0, 10).map((a) => (
              <li key={a.row_index} className="flex justify-between rounded-md bg-muted/60 px-3 py-2">
                <span>Row {a.row_index}</span>
                <span className="text-muted-foreground">score {a.anomaly_score}</span>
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
    <section className="card-pad">
      <h2 className="mb-4 text-base font-semibold">Segmentation</h2>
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
        className="mt-3 btn-primary"
      >
        {mutation.isPending ? "Segmenting…" : "Segment"}
      </button>

      {mutation.data && (
        <div data-testid="segmentation-result" className="mt-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
            <p className="text-xs text-muted-foreground">
              Silhouette {mutation.data.silhouette_score ?? "—"}. {mutation.data.silhouette_score_explanation}
            </p>
            <SaveModelButton
              datasetId={datasetId}
              organizationId={organizationId}
              kind="segmentation"
              parameters={{ columns: selected, n_clusters: mutation.data.n_clusters }}
            />
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            {mutation.data.cluster_profiles.map((c) => (
              <div key={c.cluster_id} className="rounded-md bg-muted/60 p-3 text-sm">
                <div className="font-medium">Cluster {c.cluster_id}</div>
                <div className="text-xs text-muted-foreground">{c.size} rows</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}

function SaveModelButton({
  datasetId,
  organizationId,
  kind,
  parameters,
}: {
  datasetId: string;
  organizationId: string | null;
  kind: ModelKind;
  parameters: Record<string, unknown>;
}) {
  const membership = useActiveMembership();
  const queryClient = useQueryClient();
  const save = useMutation({
    mutationFn: async () =>
      (
        await apiClient.post<MLModelFull>(
          `/ml/datasets/${datasetId}/models`,
          { kind, parameters },
          { params: { organization_id: organizationId } }
        )
      ).data,
    onSuccess: (m) => {
      toast.success(`Saved “${m.name}” as v${m.version}`);
      queryClient.invalidateQueries({ queryKey: ["ml-models", organizationId] });
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });
  if (!roleAtLeast(membership?.role, "analyst")) return null;
  return (
    <button
      type="button"
      className="btn-secondary btn-sm"
      data-testid={`save-${kind}-model`}
      disabled={save.isPending}
      onClick={() => save.mutate()}
    >
      {save.isPending ? "Saving…" : "Save model"}
    </button>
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
    <label className="flex flex-col gap-1.5 text-sm">
      <span className="label">{label}</span>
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
            selected.includes(col) ? "border-primary/50 bg-primary/10" : "border-border text-muted-foreground"
          }`}
        >
          {col}
        </button>
      ))}
    </div>
  );
}
