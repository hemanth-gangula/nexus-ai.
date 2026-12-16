"use client";

import dynamic from "next/dynamic";

// Plotly reaches for `window` at import time, so it must never be pulled
// into the server bundle - ssr:false is required here, not optional.
const Plot = dynamic(() => import("react-plotly.js"), { ssr: false });

export function PlotlyChart({ figure }: { figure: { data: unknown[]; layout?: Record<string, unknown> } }) {
  return (
    <Plot
      data={figure.data as never}
      layout={{
        autosize: true,
        paper_bgcolor: "transparent",
        plot_bgcolor: "transparent",
        font: { color: "#e6e9ef" },
        margin: { t: 30, l: 50, r: 20, b: 50 },
        ...figure.layout,
      }}
      config={{ displayModeBar: false, responsive: true }}
      style={{ width: "100%", height: "360px" }}
      useResizeHandler
    />
  );
}
