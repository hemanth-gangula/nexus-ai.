"use client";

import { useMutation } from "@tanstack/react-query";
import { BarChart3 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { PlotlyChart } from "@/components/plotly-chart";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import type { ChartOut, ChartSettings } from "@/types/analytics";
import type { ColumnOut } from "@/types/dataset";

type ChartType = "bar" | "line" | "pie" | "histogram" | "scatter" | "box" | "heatmap" | "correlation_heatmap";
type Agg = "sum" | "mean" | "count" | "min" | "max";

const TYPES: { type: ChartType; label: string; hint: string }[] = [
  { type: "bar", label: "Bar", hint: "Compare a total or average across groups." },
  { type: "line", label: "Line", hint: "See how a value changes over dates or steps." },
  { type: "pie", label: "Pie", hint: "Each group's share of the whole." },
  { type: "histogram", label: "Histogram", hint: "How the values of one column are spread." },
  { type: "scatter", label: "Scatter", hint: "Whether two number columns move together." },
  { type: "box", label: "Box", hint: "Median, range and outliers, optionally per group." },
  { type: "heatmap", label: "Heatmap", hint: "How many rows fall in each pair of values." },
  { type: "correlation_heatmap", label: "Correlation", hint: "How every pair of number columns moves together." },
];

const AGGS: { value: Agg; label: string }[] = [
  { value: "sum", label: "Total" },
  { value: "mean", label: "Average" },
  { value: "count", label: "Count of rows" },
  { value: "min", label: "Smallest" },
  { value: "max", label: "Largest" },
];
const AGG_WORD: Record<Agg, string> = { sum: "Total", mean: "Average", count: "Rows", min: "Smallest", max: "Largest" };

const isNumber = (c: ColumnOut) => c.inferred_type === "integer" || c.inferred_type === "float";
const SUMMARISED: ChartType[] = ["bar", "line", "pie"];

type Fields = { x: string; y: string; color: string; agg: Agg; nbins: number };

function problem(type: ChartType, f: Fields, columns: ColumnOut[]): string | null {
  const numeric = new Set(columns.filter(isNumber).map((c) => c.name));
  if (type === "correlation_heatmap") return numeric.size < 2 ? "This needs at least two number columns." : null;
  if (SUMMARISED.includes(type)) {
    if (!f.x) return "Choose the column to group by.";
    if (f.agg !== "count" && !f.y) return "Choose the number column to summarise.";
    if (f.agg !== "count" && f.y === f.x) return "Choose different columns for the groups and the values.";
    return null;
  }
  if (type === "histogram") return f.x ? null : "Choose a column.";
  if (type === "scatter") {
    if (!f.x || !f.y) return "Choose two number columns.";
    return numeric.has(f.x) && numeric.has(f.y) ? null : "Both columns need to be numbers.";
  }
  if (type === "box") return f.y ? null : "Choose the number column.";
  if (type === "heatmap") {
    if (!f.x || !f.y) return "Choose two columns.";
    return f.x === f.y ? "Choose two different columns." : null;
  }
  return null;
}

function titleFor(type: ChartType, f: Fields): string {
  const split = f.color ? `, split by ${f.color}` : "";
  const value = f.agg === "count" ? "Rows" : `${AGG_WORD[f.agg]} ${f.y}`;
  switch (type) {
    case "bar":
      return `${value} by ${f.x}${split}`;
    case "line":
      return `${value} over ${f.x}${split}`;
    case "pie":
      return `Share of ${value.toLowerCase()} by ${f.x}`;
    case "histogram":
      return `Distribution of ${f.x}${split}`;
    case "scatter":
      return `${f.y} vs ${f.x}${split}`;
    case "box":
      return `Spread of ${f.y}${f.x ? ` by ${f.x}` : ""}`;
    case "heatmap":
      return `Rows by ${f.x} and ${f.y}`;
    default:
      return "How number columns move together (correlation)";
  }
}

export const CHART_TYPE_LABEL: Record<string, string> = Object.fromEntries(TYPES.map((t) => [t.type, t.label]));

function fieldsFrom(settings: ChartSettings): Fields {
  return {
    x: settings.x ?? "",
    y: settings.y ?? "",
    color: settings.color ?? "",
    agg: (settings.agg as Agg | null | undefined) ?? "sum",
    nbins: settings.nbins ?? 20,
  };
}

/** The heading a saved chart's settings would get: "Total revenue by region". */
export function describeChart(settings: ChartSettings): string {
  return titleFor(settings.chart_type as ChartType, fieldsFrom(settings));
}

/** What the API is sent: only the fields this chart type uses. */
function requestFor(type: ChartType, f: Fields): ChartSettings {
  switch (type) {
    case "bar":
    case "line":
      return { chart_type: type, x: f.x, y: f.agg === "count" ? null : f.y, color: f.color || null, agg: f.agg };
    case "pie":
      return { chart_type: type, x: f.x, y: f.agg === "count" ? null : f.y, agg: f.agg };
    case "histogram":
      return { chart_type: type, x: f.x, color: f.color || null, nbins: f.nbins };
    case "scatter":
      return { chart_type: type, x: f.x, y: f.y, color: f.color || null };
    case "box":
      return { chart_type: type, x: f.x || null, y: f.y };
    case "heatmap":
      return { chart_type: type, x: f.x, y: f.y };
    default:
      return { chart_type: type };
  }
}

/** Columns a chart type starts with when switched to, keeping earlier choices that still fit. */
function startingColumns(type: ChartType, prev: Fields, columns: ColumnOut[]): Partial<Fields> {
  const numbers = columns.filter(isNumber).map((c) => c.name);
  const dates = columns.filter((c) => c.inferred_type === "datetime").map((c) => c.name);
  // Categories first (region, product), dates after them.
  const groups = [
    ...columns.filter((c) => !isNumber(c) && c.inferred_type !== "datetime").map((c) => c.name),
    ...dates,
  ];
  const isNum = (name: string) => numbers.includes(name);
  const group = (keep: string, not = "") =>
    keep && !isNum(keep) && keep !== not ? keep : groups.find((g) => g !== not) ?? "";
  const number = (keep: string, not = "") =>
    keep && isNum(keep) && keep !== not ? keep : numbers.find((n) => n !== not) ?? "";

  switch (type) {
    case "bar":
    case "pie": {
      const x = dates.includes(prev.x) || !prev.x || isNum(prev.x) ? group("", "") : prev.x;
      return { x, y: number(prev.y, x) };
    }
    case "line": {
      const x = dates[0] ?? group(prev.x);
      return { x, y: number(prev.y, x) };
    }
    case "histogram":
      return { x: number(prev.y) || prev.x };
    case "scatter": {
      const x = number(prev.x);
      return { x, y: number(prev.y, x), color: prev.color === x ? "" : prev.color };
    }
    case "box":
      return { y: number(prev.y), x: prev.x && !isNum(prev.x) && !dates.includes(prev.x) ? prev.x : "" };
    case "heatmap": {
      const x = group(prev.x);
      return { x, y: group(prev.y, x) };
    }
    default:
      return {};
  }
}

export function ChartBuilder({
  datasetId,
  organizationId,
  columns,
  opened,
  renderSave,
}: {
  datasetId: string;
  organizationId: string;
  columns: ColumnOut[];
  /** A saved chart to show: its settings are put in the form and drawn. A new key draws again. */
  opened?: { key: string; settings: ChartSettings } | null;
  /** Shown beside the drawn chart's heading, given what it was drawn with. */
  renderSave?: (settings: ChartSettings, title: string) => React.ReactNode;
}) {
  const numeric = columns.filter(isNumber);
  const groups = columns.filter((c) => !isNumber(c));
  const [type, setType] = useState<ChartType>("bar");
  const [fields, setFields] = useState<Fields>(() => {
    const blank: Fields = { x: "", y: "", color: "", agg: "sum", nbins: 20 };
    return { ...blank, ...startingColumns("bar", blank, columns) };
  });
  const [drawn, setDrawn] = useState<{ title: string; figure: ChartOut["figure"]; settings: ChartSettings } | null>(null);
  const sectionRef = useRef<HTMLElement>(null);

  const set = (patch: Partial<Fields>) => setFields((prev) => ({ ...prev, ...patch }));
  const pickType = (next: ChartType) => {
    setType(next);
    // Sensible starting columns for the new type, keeping choices that still fit.
    setFields((prev) => ({ ...prev, ...startingColumns(next, prev, columns) }));
  };

  const issue = problem(type, fields, columns);

  const draw = useMutation({
    mutationFn: async ({ type: t, fields: f }: { type: ChartType; fields: Fields }) => {
      const settings = requestFor(t, f);
      const { data } = await apiClient.post<ChartOut>(`/analytics/datasets/${datasetId}/chart`, settings, {
        params: { organization_id: organizationId },
      });
      return { title: titleFor(t, f), figure: data.figure, settings };
    },
    onSuccess: (result) => {
      // Our own heading replaces any title baked into the figure.
      const layout = { ...((result.figure.layout as Record<string, unknown>) ?? {}) };
      delete layout.title;
      setDrawn({ title: result.title, figure: { ...result.figure, layout }, settings: result.settings });
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  // Opening a saved chart: fill the form with its settings and draw it.
  const { mutate: drawChart } = draw;
  useEffect(() => {
    if (!opened) return;
    const t = (TYPES.some((x) => x.type === opened.settings.chart_type) ? opened.settings.chart_type : "bar") as ChartType;
    const f = fieldsFrom(opened.settings);
    setType(t);
    setFields(f);
    drawChart({ type: t, fields: f });
    sectionRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [opened, drawChart]);

  const select = (label: string, value: string, onChange: (v: string) => void, options: ColumnOut[], none?: string) => (
    <label className="flex flex-col gap-1.5 text-sm">
      <span className="label">{label}</span>
      <select className="input" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
        {none !== undefined ? <option value="">{none}</option> : !value && <option value="">Select…</option>}
        {options.map((c) => (
          <option key={c.name} value={c.name}>
            {c.name}
          </option>
        ))}
      </select>
    </label>
  );
  const splitBy = select("Split by (optional)", fields.color, (v) => set({ color: v }), groups.filter((c) => c.name !== fields.x), "None");
  const summary = (
    <>
      <label className="flex flex-col gap-1.5 text-sm">
        <span className="label">Show</span>
        <select className="input" aria-label="Show" value={fields.agg} onChange={(e) => set({ agg: e.target.value as Agg })}>
          {AGGS.map((a) => (
            <option key={a.value} value={a.value}>
              {a.label}
            </option>
          ))}
        </select>
      </label>
      {fields.agg !== "count" && select("Of (number column)", fields.y, (v) => set({ y: v }), numeric)}
    </>
  );

  return (
    <section ref={sectionRef} className="card-pad flex scroll-mt-4 flex-col gap-4" data-testid="chart-builder">
      <div>
        <h2 className="font-medium">Chart builder</h2>
        <p className="text-xs text-muted-foreground">{TYPES.find((t) => t.type === type)?.hint}</p>
      </div>

      <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Chart type">
        {TYPES.map((t) => (
          <button
            key={t.type}
            type="button"
            role="radio"
            aria-checked={type === t.type}
            data-testid={`chart-type-${t.type}`}
            onClick={() => pickType(t.type)}
            className={`rounded-full border px-3 py-1 text-xs transition-colors ${
              type === t.type
                ? "border-primary/50 bg-primary/15 text-foreground"
                : "border-border text-muted-foreground hover:text-foreground"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (!issue) draw.mutate({ type, fields });
        }}
      >
        {type === "bar" && (
          <>
            {select("Group by", fields.x, (v) => set({ x: v }), columns)}
            {summary}
            {splitBy}
          </>
        )}
        {type === "line" && (
          <>
            {select("Along (dates or steps)", fields.x, (v) => set({ x: v }), columns)}
            {summary}
            {splitBy}
          </>
        )}
        {type === "pie" && (
          <>
            {select("Slices", fields.x, (v) => set({ x: v }), columns)}
            {summary}
          </>
        )}
        {type === "histogram" && (
          <>
            {select("Column", fields.x, (v) => set({ x: v }), columns)}
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="label">Bars: {fields.nbins}</span>
              <input
                type="range"
                min={5}
                max={100}
                step={5}
                aria-label="Number of bars"
                value={fields.nbins}
                onChange={(e) => set({ nbins: Number(e.target.value) })}
                className="h-10 w-36 accent-primary"
              />
            </label>
            {splitBy}
          </>
        )}
        {type === "scatter" && (
          <>
            {select("Across (number)", fields.x, (v) => set({ x: v }), numeric)}
            {select("Up (number)", fields.y, (v) => set({ y: v }), numeric)}
            {splitBy}
          </>
        )}
        {type === "box" && (
          <>
            {select("Values (number)", fields.y, (v) => set({ y: v }), numeric)}
            {select("Grouped by (optional)", fields.x, (v) => set({ x: v }), groups, "None")}
          </>
        )}
        {type === "heatmap" && (
          <>
            {select("Across", fields.x, (v) => set({ x: v }), columns)}
            {select("Down", fields.y, (v) => set({ y: v }), columns)}
          </>
        )}
        <button type="submit" className="btn-primary" disabled={!!issue || draw.isPending} data-testid="chart-draw">
          <BarChart3 className="h-4 w-4" /> {draw.isPending ? "Drawing…" : "Draw chart"}
        </button>
      </form>
      {issue && (
        <p className="-mt-2 text-xs text-warning" data-testid="chart-problem">
          {issue}
        </p>
      )}

      {drawn && (
        <div data-testid="chart-builder-result" className="border-t border-border pt-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-medium" data-testid="chart-title">
              {drawn.title}
            </h3>
            {renderSave?.(drawn.settings, drawn.title)}
          </div>
          <PlotlyChart figure={drawn.figure} height={380} />
        </div>
      )}
    </section>
  );
}
