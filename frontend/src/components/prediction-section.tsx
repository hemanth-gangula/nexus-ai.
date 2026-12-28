"use client";

import { useMutation } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState, type ReactNode } from "react";
import { toast } from "sonner";

import { StatTile } from "@/components/ui/stat-tile";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import type { DatasetOut } from "@/types/dataset";
import type { PredictionMethod, PredictionRequest, PredictionResultOut, PredictionScores } from "@/types/ml";

const pct = (v: number | null | undefined) => (typeof v === "number" ? `${Math.round(v * 100)}%` : "—");
const num = (v: number | null | undefined) =>
  typeof v === "number" ? v.toLocaleString(undefined, { maximumFractionDigits: 2 }) : "—";

const METHOD_OPTIONS: { value: PredictionMethod; label: string }[] = [
  { value: "auto", label: "Auto: try each, keep the best" },
  { value: "logistic_regression", label: "Logistic regression (categories)" },
  { value: "linear_regression", label: "Linear regression (numbers)" },
  { value: "decision_tree", label: "Decision tree" },
];

/** Predict one column from the others: train on 75% of rows, test on the rest. */
export function PredictionSection({
  datasetId,
  organizationId,
  columns,
  datasets,
  renderSave,
}: {
  datasetId: string;
  organizationId: string | null;
  columns: string[];
  datasets: DatasetOut[];
  renderSave: (parameters: PredictionRequest) => ReactNode;
}) {
  const [target, setTarget] = useState("");
  const [inputs, setInputs] = useState<string[]>([]);
  const [method, setMethod] = useState<PredictionMethod>("auto");
  const [applyTo, setApplyTo] = useState("");
  // Training can take a while on a big dataset: longer than the usual request timeout.
  const params = { params: { organization_id: organizationId }, timeout: 120_000 };

  const request = (): PredictionRequest => ({
    target_column: target,
    feature_columns: inputs.filter((c) => c !== target),
    method,
    positive_class: null,
  });

  const run = useMutation({
    mutationFn: async (body: PredictionRequest) =>
      (await apiClient.post<PredictionResultOut>(`/ml/datasets/${datasetId}/predict`, body, params)).data,
    onError: (error) => toast.error(extractErrorMessage(error)),
  });
  // What the shown result was trained with, for saving and downloading.
  const [trainedWith, setTrainedWith] = useState<PredictionRequest | null>(null);

  const download = useMutation({
    mutationFn: async (otherDatasetId: string | null) => {
      const response = await apiClient.post(
        `/ml/datasets/${datasetId}/predict/download`,
        { ...trainedWith, apply_to_dataset_id: otherDatasetId },
        { ...params, responseType: "blob" }
      );
      const disposition = String(response.headers["content-disposition"] ?? "");
      const name = /filename="([^"]+)"/.exec(disposition)?.[1] ?? "predictions.csv";
      const url = window.URL.createObjectURL(response.data as Blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = name;
      link.click();
      window.URL.revokeObjectURL(url);
    },
    onError: async (error) => {
      // A blob error body: read the message out of it.
      const data = (error as { response?: { data?: unknown } }).response?.data;
      if (data instanceof Blob) {
        try {
          toast.error(JSON.parse(await data.text()).detail ?? "Download failed");
          return;
        } catch {
          /* fall through */
        }
      }
      toast.error(extractErrorMessage(error));
    },
  });

  const result = run.data;
  const otherDatasets = datasets.filter((d) => d.id !== datasetId && d.status === "ready");

  return (
    <section className="card-pad" data-testid="prediction-section">
      <h2 className="mb-1 text-base font-semibold">Prediction</h2>
      <p className="mb-4 text-sm text-muted-foreground">
        Predict one column from the others: a yes/no or a category (will this customer leave?) or a number. The model learns
        from 75% of the rows and is tested on the other 25%, which it never saw.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="label">Predict</span>
          <select className="input" data-testid="prediction-target" value={target} onChange={(e) => setTarget(e.target.value)}>
            <option value="">Select a column…</option>
            {columns.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5 text-sm">
          <span className="label">Method</span>
          <select
            className="input"
            data-testid="prediction-method"
            value={method}
            onChange={(e) => setMethod(e.target.value as PredictionMethod)}
          >
            {METHOD_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      {target && (
        <div className="mt-3">
          <div className="label mb-1.5">
            From {inputs.filter((c) => c !== target).length ? "these columns" : "every usable column (or pick some)"}
          </div>
          <div className="flex flex-wrap gap-2" data-testid="prediction-inputs">
            {columns
              .filter((c) => c !== target)
              .map((c) => {
                const on = inputs.includes(c);
                return (
                  <button
                    key={c}
                    type="button"
                    aria-pressed={on}
                    onClick={() => setInputs(on ? inputs.filter((x) => x !== c) : [...inputs, c])}
                    className={`rounded-full border px-3 py-1 text-xs ${
                      on ? "border-primary/50 bg-primary/10" : "border-border text-muted-foreground"
                    }`}
                  >
                    {c}
                  </button>
                );
              })}
          </div>
        </div>
      )}
      <button
        type="button"
        className="btn-primary mt-4"
        data-testid="run-prediction-button"
        disabled={!target || run.isPending}
        onClick={() => {
          const body = request();
          setTrainedWith(body);
          run.mutate(body);
        }}
      >
        {run.isPending ? "Training and testing…" : "Train and test"}
      </button>

      {result && trainedWith && (
        <div className="mt-6 flex flex-col gap-6" data-testid="prediction-result">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <p className="max-w-3xl text-sm" data-testid="prediction-summary">
              <span className="font-medium">{result.method_label}</span> predicting <strong>{result.target_column}</strong>.{" "}
              {result.summary}
            </p>
            {renderSave(trainedWith)}
          </div>

          <ScoreTiles result={result} />

          <div className="grid gap-6 lg:grid-cols-2">
            <div>
              <h3 className="mb-2 text-sm font-semibold">What drives {result.target_column}</h3>
              <p className="mb-3 text-xs text-muted-foreground">
                How much worse the tested predictions get when a column is shuffled. A bar near zero means the model barely
                uses it.
              </p>
              <Drivers result={result} />
            </div>
            <div className="flex flex-col gap-6">
              <MethodComparison result={result} />
              {result.confusion_matrix && <ConfusionMatrix result={result} />}
            </div>
          </div>

          <p className="text-xs text-muted-foreground" data-testid="prediction-data-note">
            Trained on {result.train_rows.toLocaleString()} rows, tested on {result.test_rows.toLocaleString()}.
            {result.rows_missing_target > 0 && ` ${result.rows_missing_target} rows had no ${result.target_column} and were left out.`}
            {result.sampled_from_rows && ` A random ${result.rows_used.toLocaleString()} of ${result.sampled_from_rows.toLocaleString()} rows were used.`}
            {result.features_skipped.length > 0 &&
              ` Not used: ${result.features_skipped.map((s) => `${s.column} (${s.reason})`).join("; ")}.`}
          </p>

          <div className="rounded-lg border border-border p-4">
            <h3 className="mb-1 text-sm font-semibold">Download predictions</h3>
            <p className="mb-3 text-xs text-muted-foreground">
              Every row with its predicted {result.target_column}
              {result.positive_class ? ` and the chance it is ${result.positive_class}` : ""}. To score new rows (for example
              current customers), upload them as a dataset with the same columns and choose it here.
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                className="btn-secondary btn-sm"
                data-testid="download-predictions"
                disabled={download.isPending}
                onClick={() => download.mutate(null)}
              >
                <Download className="h-3.5 w-3.5" /> This dataset
              </button>
              {otherDatasets.length > 0 && (
                <>
                  <select
                    className="input h-8 w-auto py-0 text-xs"
                    aria-label="Another dataset to predict for"
                    data-testid="predict-other-dataset"
                    value={applyTo}
                    onChange={(e) => setApplyTo(e.target.value)}
                  >
                    <option value="">Another dataset…</option>
                    {otherDatasets.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className="btn-secondary btn-sm"
                    data-testid="download-other-predictions"
                    disabled={!applyTo || download.isPending}
                    onClick={() => download.mutate(applyTo)}
                  >
                    <Download className="h-3.5 w-3.5" /> Predict for it
                  </button>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

function ScoreTiles({ result }: { result: PredictionResultOut }) {
  const m = result.metrics;
  const b = result.baseline_metrics;
  if (result.task === "regression") {
    return (
      <div className="grid gap-3 sm:grid-cols-3">
        <StatTile testId="prediction-mae" label="Average error" value={num(m.mae)} sub={`Baseline ${num(b.mae)}`} />
        <StatTile label="R² (variation explained)" value={m.r2 == null ? "—" : pct(Math.max(m.r2, 0))} sub="0% = no better than the average" />
        <StatTile label="Typical error (RMSE)" value={num(m.rmse)} sub={`Baseline ${num(b.rmse)}`} />
      </div>
    );
  }
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <StatTile testId="prediction-accuracy" label="Accuracy" value={pct(m.accuracy)} sub={`Baseline ${pct(b.accuracy)}`} />
      {result.positive_class ? (
        <>
          <StatTile label={`Finds (recall)`} value={pct(m.recall)} sub={`of the ${result.positive_class} rows`} />
          <StatTile label="Precision" value={pct(m.precision)} sub={`of flagged rows really ${result.positive_class}`} />
          <StatTile label="AUC" value={num(m.roc_auc)} sub="0.5 = guessing, 1 = perfect" />
        </>
      ) : (
        <StatTile label="F1 (average over classes)" value={num(m.f1)} sub={`Baseline ${num(b.f1)}`} />
      )}
    </div>
  );
}

function Drivers({ result }: { result: PredictionResultOut }) {
  const max = Math.max(...result.feature_importance.map((f) => f.importance ?? 0), 1e-9);
  return (
    <ul className="flex flex-col gap-3" data-testid="prediction-drivers">
      {result.feature_importance.map((f) => (
        <li key={f.column} data-testid="prediction-driver" className="text-sm">
          <div className="flex items-baseline justify-between gap-3">
            <span className="font-medium">{f.column}</span>
            <span className="font-mono text-xs text-muted-foreground">{num(f.importance)}</span>
          </div>
          <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-muted">
            <div className="h-full rounded-full bg-primary" style={{ width: `${Math.max(0, ((f.importance ?? 0) / max) * 100)}%` }} />
          </div>
          {f.effect && <div className="mt-1 text-xs text-muted-foreground">{f.effect}</div>}
        </li>
      ))}
    </ul>
  );
}

function MethodComparison({ result }: { result: PredictionResultOut }) {
  const cols: { key: keyof PredictionScores; label: string; show: (v: number | null | undefined) => string }[] =
    result.task === "regression"
      ? [
          { key: "mae", label: "Avg error", show: num },
          { key: "r2", label: "R²", show: num },
        ]
      : [
          { key: "accuracy", label: "Accuracy", show: pct },
          { key: "f1", label: "F1", show: num },
          ...(result.positive_class ? [{ key: "roc_auc" as const, label: "AUC", show: num }] : []),
        ];
  return (
    <div>
      <h3 className="mb-2 text-sm font-semibold">Methods tried, on the tested rows</h3>
      <table className="data-table text-sm" data-testid="prediction-comparison">
        <thead>
          <tr>
            <th>Method</th>
            {cols.map((c) => (
              <th key={c.key}>{c.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {result.comparison.map((row) => (
            <tr key={row.method}>
              <td>
                {row.label}
                {row.chosen && <span className="badge-success ml-2">used</span>}
              </td>
              {cols.map((c) => (
                <td key={c.key} className="tabular-nums">
                  {c.show(row[c.key])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ConfusionMatrix({ result }: { result: PredictionResultOut }) {
  const cm = result.confusion_matrix!;
  return (
    <div>
      <h3 className="mb-2 text-sm font-semibold">Right and wrong, on the tested rows</h3>
      <table className="data-table text-sm" data-testid="prediction-confusion">
        <thead>
          <tr>
            <th>Actual ↓ / Predicted →</th>
            {cm.labels.map((l) => (
              <th key={l}>{l}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {cm.matrix.map((row, i) => (
            <tr key={cm.labels[i]}>
              <td className="font-medium">{cm.labels[i]}</td>
              {row.map((v, j) => (
                <td key={j} className={`tabular-nums ${i === j ? "font-semibold text-success" : ""}`}>
                  {v}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
