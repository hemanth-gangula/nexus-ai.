"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { ChartBuilder } from "@/components/chart-builder";
import { PlotlyChart } from "@/components/plotly-chart";
import { SaveAnalysisButton, SavedAnalyses, describeKpi, useSavedAnalyses } from "@/components/saved-analyses";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { ChartOut, ChartSettings, KpiResultOut, KpiSettings, SavedAnalysisOut } from "@/types/analytics";
import type { DatasetOut } from "@/types/dataset";

export default function DatasetAnalyticsPage() {
  // useSearchParams needs a Suspense boundary in the App Router.
  return (
    <Suspense>
      <AnalyticsPage />
    </Suspense>
  );
}

function AnalyticsPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const membership = useActiveMembership();
  const canSave = roleAtLeast(membership?.role, "analyst");

  const [metricColumn, setMetricColumn] = useState("");
  const [groupbyColumn, setGroupbyColumn] = useState("");
  const [dateColumn, setDateColumn] = useState("");
  // The result with the settings it was computed from (the form may have changed since).
  const [kpi, setKpi] = useState<{ settings: KpiSettings; result: KpiResultOut } | null>(null);
  const [chartFigure, setChartFigure] = useState<ChartOut["figure"] | null>(null);
  // The saved analysis on show, and what it's called, for the "Saved as" note.
  const [openAnalysis, setOpenAnalysis] = useState<{ id: string; name: string; kind: "kpi" | "chart" } | null>(null);
  const [openedChart, setOpenedChart] = useState<{ key: string; settings: ChartSettings } | null>(null);
  // The settings of the open (or just saved) chart, to tell whether the drawn chart is still it.
  const [openChartSettings, setOpenChartSettings] = useState<ChartSettings | null>(null);
  const kpiFormRef = useRef<HTMLFormElement>(null);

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
  const saved = useSavedAnalyses(params.id, organizationId);

  const kpiMutation = useMutation({
    mutationFn: async (settings: KpiSettings) => {
      const { data } = await apiClient.post<KpiResultOut>(`/analytics/datasets/${params.id}/kpi`, settings, {
        params: { organization_id: organizationId },
      });
      let figure: ChartOut["figure"] | null = null;
      if (settings.groupby_column) {
        try {
          const { data: chart } = await apiClient.post<ChartOut>(
            `/analytics/datasets/${params.id}/chart`,
            { chart_type: "bar", x: settings.groupby_column, y: settings.metric_column, agg: "sum" },
            { params: { organization_id: organizationId } }
          );
          figure = chart.figure;
        } catch (error) {
          toast.error(extractErrorMessage(error));
        }
      }
      return { settings, result: data, figure };
    },
    onSuccess: ({ settings, result, figure }) => {
      setKpi({ settings, result });
      setChartFigure(figure);
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  /** Puts ?analysis=<id> in the address, so it can be bookmarked or shared. */
  const showInAddress = useCallback(
    (id: string | null) => router.replace(id ? `${pathname}?analysis=${id}` : pathname, { scroll: false }),
    [router, pathname]
  );

  const { mutate: computeKpi } = kpiMutation;
  const open = useCallback(
    (analysis: SavedAnalysisOut) => {
      setOpenAnalysis({ id: analysis.id, name: analysis.name, kind: analysis.kind });
      showInAddress(analysis.id);
      if (analysis.kind === "kpi") {
        const s = analysis.settings;
        setMetricColumn(s.metric_column);
        setGroupbyColumn(s.groupby_column ?? "");
        setDateColumn(s.date_column ?? "");
        computeKpi({ metric_column: s.metric_column, groupby_column: s.groupby_column ?? null, date_column: s.date_column ?? null });
        kpiFormRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
      } else {
        // A new key each time, so "Run again" draws again.
        setOpenedChart({ key: `${analysis.id}-${Date.now()}`, settings: analysis.settings });
        setOpenChartSettings(analysis.settings);
      }
    },
    [computeKpi, showInAddress]
  );

  // A link with ?analysis=<id>: open it once the list has loaded. Only on
  // arrival: after that the page sets the address itself, and reading it again
  // while a change is on its way would reopen the previous analysis.
  const linked = useRef(searchParams.get("analysis"));
  const linkHandled = useRef(false);
  useEffect(() => {
    if (linkHandled.current || !saved.data) return;
    linkHandled.current = true;
    const id = linked.current;
    if (!id) return;
    const match = [...saved.data.saved, ...saved.data.from_other_datasets].find((a) => a.id === id);
    if (match) {
      open(match);
    } else {
      toast.error("That saved analysis isn't available here: it was deleted, or this dataset lacks its columns.");
      showInAddress(null);
    }
  }, [saved.data, open, showInAddress]);

  const onSaved = (analysis: SavedAnalysisOut) => {
    setOpenAnalysis({ id: analysis.id, name: analysis.name, kind: analysis.kind });
    if (analysis.kind === "chart") setOpenChartSettings(analysis.settings);
    showInAddress(analysis.id);
  };

  const numericColumns = datasetQuery.data?.columns.filter((c) => c.inferred_type === "integer" || c.inferred_type === "float") ?? [];
  const allColumns = datasetQuery.data?.columns ?? [];
  // Only while the KPI shown is the opened or saved one.
  const kpiSavedAs = openAnalysis?.kind === "kpi" ? openAnalysis.name : null;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="mb-1 text-xl font-semibold">Analytics</h1>
        <p className="text-sm text-muted-foreground">
          Compute KPIs from this dataset&apos;s actual values, or build any chart below. Save the ones you need again.
        </p>
      </div>

      {organizationId && (
        <SavedAnalyses datasetId={params.id} organizationId={organizationId} canSave={canSave} openId={openAnalysis?.id ?? null} onOpen={open} />
      )}

      <form
        ref={kpiFormRef}
        onSubmit={(e) => {
          e.preventDefault();
          if (openAnalysis?.kind === "kpi") setOpenAnalysis(null);
          kpiMutation.mutate({ metric_column: metricColumn, groupby_column: groupbyColumn || null, date_column: dateColumn || null });
        }}
        className="card-pad flex scroll-mt-4 flex-wrap items-end gap-3"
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

      {kpi && (
        <div className="flex flex-wrap items-center justify-between gap-2" data-testid="kpi-heading">
          <h2 className="text-sm font-medium">{describeKpi(kpi.settings)}</h2>
          {canSave && organizationId && (
            <SaveAnalysisButton
              key={`${JSON.stringify(kpi.settings)}-${kpiSavedAs ?? ""}`}
              datasetId={params.id}
              organizationId={organizationId}
              kind="kpi"
              settings={kpi.settings}
              defaultName={describeKpi(kpi.settings)}
              savedAs={kpiSavedAs}
              onSaved={onSaved}
            />
          )}
        </div>
      )}

      {kpi && (
        <div data-testid="kpi-result" className="-mt-3 grid grid-cols-1 gap-4 sm:grid-cols-3">
          <StatCard label="Total" value={kpi.result.total.toLocaleString()} />
          <StatCard label="Mean" value={kpi.result.mean.toLocaleString()} />
          {kpi.result.period_comparison && (
            <StatCard
              label={`vs. ${kpi.result.period_comparison.previous_period}`}
              value={`${kpi.result.period_comparison.growth_rate_percent ?? "—"}%`}
              tone={kpi.result.period_comparison.trend === "decrease" ? "down" : "up"}
            />
          )}
        </div>
      )}

      {kpi?.result.top_contributors_to_change && kpi.result.top_contributors_to_change.length > 0 && (
        <div>
          <h2 className="eyebrow-plain mb-3 text-foreground/70">
            Biggest contributors to the change (correlation only — not a causal claim)
          </h2>
          <ul className="flex flex-col gap-1 text-sm" data-testid="contributors-list">
            {kpi.result.top_contributors_to_change.slice(0, 5).map((c) => (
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

      {chartFigure && kpi && (
        <div data-testid="analytics-chart" className="card-pad">
          <h3 className="text-sm font-medium">
            Total {kpi.settings.metric_column} by {kpi.settings.groupby_column}
          </h3>
          <PlotlyChart figure={chartFigure} />
        </div>
      )}

      {datasetQuery.data && organizationId && (
        <ChartBuilder
          datasetId={params.id}
          organizationId={organizationId}
          columns={datasetQuery.data.columns}
          opened={openedChart}
          renderSave={(settings, title) => {
            if (!canSave) return null;
            // "Saved as" only while the chart shown is the one opened or saved.
            const savedAs =
              openAnalysis?.kind === "chart" && openChartSettings && sameSettings(openChartSettings, settings)
                ? openAnalysis.name
                : null;
            return (
              <SaveAnalysisButton
                key={`${JSON.stringify(settings)}-${savedAs ?? ""}`}
                datasetId={params.id}
                organizationId={organizationId}
                kind="chart"
                settings={settings}
                defaultName={title}
                savedAs={savedAs}
                onSaved={onSaved}
              />
            );
          }}
        />
      )}
    </div>
  );
}

/** Same chart settings, ignoring fields that are unset. */
function sameSettings(a: ChartSettings, b: ChartSettings) {
  const norm = (s: ChartSettings) =>
    JSON.stringify(Object.entries(s).filter(([, v]) => v !== null && v !== undefined && v !== "").sort());
  return norm(a) === norm(b);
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
