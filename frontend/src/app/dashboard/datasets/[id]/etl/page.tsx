"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Plus, X } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { DatasetOut } from "@/types/dataset";
import type { ApplyResponseOut, PreviewResponseOut, TransformationHistoryOut, TransformationStep } from "@/types/etl";

type StepType =
  | "standardize_text"
  | "convert_type"
  | "fill_missing"
  | "filter_rows"
  | "drop_duplicate_rows"
  | "rename_columns"
  | "aggregate";

type Params = Record<string, unknown>;
type Step = { type: StepType; params: Params };
type Col = { name: string; type: string };

const STEPS: { type: StepType; label: string; hint: string }[] = [
  { type: "filter_rows", label: "Filter rows", hint: "Keep only the rows that match a condition." },
  { type: "fill_missing", label: "Fill missing values", hint: "Fill empty cells in a column." },
  { type: "standardize_text", label: "Tidy text", hint: "Trim spaces and make letter case consistent." },
  { type: "convert_type", label: "Change type", hint: "Treat a column as numbers, text, dates or yes/no." },
  { type: "rename_columns", label: "Rename column", hint: "Give a column a new name." },
  { type: "drop_duplicate_rows", label: "Remove duplicates", hint: "Remove rows that are exact copies of another row." },
  { type: "aggregate", label: "Group and summarise", hint: "One row per group, with a total, average or count." },
];
const LABEL = Object.fromEntries(STEPS.map((s) => [s.type, s.label])) as Record<StepType, string>;
const HINT = Object.fromEntries(STEPS.map((s) => [s.type, s.hint])) as Record<StepType, string>;

const OPERATORS = [
  { value: "eq", label: "is" },
  { value: "ne", label: "is not" },
  { value: "gt", label: "is greater than" },
  { value: "gte", label: "is at least" },
  { value: "lt", label: "is less than" },
  { value: "lte", label: "is at most" },
  { value: "contains", label: "contains" },
  { value: "is_null", label: "is empty" },
  { value: "not_null", label: "is not empty" },
];
const TARGET_TYPES = [
  { value: "float", label: "Decimal number" },
  { value: "integer", label: "Whole number" },
  { value: "string", label: "Text" },
  { value: "datetime", label: "Date" },
  { value: "boolean", label: "Yes / no" },
];
const FILL_STRATEGIES = [
  { value: "mean", label: "the average" },
  { value: "median", label: "the median" },
  { value: "mode", label: "the most common value" },
  { value: "constant", label: "a fixed value" },
];
const AGG_FUNCS = [
  { value: "sum", label: "Total" },
  { value: "mean", label: "Average" },
  { value: "count", label: "Count" },
  { value: "min", label: "Smallest" },
  { value: "max", label: "Largest" },
];
const CASES = [
  { value: "lower", label: "lower case" },
  { value: "upper", label: "UPPER CASE" },
  { value: "title", label: "Title Case" },
];

const isNumeric = (c: Col | undefined) => c?.type === "integer" || c?.type === "float";

function defaultParams(type: StepType): Params {
  switch (type) {
    case "standardize_text":
      return { column: "", case: "lower", strip: true };
    case "convert_type":
      return { column: "", target_type: "float" };
    case "fill_missing":
      return { column: "", strategy: "mean", constant_value: "" };
    case "filter_rows":
      return { column: "", operator: "eq", value: "" };
    case "rename_columns":
      return { mapping: {} };
    case "aggregate":
      return { groupby_columns: [], agg_column: "", agg_func: "sum" };
    default:
      return {};
  }
}

const str = (v: unknown) => (typeof v === "string" ? v : "");
const renamePair = (p: Params): [string, string] => {
  const entry = Object.entries((p.mapping as Record<string, string>) ?? {})[0];
  return entry ? [entry[0], entry[1]] : ["", ""];
};

/** What's missing or wrong in a step, given the columns it will see. */
function stepProblem(step: Step, cols: Col[]): string | null {
  const p = step.params;
  const has = (name: string) => cols.some((c) => c.name === name);
  const col = cols.find((c) => c.name === p.column);
  switch (step.type) {
    case "standardize_text":
    case "convert_type":
      return p.column ? (has(str(p.column)) ? null : `There's no column '${p.column}' at this step.`) : "Choose a column.";
    case "filter_rows":
      if (!p.column) return "Choose a column.";
      if (!has(str(p.column))) return `There's no column '${p.column}' at this step.`;
      if (p.operator !== "is_null" && p.operator !== "not_null" && !str(p.value).trim()) return "Enter a value.";
      return null;
    case "fill_missing":
      if (!p.column) return "Choose a column.";
      if (!col) return `There's no column '${p.column}' at this step.`;
      if ((p.strategy === "mean" || p.strategy === "median") && !isNumeric(col))
        return "The average and median need a number column.";
      if (p.strategy === "constant" && !str(p.constant_value)) return "Enter the value to fill with.";
      return null;
    case "rename_columns": {
      const [from, to] = renamePair(p);
      if (!from) return "Choose a column.";
      if (!has(from)) return `There's no column '${from}' at this step.`;
      if (!to.trim()) return "Enter the new name.";
      if (to.trim() !== from && has(to.trim())) return `Another column is already called '${to.trim()}'.`;
      return null;
    }
    case "aggregate": {
      const groups = (p.groupby_columns as string[]) ?? [];
      if (groups.length === 0) return "Choose at least one column to group by.";
      if (!p.agg_column) return "Choose the column to summarise.";
      const agg = cols.find((c) => c.name === p.agg_column);
      if (p.agg_func !== "count" && !isNumeric(agg)) return "Total, average, smallest and largest need a number column.";
      return null;
    }
    default:
      return null;
  }
}

/** The columns (and their types) after a step, so later steps offer the right ones. */
function columnsAfter(step: Step, cols: Col[]): Col[] {
  const p = step.params;
  switch (step.type) {
    case "rename_columns": {
      const [from, to] = renamePair(p);
      return from && to.trim() ? cols.map((c) => (c.name === from ? { ...c, name: to.trim() } : c)) : cols;
    }
    case "convert_type":
      return cols.map((c) => (c.name === p.column ? { ...c, type: str(p.target_type) } : c));
    case "aggregate": {
      const groups = (p.groupby_columns as string[]) ?? [];
      if (!groups.length || !p.agg_column) return cols;
      return [
        ...cols.filter((c) => groups.includes(c.name)),
        { name: `${p.agg_column}_${p.agg_func}`, type: p.agg_func === "count" ? "integer" : "float" },
      ];
    }
    default:
      return cols;
  }
}

/** The step as the API expects it: a fixed fill value for a number column is sent as a number. */
function toRequest(step: Step, cols: Col[]): TransformationStep {
  const p = { ...step.params };
  if (step.type === "fill_missing") {
    if (p.strategy !== "constant") delete p.constant_value;
    else if (isNumeric(cols.find((c) => c.name === p.column)) && Number.isFinite(Number(p.constant_value)))
      p.constant_value = Number(p.constant_value);
  }
  if (step.type === "filter_rows" && (p.operator === "is_null" || p.operator === "not_null")) delete p.value;
  if (step.type === "rename_columns") {
    const [from, to] = renamePair(p);
    p.mapping = { [from]: to.trim() };
  }
  return { type: step.type, params: p };
}

export default function DatasetEtlPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const canApply = roleAtLeast(useActiveMembership()?.role, "analyst");
  const queryClient = useQueryClient();

  const [steps, setSteps] = useState<Step[]>([]);
  const [preview, setPreview] = useState<PreviewResponseOut | null>(null);
  const [newName, setNewName] = useState("");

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

  const historyQuery = useQuery({
    queryKey: ["etl-history", organizationId, params.id],
    queryFn: async () => {
      const { data } = await apiClient.get<TransformationHistoryOut[]>(`/etl/datasets/${params.id}/history`, {
        params: { organization_id: organizationId },
      });
      return data;
    },
    enabled: !!organizationId && !!params.id,
  });

  // The columns each step sees, after the steps before it.
  const startColumns: Col[] = (datasetQuery.data?.columns ?? []).map((c) => ({ name: c.name, type: c.inferred_type }));
  const columnsBefore: Col[][] = [];
  let running = startColumns;
  for (const step of steps) {
    columnsBefore.push(running);
    running = columnsAfter(step, running);
  }
  const problems = steps.map((s, i) => stepProblem(s, columnsBefore[i]));
  const ready = steps.length > 0 && problems.every((p) => p === null);
  const requestSteps = () => steps.map((s, i) => toRequest(s, columnsBefore[i]));

  const previewMutation = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<PreviewResponseOut>(
        `/etl/datasets/${params.id}/preview`,
        { steps: requestSteps() },
        { params: { organization_id: organizationId } }
      );
      return data;
    },
    onSuccess: setPreview,
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const applyMutation = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<ApplyResponseOut>(
        `/etl/datasets/${params.id}/apply`,
        { steps: requestSteps(), new_dataset_name: newName.trim() || null },
        { params: { organization_id: organizationId } }
      );
      return data;
    },
    onSuccess: (data) => {
      toast.success(`Created ${data.dataset.name} with ${data.dataset.row_count} rows`);
      queryClient.invalidateQueries({ queryKey: ["datasets", organizationId] });
      queryClient.invalidateQueries({ queryKey: ["etl-history", organizationId, params.id] });
      router.push("/dashboard/datasets");
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  function changeSteps(update: (prev: Step[]) => Step[]) {
    setSteps(update);
    setPreview(null); // a preview of different steps would mislead
  }
  const addStep = (type: StepType) => changeSteps((prev) => [...prev, { type, params: defaultParams(type) }]);
  const setParams = (index: number, patch: Params) =>
    changeSteps((prev) => prev.map((s, i) => (i === index ? { ...s, params: { ...s.params, ...patch } } : s)));
  const removeStep = (index: number) => changeSteps((prev) => prev.filter((_, i) => i !== index));
  const moveStep = (index: number, by: -1 | 1) =>
    changeSteps((prev) => {
      const next = [...prev];
      [next[index], next[index + by]] = [next[index + by], next[index]];
      return next;
    });

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="mb-1 text-xl font-semibold">Clean &amp; Transform</h1>
        <p className="text-sm text-muted-foreground">
          Add steps, preview the result, then apply. Applying creates a new dataset; the original is never changed.
        </p>
      </div>

      <div className="card-pad flex flex-wrap gap-2" data-testid="step-type-picker">
        {STEPS.map((s) => (
          <button
            key={s.type}
            type="button"
            onClick={() => addStep(s.type)}
            data-testid={`add-step-${s.type}`}
            className="btn-secondary btn-sm rounded-full"
          >
            <Plus className="h-3.5 w-3.5" /> {s.label}
          </button>
        ))}
      </div>

      {steps.length === 0 ? (
        <p className="text-sm text-muted-foreground">No steps yet. Pick one above.</p>
      ) : (
        <ol className="flex flex-col gap-2" data-testid="step-list">
          {steps.map((step, index) => (
            <li
              key={index}
              data-testid={`step-${index}`}
              className="rounded-lg border border-border bg-card p-3 text-sm shadow-card"
            >
              <div className="mb-2 flex items-center gap-2">
                <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-muted text-[11px] font-medium">
                  {index + 1}
                </span>
                <span className="font-medium">{LABEL[step.type]}</span>
                <span className="hidden text-xs text-muted-foreground sm:inline">{HINT[step.type]}</span>
                <div className="ml-auto flex items-center gap-1">
                  <IconButton label="Move up" disabled={index === 0} onClick={() => moveStep(index, -1)}>
                    <ArrowUp className="h-3.5 w-3.5" />
                  </IconButton>
                  <IconButton label="Move down" disabled={index === steps.length - 1} onClick={() => moveStep(index, 1)}>
                    <ArrowDown className="h-3.5 w-3.5" />
                  </IconButton>
                  <IconButton label="Remove step" testId={`remove-step-${index}`} onClick={() => removeStep(index)}>
                    <X className="h-3.5 w-3.5" />
                  </IconButton>
                </div>
              </div>
              <StepEditor step={step} columns={columnsBefore[index]} onChange={(patch) => setParams(index, patch)} />
              {problems[index] && (
                <p className="mt-2 text-xs text-warning" data-testid="step-problem">
                  {problems[index]}
                </p>
              )}
            </li>
          ))}
        </ol>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <button
          onClick={() => previewMutation.mutate()}
          data-testid="preview-button"
          disabled={!ready || previewMutation.isPending}
          className="btn-secondary"
        >
          {previewMutation.isPending ? "Previewing…" : "Preview"}
        </button>
        {canApply ? (
          <>
            <input
              className="input w-56"
              aria-label="New dataset name"
              placeholder="New dataset name (optional)"
              maxLength={255}
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              data-testid="etl-new-name"
            />
            <button
              onClick={() => applyMutation.mutate()}
              data-testid="apply-button"
              disabled={!ready || applyMutation.isPending}
              className="btn-primary"
            >
              {applyMutation.isPending ? "Applying…" : "Apply (creates a new dataset)"}
            </button>
          </>
        ) : (
          <span className="text-xs text-muted-foreground">Applying needs analyst access.</span>
        )}
      </div>

      {preview && (
        <div data-testid="preview-result" className="card-pad text-sm">
          <p className="mb-2 font-medium">
            {preview.row_count_before.toLocaleString()} → {preview.row_count_after.toLocaleString()} rows
          </p>
          <ul className="mb-3 list-inside list-disc text-xs text-muted-foreground">
            {preview.step_summaries.map((s, i) => (
              <li key={i}>{s}</li>
            ))}
          </ul>
          {preview.rows.length > 0 && (
            <div className="overflow-x-auto rounded-md border border-border">
              <table className="w-full text-xs" data-testid="preview-table">
                <thead className="bg-muted/50 text-left">
                  <tr>
                    {preview.columns.map((c) => (
                      <th key={c} className="whitespace-nowrap px-3 py-2 font-medium">
                        {c}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {preview.rows.map((row, i) => (
                    <tr key={i} className="border-t border-border">
                      {preview.columns.map((c) => (
                        <td key={c} className="whitespace-nowrap px-3 py-1.5 tabular-nums">
                          {formatCell(row[c])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {preview.row_count_after > preview.rows.length && (
            <p className="mt-2 text-xs text-muted-foreground">Showing the first {preview.rows.length} rows.</p>
          )}
        </div>
      )}

      {historyQuery.data && historyQuery.data.length > 0 && (
        <div>
          <h2 className="eyebrow-plain mb-3 text-foreground/70">Transformation history</h2>
          <ul className="flex flex-col gap-1 text-xs text-muted-foreground" data-testid="etl-history-list">
            {historyQuery.data.map((h) => (
              <li key={h.id}>
                {h.row_count_before} → {h.row_count_after} rows: {h.step_summaries.join("; ")}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function formatCell(value: unknown) {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "number") return value.toLocaleString(undefined, { maximumFractionDigits: 4 });
  return String(value);
}

function IconButton({
  label,
  onClick,
  disabled,
  testId,
  children,
}: {
  label: string;
  onClick: () => void;
  disabled?: boolean;
  testId?: string;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={onClick}
      disabled={disabled}
      data-testid={testId}
      className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-30"
    >
      {children}
    </button>
  );
}

function Pick({
  label,
  value,
  onChange,
  options,
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
  placeholder?: string;
}) {
  return (
    <select className="input h-9 w-auto py-0" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      {placeholder !== undefined && <option value="">{placeholder}</option>}
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

const Word = ({ children }: { children: React.ReactNode }) => <span className="text-muted-foreground">{children}</span>;

function StepEditor({ step, columns, onChange }: { step: Step; columns: Col[]; onChange: (patch: Params) => void }) {
  const p = step.params;
  const colOptions = (filter?: (c: Col) => boolean) =>
    columns.filter((c) => !filter || filter(c)).map((c) => ({ value: c.name, label: c.name }));
  const column = (
    <Pick label="Column" value={str(p.column)} onChange={(v) => onChange({ column: v })} options={colOptions()} placeholder="column…" />
  );
  const row = (children: React.ReactNode) => <div className="flex flex-wrap items-center gap-2">{children}</div>;

  switch (step.type) {
    case "filter_rows": {
      const needsValue = p.operator !== "is_null" && p.operator !== "not_null";
      return row(
        <>
          <Word>Keep rows where</Word>
          {column}
          <Pick label="Condition" value={str(p.operator)} onChange={(v) => onChange({ operator: v })} options={OPERATORS} />
          {needsValue && (
            <input
              className="input h-9 w-40"
              aria-label="Value"
              placeholder="value"
              value={str(p.value)}
              onChange={(e) => onChange({ value: e.target.value })}
            />
          )}
        </>
      );
    }
    case "fill_missing":
      return row(
        <>
          <Word>Fill empty cells in</Word>
          {column}
          <Word>with</Word>
          <Pick label="Fill with" value={str(p.strategy)} onChange={(v) => onChange({ strategy: v })} options={FILL_STRATEGIES} />
          {p.strategy === "constant" && (
            <input
              className="input h-9 w-36"
              aria-label="Fill value"
              placeholder="value"
              value={str(p.constant_value)}
              onChange={(e) => onChange({ constant_value: e.target.value })}
            />
          )}
        </>
      );
    case "standardize_text":
      return row(
        <>
          <Word>Make</Word>
          {column}
          <Pick label="Letter case" value={str(p.case)} onChange={(v) => onChange({ case: v })} options={CASES} />
          <label className="flex items-center gap-1.5 text-muted-foreground">
            <input type="checkbox" checked={p.strip !== false} onChange={(e) => onChange({ strip: e.target.checked })} />
            trim spaces
          </label>
        </>
      );
    case "convert_type":
      return row(
        <>
          <Word>Treat</Word>
          {column}
          <Word>as</Word>
          <Pick label="Type" value={str(p.target_type)} onChange={(v) => onChange({ target_type: v })} options={TARGET_TYPES} />
          <span className="text-xs text-muted-foreground">Values that can&apos;t be converted become empty.</span>
        </>
      );
    case "rename_columns": {
      const [from, to] = renamePair(p);
      return row(
        <>
          <Word>Rename</Word>
          <Pick
            label="Column"
            value={from}
            onChange={(v) => onChange({ mapping: v ? { [v]: to } : {} })}
            options={colOptions()}
            placeholder="column…"
          />
          <Word>to</Word>
          <input
            className="input h-9 w-44"
            aria-label="New name"
            placeholder="new name"
            maxLength={255}
            value={to}
            disabled={!from}
            onChange={(e) => onChange({ mapping: { [from]: e.target.value } })}
          />
        </>
      );
    }
    case "aggregate": {
      const groups = (p.groupby_columns as string[]) ?? [];
      const toggle = (name: string) =>
        onChange({
          groupby_columns: groups.includes(name) ? groups.filter((g) => g !== name) : [...groups, name],
          ...(p.agg_column === name ? { agg_column: "" } : {}),
        });
      return (
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <Word>Group by</Word>
            {columns.map((c) => (
              <button
                key={c.name}
                type="button"
                aria-pressed={groups.includes(c.name)}
                onClick={() => toggle(c.name)}
                className={`rounded-full border px-2.5 py-0.5 text-xs transition-colors ${
                  groups.includes(c.name)
                    ? "border-primary/50 bg-primary/15 text-foreground"
                    : "border-border text-muted-foreground hover:text-foreground"
                }`}
              >
                {c.name}
              </button>
            ))}
          </div>
          {row(
            <>
              <Word>and show the</Word>
              <Pick label="Summary" value={str(p.agg_func)} onChange={(v) => onChange({ agg_func: v })} options={AGG_FUNCS} />
              <Word>of</Word>
              <Pick
                label="Column to summarise"
                value={str(p.agg_column)}
                onChange={(v) => onChange({ agg_column: v })}
                options={colOptions((c) => !groups.includes(c.name))}
                placeholder="column…"
              />
            </>
          )}
        </div>
      );
    }
    default:
      return <p className="text-xs text-muted-foreground">{HINT[step.type]}</p>;
  }
}
