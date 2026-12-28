"use client";

import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { Boxes, Trash2 } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { PlotlyChart } from "@/components/plotly-chart";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { timeAgo } from "@/lib/overview";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { DatasetOut } from "@/types/dataset";
import {
  FORECAST_METHOD_LABEL,
  PREDICTION_METHOD_LABEL,
  type ForecastAccuracyOut,
  type ForecastPointOut,
  type MLModelFull,
  type MLModelSummary,
  type ModelKind,
} from "@/types/ml";

const KIND_LABEL: Record<ModelKind, string> = {
  forecast: "Forecast",
  anomaly: "Anomalies",
  segmentation: "Segments",
  prediction: "Prediction",
};
const METHOD_LABEL: Record<string, string> = {
  ...FORECAST_METHOD_LABEL,
  ...PREDICTION_METHOD_LABEL,
  local_outlier_factor: "Local Outlier Factor",
  kmeans: "K-means",
};

const fmt = (v: unknown) =>
  typeof v === "number" ? v.toLocaleString(undefined, { maximumFractionDigits: 2 }) : v == null ? "—" : String(v);

export function modelsQueryKey(organizationId: string | null, datasetId?: string) {
  return ["ml-models", organizationId, datasetId ?? "all"];
}

function headline(m: MLModelSummary): string {
  if (m.kind === "forecast") {
    return `Backtest error ${fmt(m.metrics.rolling_mae)} on ${fmt(m.metrics.rolling_periods)} held-out periods`;
  }
  if (m.kind === "anomaly") return `${fmt(m.metrics.anomaly_count)} unusual rows (${fmt(m.metrics.anomaly_rate_percent)}%)`;
  if (m.kind === "prediction") {
    const pct = (v: unknown) => (typeof v === "number" ? `${Math.round(v * 100)}%` : "—");
    return m.metrics.task === "regression"
      ? `Off by ${fmt(m.metrics.mae)} on average (baseline ${fmt(m.metrics.baseline)}), R² ${fmt(m.metrics.r2)}`
      : `Right for ${pct(m.metrics.accuracy)} of held-out rows (baseline ${pct(m.metrics.baseline)})` +
          (typeof m.metrics.roc_auc === "number" ? `, AUC ${fmt(m.metrics.roc_auc)}` : "");
  }
  return `${fmt(m.metrics.n_clusters)} segments, silhouette ${fmt(m.metrics.silhouette_score)}`;
}

/** Saved models: versions, side-by-side comparison, and forecast accuracy against newer data. */
export function ModelRegistry({
  organizationId,
  datasetId,
  datasets,
}: {
  organizationId: string | null;
  datasetId?: string;
  datasets: DatasetOut[];
}) {
  const membership = useActiveMembership();
  const canEdit = roleAtLeast(membership?.role, "analyst");
  const queryClient = useQueryClient();
  const [kind, setKind] = useState<ModelKind | "">("");
  const [selected, setSelected] = useState<string[]>([]);
  const [accuracyFor, setAccuracyFor] = useState<string | null>(null);
  const params = { organization_id: organizationId, dataset_id: datasetId };

  const models = useQuery({
    queryKey: modelsQueryKey(organizationId, datasetId),
    queryFn: async () => (await apiClient.get<MLModelSummary[]>("/ml/models", { params })).data,
    enabled: !!organizationId,
  });
  const datasetName = useMemo(() => new Map(datasets.map((d) => [d.id, d.name] as const)), [datasets]);

  const remove = useMutation({
    mutationFn: async (id: string) => apiClient.delete(`/ml/models/${id}`, { params: { organization_id: organizationId } }),
    onSuccess: (_r, id) => {
      setSelected((s) => s.filter((x) => x !== id));
      if (accuracyFor === id) setAccuracyFor(null);
      queryClient.invalidateQueries({ queryKey: ["ml-models", organizationId] });
      toast.success("Model deleted");
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const visible = (models.data ?? []).filter((m) => !kind || m.kind === kind);
  const chosen = (models.data ?? []).filter((m) => selected.includes(m.id));

  return (
    <section className="card-pad flex flex-col gap-4" data-testid="model-registry">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold">Saved models</h2>
          <p className="text-xs text-muted-foreground">
            Each save is re-run on the server and numbered per dataset and target. Tick two or more to compare them.
          </p>
        </div>
        <div className="flex gap-1" role="radiogroup" aria-label="Filter models">
          {(["", "forecast", "anomaly", "segmentation", "prediction"] as const).map((k) => (
            <button
              key={k || "all"}
              type="button"
              role="radio"
              aria-checked={kind === k}
              onClick={() => setKind(k)}
              className={`rounded-md px-2.5 py-1 text-xs ${kind === k ? "bg-primary/10 text-foreground" : "text-muted-foreground hover:text-foreground"}`}
            >
              {k ? KIND_LABEL[k] : "All"}
            </button>
          ))}
        </div>
      </div>

      {models.isLoading && <div className="h-16 animate-pulse rounded-lg bg-muted/40" />}
      {models.data && visible.length === 0 && (
        <div className="flex flex-col items-center gap-2 py-6 text-center text-sm text-muted-foreground" data-testid="model-registry-empty">
          <Boxes className="h-6 w-6" />
          {models.data.length === 0
            ? datasetId
              ? "No saved models yet. Run a forecast, anomaly check or segmentation above and save it."
              : "No saved models yet. Open a dataset's ML tab to run and save one."
            : "No saved models of this kind."}
        </div>
      )}

      <ul className="flex flex-col gap-2">
        {visible.map((m) => (
          <li key={m.id} data-testid="model-row" data-kind={m.kind} className="rounded-lg border border-border bg-card px-4 py-3 text-sm shadow-card">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <label className="flex min-w-0 items-start gap-3">
                <input
                  type="checkbox"
                  className="mt-1"
                  data-testid="model-compare-checkbox"
                  checked={selected.includes(m.id)}
                  onChange={(e) => setSelected((s) => (e.target.checked ? [...s, m.id] : s.filter((x) => x !== m.id)))}
                />
                <span className="min-w-0">
                  <span className="font-medium">{m.name}</span>{" "}
                  <span className="rounded bg-muted px-1.5 py-0.5 text-[11px]">v{m.version}</span>{" "}
                  <span className="text-xs text-muted-foreground">
                    {KIND_LABEL[m.kind]} · {METHOD_LABEL[m.method] ?? m.method}
                  </span>
                  <span className="mt-0.5 block text-xs text-muted-foreground">
                    {headline(m)} · {timeAgo(m.created_at)}
                    {!datasetId && (
                      <>
                        {" "}·{" "}
                        <Link href={`/dashboard/datasets/${m.dataset_id}/ml`} className="hover:text-foreground">
                          {datasetName.get(m.dataset_id) ?? "dataset"}
                        </Link>
                      </>
                    )}
                    {m.note && ` · ${m.note}`}
                  </span>
                </span>
              </label>
              <div className="flex shrink-0 gap-2">
                {m.kind === "forecast" && (
                  <button
                    type="button"
                    className="btn-secondary btn-sm"
                    data-testid="model-accuracy-button"
                    onClick={() => setAccuracyFor(accuracyFor === m.id ? null : m.id)}
                  >
                    Check accuracy
                  </button>
                )}
                {canEdit && (
                  <button
                    type="button"
                    className="btn-secondary btn-sm"
                    aria-label={`Delete ${m.name} v${m.version}`}
                    disabled={remove.isPending}
                    onClick={() => {
                      if (window.confirm(`Delete “${m.name}” v${m.version}? This can't be undone.`)) remove.mutate(m.id);
                    }}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            </div>
            {accuracyFor === m.id && organizationId && (
              <AccuracyPanel organizationId={organizationId} model={m} datasets={datasets} />
            )}
          </li>
        ))}
      </ul>

      {chosen.length >= 2 && organizationId && <ComparePanel organizationId={organizationId} models={chosen} datasetName={datasetName} />}
    </section>
  );
}

function ComparePanel({
  organizationId,
  models,
  datasetName,
}: {
  organizationId: string;
  models: MLModelSummary[];
  datasetName: Map<string, string>;
}) {
  const kinds = new Set(models.map((m) => m.kind));
  const full = useQueries({
    queries: models.map((m) => ({
      queryKey: ["ml-model", organizationId, m.id],
      queryFn: async () =>
        (await apiClient.get<MLModelFull>(`/ml/models/${m.id}`, { params: { organization_id: organizationId } })).data,
      enabled: kinds.size === 1 && m.kind === "forecast",
      staleTime: Infinity,
    })),
  });

  if (kinds.size > 1) {
    return (
      <p className="rounded-lg border border-dashed border-border px-4 py-3 text-sm text-muted-foreground" data-testid="model-compare-mixed">
        Pick models of the same kind to compare them.
      </p>
    );
  }
  const kind = models[0].kind;
  const rows: { label: string; value: (m: MLModelSummary) => unknown; best?: "min" | "max"; metric?: string }[] =
    kind === "forecast"
      ? [
          { label: "Method", value: (m) => METHOD_LABEL[m.method] ?? m.method },
          { label: "Metric", value: (m) => m.parameters.metric_column },
          { label: "Backtest error (MAE)", value: (m) => m.metrics.rolling_mae, best: "min", metric: "rolling_mae" },
          { label: "Backtest error (%)", value: (m) => m.metrics.rolling_mape_percent, best: "min", metric: "rolling_mape_percent" },
          { label: "Held-out periods", value: (m) => m.metrics.rolling_periods },
          { label: "History periods", value: (m) => m.metrics.history_periods },
          { label: "Periods ahead", value: (m) => m.metrics.periods_ahead },
        ]
      : kind === "prediction"
        ? [
            { label: "Method", value: (m) => METHOD_LABEL[m.method] ?? m.method },
            { label: "Predicts", value: (m) => m.parameters.target_column },
            {
              label: "Input columns",
              value: (m) => ((m.parameters.feature_columns as string[]).length ? (m.parameters.feature_columns as string[]).join(", ") : "All usable"),
            },
            { label: "Accuracy", value: (m) => m.metrics.accuracy, best: "max", metric: "accuracy" },
            { label: "F1", value: (m) => m.metrics.f1, best: "max", metric: "f1" },
            { label: "AUC", value: (m) => m.metrics.roc_auc, best: "max", metric: "roc_auc" },
            { label: "Average error (MAE)", value: (m) => m.metrics.mae, best: "min", metric: "mae" },
            { label: "R²", value: (m) => m.metrics.r2, best: "max", metric: "r2" },
            { label: "Baseline", value: (m) => m.metrics.baseline },
            { label: "Held-out rows", value: (m) => m.metrics.test_rows },
          ]
        : kind === "anomaly"
        ? [
            { label: "Columns", value: (m) => (m.parameters.columns as string[]).join(", ") },
            { label: "Expected share of outliers", value: (m) => m.parameters.contamination },
            { label: "Unusual rows", value: (m) => m.metrics.anomaly_count },
            { label: "Unusual rows (%)", value: (m) => m.metrics.anomaly_rate_percent },
            { label: "Rows checked", value: (m) => m.metrics.rows_evaluated },
          ]
        : [
            { label: "Columns", value: (m) => (m.parameters.columns as string[]).join(", ") },
            { label: "Segments", value: (m) => m.metrics.n_clusters },
            { label: "Silhouette (higher is better)", value: (m) => m.metrics.silhouette_score, best: "max", metric: "silhouette_score" },
            { label: "Rows segmented", value: (m) => m.metrics.rows_segmented },
          ];

  const bestId = (metric: string, best: "min" | "max") => {
    const scored = models.filter((m) => typeof m.metrics[metric] === "number");
    if (scored.length < 2) return null;
    return scored.reduce((a, b) =>
      best === "min" ? ((b.metrics[metric] as number) < (a.metrics[metric] as number) ? b : a) : (b.metrics[metric] as number) > (a.metrics[metric] as number) ? b : a
    ).id;
  };

  const forecasts = full.map((q) => q.data).filter(Boolean) as MLModelFull[];
  const figure =
    kind === "forecast" && forecasts.length === models.length
      ? {
          data: [
            {
              type: "scatter",
              mode: "lines+markers",
              name: "Observed",
              x: (forecasts[0].result.history as ForecastPointOut[]).map((p) => p.period),
              y: (forecasts[0].result.history as ForecastPointOut[]).map((p) => p.value),
            },
            ...forecasts.map((m) => ({
              type: "scatter",
              mode: "lines+markers",
              name: `${m.name} v${m.version}`,
              line: { dash: "dash" },
              x: (m.result.forecast as ForecastPointOut[]).map((p) => p.period),
              y: (m.result.forecast as ForecastPointOut[]).map((p) => p.value),
            })),
          ],
        }
      : null;

  return (
    <div className="flex flex-col gap-3 border-t border-border pt-4" data-testid="model-compare">
      <h3 className="text-sm font-semibold">Comparing {models.length} models</h3>
      <div className="overflow-x-auto">
        <table className="data-table">
          <thead>
            <tr>
              <th />
              {models.map((m) => (
                <th key={m.id}>
                  {m.name} v{m.version}
                  <span className="block text-[11px] font-normal text-muted-foreground">{datasetName.get(m.dataset_id) ?? ""}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const winner = row.best && row.metric ? bestId(row.metric, row.best) : null;
              return (
                <tr key={row.label}>
                  <td className="text-xs text-muted-foreground">{row.label}</td>
                  {models.map((m) => (
                    <td
                      key={m.id}
                      className={winner === m.id ? "font-semibold text-success" : undefined}
                      data-testid={winner === m.id ? "model-compare-best" : undefined}
                    >
                      {fmt(row.value(m))}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {kind === "forecast" && (
        <p className="text-xs text-muted-foreground">
          Backtest errors are only comparable between forecasts of the same data. Lower is better.
        </p>
      )}
      {figure && <PlotlyChart figure={figure} height={300} />}
    </div>
  );
}

function AccuracyPanel({ organizationId, model, datasets }: { organizationId: string; model: MLModelSummary; datasets: DatasetOut[] }) {
  const dateColumn = String(model.parameters.date_column);
  const metricColumn = String(model.parameters.metric_column);
  // Datasets that have the forecast's columns, newest first: newer data arrives as a new upload.
  const candidates = datasets
    .filter((d) => d.columns.some((c) => c.name === dateColumn) && d.columns.some((c) => c.name === metricColumn))
    .sort((a, b) => b.created_at.localeCompare(a.created_at));
  const [against, setAgainst] = useState(candidates.find((d) => d.id !== model.dataset_id)?.id ?? model.dataset_id);

  const check = useQuery({
    queryKey: ["ml-accuracy", organizationId, model.id, against],
    queryFn: async () =>
      (
        await apiClient.get<ForecastAccuracyOut>(`/ml/models/${model.id}/accuracy`, {
          params: { organization_id: organizationId, against_dataset_id: against },
        })
      ).data,
    retry: false,
  });
  const result = check.data;

  return (
    <div className="mt-3 flex flex-col gap-3 border-t border-border pt-3" data-testid="model-accuracy">
      <label className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        Compare its forecast with actual values in
        <select className="input py-1 text-xs" value={against} onChange={(e) => setAgainst(e.target.value)} data-testid="model-accuracy-dataset">
          {candidates.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
              {d.id === model.dataset_id ? " (the data it was trained on)" : ""}
            </option>
          ))}
        </select>
      </label>
      {check.isLoading && <div className="h-10 animate-pulse rounded bg-muted/40" />}
      {check.error && <p className="text-xs text-danger">{extractErrorMessage(check.error)}</p>}
      {result && (
        <>
          <p className="text-sm" data-testid="model-accuracy-summary">
            {result.periods_observed === 0
              ? result.note
              : `Off by ${fmt(result.mae)} on average (${fmt(result.mape_percent)}%) across ${result.periods_observed} of ${result.periods_forecast} forecast periods. The backtest expected about ${fmt(result.expected_mae)}.`}
          </p>
          {result.periods_observed > 0 && (
            <>
              <table className="data-table text-xs">
                <thead>
                  <tr>
                    <th>Period</th>
                    <th>Forecast</th>
                    <th>Actual</th>
                    <th>Difference</th>
                  </tr>
                </thead>
                <tbody>
                  {result.points.map((p) => (
                    <tr key={p.period}>
                      <td>{p.period}</td>
                      <td>{fmt(p.predicted)}</td>
                      <td>{p.actual == null ? "not yet" : fmt(p.actual)}</td>
                      <td>
                        {p.error == null ? "—" : fmt(p.error)}
                        {p.within_interval === false && <span className="ml-1 text-warning">outside range</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="text-xs text-muted-foreground">{result.note}</p>
            </>
          )}
        </>
      )}
    </div>
  );
}
