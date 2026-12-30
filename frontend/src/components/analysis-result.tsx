"use client";

import { useQuery } from "@tanstack/react-query";

import { PlotlyChart } from "@/components/plotly-chart";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import type { ChartOut, ChartSettings, KpiResultOut, KpiSettings, SavedAnalysisOut } from "@/types/analytics";

type Result =
  | { kind: "kpi"; kpi: KpiResultOut; figure: ChartOut["figure"] | null }
  | { kind: "chart"; figure: ChartOut["figure"] };

/** Our own headings replace any title baked into a figure. */
function withoutTitle(figure: ChartOut["figure"]): ChartOut["figure"] {
  const layout = { ...((figure.layout as Record<string, unknown>) ?? {}) };
  delete layout.title;
  return { ...figure, layout };
}

async function run(organizationId: string, analysis: SavedAnalysisOut): Promise<Result> {
  const params = { organization_id: organizationId };
  const base = `/analytics/datasets/${analysis.dataset_id}`;
  if (analysis.kind === "kpi") {
    const s: KpiSettings = analysis.settings;
    const { data: kpi } = await apiClient.post<KpiResultOut>(`${base}/kpi`, s, { params });
    let figure: ChartOut["figure"] | null = null;
    if (s.groupby_column) {
      const { data } = await apiClient.post<ChartOut>(
        `${base}/chart`,
        { chart_type: "bar", x: s.groupby_column, y: s.metric_column, agg: "sum" },
        { params }
      );
      figure = withoutTitle(data.figure);
    }
    return { kind: "kpi", kpi, figure };
  }
  const s: ChartSettings = analysis.settings;
  const { data } = await apiClient.post<ChartOut>(`${base}/chart`, s, { params });
  return { kind: "chart", figure: withoutTitle(data.figure) };
}

/** Runs a saved analysis on its dataset's current data and shows the result. */
export function AnalysisResult({
  organizationId,
  analysis,
  height = 300,
}: {
  organizationId: string;
  analysis: SavedAnalysisOut;
  height?: number;
}) {
  const result = useQuery({
    queryKey: ["analysis-result", organizationId, analysis.id, analysis.dataset_id, analysis.settings],
    queryFn: () => run(organizationId, analysis),
    staleTime: 60_000,
  });

  if (result.isLoading) {
    return <div className="animate-pulse rounded-lg bg-muted/40" style={{ height: Math.min(height, 200) }} />;
  }
  if (result.isError) {
    return (
      <p className="rounded-md bg-danger/10 px-3 py-2 text-sm text-danger" role="alert" data-testid="analysis-result-error">
        Couldn&apos;t run this analysis: {extractErrorMessage(result.error)}
      </p>
    );
  }
  const data = result.data!;
  if (data.kind === "chart") return <PlotlyChart figure={data.figure} height={height} />;

  const { kpi } = data;
  const change = kpi.period_comparison;
  return (
    <div className="flex flex-col gap-3" data-testid="analysis-result-kpi">
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <Stat label="Total" value={kpi.total.toLocaleString()} />
        <Stat label="Mean" value={kpi.mean.toLocaleString(undefined, { maximumFractionDigits: 2 })} />
        {change && (
          <Stat
            label={`vs. ${change.previous_period}`}
            value={`${change.growth_rate_percent ?? "—"}%`}
            tone={change.trend === "decrease" ? "down" : change.trend === "increase" ? "up" : undefined}
          />
        )}
      </dl>
      {data.figure && <PlotlyChart figure={data.figure} height={Math.max(220, height - 90)} />}
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: "up" | "down" }) {
  return (
    <div className="rounded-lg border border-border bg-background/40 px-3 py-2">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className={`mt-0.5 text-lg font-semibold ${tone === "down" ? "text-danger" : tone === "up" ? "text-success" : ""}`}>
        {value}
      </dd>
    </div>
  );
}
