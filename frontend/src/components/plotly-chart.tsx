"use client";

import dynamic from "next/dynamic";

import { useTheme } from "@/lib/theme";

// Plotly reaches for `window` at import time, so it must never be pulled
// into the server bundle - ssr:false is required here, not optional.
const Plot = dynamic(() => import("react-plotly.js"), {
  ssr: false,
  loading: () => (
    <div className="flex h-full min-h-[200px] items-center justify-center gap-2 text-sm text-muted-foreground">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-primary/30 border-t-primary" />
      Loading chart…
    </div>
  ),
});

// Categorical slots from the dataviz reference palette, validated per theme
// (light on white, dark on the dark surface) - fixed order, never cycled.
export const SERIES = {
  light: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"],
  dark: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"],
};

// Plotly Express bakes its default colorway into each trace; map those
// colors, in order, onto our palette so server-built figures match the theme.
const PLOTLY_DEFAULTS = ["#636efa", "#ef553b", "#00cc96", "#ab63fa", "#ffa15a", "#19d3f3", "#ff6692", "#b6e880"];

function recolor(value: unknown, palette: string[]): unknown {
  if (typeof value === "string") {
    const i = PLOTLY_DEFAULTS.indexOf(value.toLowerCase());
    return i >= 0 ? palette[i] : value;
  }
  if (Array.isArray(value)) return value.map((v) => recolor(v, palette));
  return value;
}

// Count heatmaps run from the card surface to the first series color, so
// empty cells don't glare white on the dark theme. Diverging ones (zmid set,
// e.g. correlation) keep their own scale.
const HEAT = {
  light: [[0, "#f3f5fa"], [1, SERIES.light[0]]],
  dark: [[0, "#15151e"], [1, SERIES.dark[0]]],
};

function themeTrace(trace: Record<string, unknown>, index: number, palette: string[], theme: "light" | "dark") {
  const t = { ...trace };
  if (t.type === "heatmap") {
    if (t.zmid === undefined) t.colorscale = HEAT[theme];
    return t;
  }
  for (const key of ["marker", "line"] as const) {
    const part = t[key] as Record<string, unknown> | undefined;
    if (part && "color" in part) t[key] = { ...part, color: recolor(part.color, palette) };
  }
  // Traces with no color at all get their slot explicitly, so line and bar
  // charts built in the browser follow the same order.
  if (!(t.marker as Record<string, unknown> | undefined)?.color && !(t.line as Record<string, unknown> | undefined)?.color) {
    const color = palette[index % palette.length];
    t.marker = { ...((t.marker as object) ?? {}), color };
    if (t.type === "scatter" || t.mode) t.line = { width: 2, ...((t.line as object) ?? {}), color };
  }
  return t;
}

export function PlotlyChart({
  figure,
  height = 360,
}: {
  figure: { data: unknown[]; layout?: Record<string, unknown> };
  height?: number;
}) {
  const [theme] = useTheme();
  const dark = theme === "dark";
  const palette = SERIES[theme];
  const text = dark ? "#d4d4e0" : "#2a2a3a";
  const muted = dark ? "#9294a8" : "#626476";
  const grid = dark ? "rgba(255,255,255,0.07)" : "rgba(12,12,20,0.07)";
  const layout = figure.layout ?? {};

  const axis = (own: unknown) => ({
    gridcolor: grid,
    zerolinecolor: grid,
    linecolor: grid,
    tickfont: { color: muted, size: 11 },
    title: { font: { color: muted, size: 12 } },
    automargin: true,
    ...((own as Record<string, unknown>) ?? {}),
  });

  return (
    <Plot
      data={(figure.data as Record<string, unknown>[]).map((t, i) => themeTrace(t, i, palette, theme)) as never}
      layout={{
        autosize: true,
        margin: { t: 30, l: 50, r: 20, b: 50 },
        ...layout,
        paper_bgcolor: "rgba(0,0,0,0)",
        plot_bgcolor: "rgba(0,0,0,0)",
        font: { family: "var(--font-sans), ui-sans-serif, system-ui, sans-serif", color: text, size: 12 },
        colorway: palette,
        hoverlabel: { bgcolor: dark ? "#0e0e15" : "#ffffff", bordercolor: grid, font: { color: text } },
        legend: { orientation: "h", y: -0.2, font: { color: muted }, ...((layout.legend as object) ?? {}) },
        xaxis: axis(layout.xaxis),
        yaxis: axis(layout.yaxis),
      }}
      config={{ displayModeBar: false, responsive: true }}
      style={{ width: "100%", height: `${height}px` }}
      useResizeHandler
    />
  );
}
