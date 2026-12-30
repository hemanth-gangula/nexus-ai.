"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, Bookmark, Check, Gauge, LayoutGrid, Link2, Pencil, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { CHART_TYPE_LABEL, describeChart } from "@/components/chart-builder";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { dashboardsKey, useDashboards } from "@/lib/dashboards";
import { timeAgo } from "@/lib/overview";
import type { ChartSettings, KpiSettings, SavedAnalysesOut, SavedAnalysisOut } from "@/types/analytics";
import type { DashboardOut } from "@/types/dashboards";

const savedKey = (organizationId: string | null, datasetId: string) => ["saved-analyses", organizationId, datasetId];

export function useSavedAnalyses(datasetId: string, organizationId: string | null) {
  return useQuery({
    queryKey: savedKey(organizationId, datasetId),
    queryFn: async () =>
      (
        await apiClient.get<SavedAnalysesOut>(`/analytics/datasets/${datasetId}/saved`, {
          params: { organization_id: organizationId },
        })
      ).data,
    enabled: !!organizationId && !!datasetId,
  });
}

/** "Total revenue by region, month on month" */
export function describeKpi(settings: KpiSettings): string {
  const by = settings.groupby_column ? ` by ${settings.groupby_column}` : "";
  const period = settings.date_column ? `, month on month (${settings.date_column})` : "";
  return `Total ${settings.metric_column}${by}${period}`;
}

export function describeAnalysis(a: SavedAnalysisOut): string {
  return a.kind === "kpi"
    ? `KPI · ${describeKpi(a.settings)}`
    : `${CHART_TYPE_LABEL[a.settings.chart_type] ?? a.settings.chart_type} chart · ${describeChart(a.settings)}`;
}

/** A link that opens this analysis on this dataset's Analytics page. */
export function analysisLink(datasetId: string, analysisId: string): string {
  return `${window.location.origin}/dashboard/datasets/${datasetId}/analytics?analysis=${analysisId}`;
}

async function copyLink(datasetId: string, analysisId: string) {
  try {
    await navigator.clipboard.writeText(analysisLink(datasetId, analysisId));
    toast.success("Link copied");
  } catch {
    toast.error("Couldn't copy the link");
  }
}

/** "Save" beside a computed KPI or drawn chart: asks for a name, then saves its settings. */
export function SaveAnalysisButton({
  datasetId,
  organizationId,
  kind,
  settings,
  defaultName,
  savedAs,
  onSaved,
}: {
  datasetId: string;
  organizationId: string;
  kind: "kpi" | "chart";
  settings: KpiSettings | ChartSettings;
  defaultName: string;
  /** The saved analysis this result came from, if it was opened or just saved. */
  savedAs?: string | null;
  onSaved: (analysis: SavedAnalysisOut) => void;
}) {
  const queryClient = useQueryClient();
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState(defaultName);

  const save = useMutation({
    mutationFn: async () =>
      (
        await apiClient.post<SavedAnalysisOut>(
          `/analytics/datasets/${datasetId}/saved`,
          { name: name.trim(), kind, settings },
          { params: { organization_id: organizationId } }
        )
      ).data,
    onSuccess: (analysis) => {
      toast.success(`Saved “${analysis.name}”`);
      setNaming(false);
      queryClient.invalidateQueries({ queryKey: savedKey(organizationId, datasetId) });
      onSaved(analysis);
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  if (!naming) {
    return (
      <div className="flex items-center gap-2">
        {savedAs && (
          <span className="flex items-center gap-1 text-xs text-muted-foreground" data-testid={`${kind}-saved-as`}>
            <Check className="h-3.5 w-3.5 text-success" /> Saved as “{savedAs}”
          </span>
        )}
        <button
          type="button"
          className="btn-secondary btn-sm"
          data-testid={`save-${kind}`}
          onClick={() => {
            setName(defaultName);
            setNaming(true);
          }}
        >
          <Bookmark className="h-3.5 w-3.5" /> {savedAs ? "Save as new" : "Save"}
        </button>
      </div>
    );
  }
  return (
    <form
      className="flex flex-wrap items-center gap-2"
      data-testid={`save-${kind}-form`}
      onSubmit={(e) => {
        e.preventDefault();
        if (name.trim()) save.mutate();
      }}
    >
      <input
        className="input h-8 w-64 text-sm"
        aria-label="Name for this analysis"
        data-testid="analysis-name-input"
        value={name}
        maxLength={120}
        autoFocus
        onChange={(e) => setName(e.target.value)}
        onKeyDown={(e) => e.key === "Escape" && setNaming(false)}
      />
      <button type="submit" className="btn-primary btn-sm" disabled={!name.trim() || save.isPending} data-testid="analysis-save-confirm">
        {save.isPending ? "Saving…" : "Save"}
      </button>
      <button type="button" className="btn-secondary btn-sm" onClick={() => setNaming(false)}>
        Cancel
      </button>
    </form>
  );
}

function Row({
  analysis,
  datasetId,
  organizationId,
  isOpen,
  fromOther,
  canPin,
  onOpen,
}: {
  analysis: SavedAnalysisOut;
  datasetId: string;
  organizationId: string;
  isOpen: boolean;
  fromOther: boolean;
  /** May add it to a dashboard (analysts). */
  canPin: boolean;
  onOpen: (analysis: SavedAnalysisOut) => void;
}) {
  const queryClient = useQueryClient();
  const [renaming, setRenaming] = useState(false);
  const [pinning, setPinning] = useState(false);
  const [name, setName] = useState(analysis.name);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const refresh = () => queryClient.invalidateQueries({ queryKey: ["saved-analyses", organizationId] });

  const rename = useMutation({
    mutationFn: async () =>
      apiClient.patch(`/analytics/saved/${analysis.id}`, { name: name.trim() }, { params: { organization_id: organizationId } }),
    onSuccess: () => {
      setRenaming(false);
      refresh();
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: async () => apiClient.delete(`/analytics/saved/${analysis.id}`, { params: { organization_id: organizationId } }),
    onSuccess: () => {
      toast.success(`Deleted “${analysis.name}”`);
      refresh();
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const Icon = analysis.kind === "kpi" ? Gauge : BarChart3;
  return (
    <li
      data-testid="saved-analysis"
      data-kind={analysis.kind}
      aria-current={isOpen || undefined}
      className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border px-4 py-3 text-sm ${
        isOpen ? "border-primary/50 bg-primary/5" : "border-border bg-card"
      }`}
    >
      <div className="flex min-w-0 items-start gap-3">
        <Icon className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
        <div className="min-w-0">
          {renaming ? (
            <form
              className="flex flex-wrap items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (name.trim()) rename.mutate();
              }}
            >
              <input
                className="input h-8 w-56 text-sm"
                aria-label="New name"
                data-testid="saved-analysis-rename-input"
                value={name}
                maxLength={120}
                autoFocus
                onChange={(e) => setName(e.target.value)}
                onKeyDown={(e) => e.key === "Escape" && setRenaming(false)}
              />
              <button type="submit" className="btn-primary btn-sm" disabled={!name.trim() || rename.isPending}>
                Save
              </button>
              <button type="button" className="btn-secondary btn-sm" onClick={() => setRenaming(false)}>
                Cancel
              </button>
            </form>
          ) : (
            <span className="font-medium" data-testid="saved-analysis-name">
              {analysis.name}
            </span>
          )}
          <span className="mt-0.5 block text-xs text-muted-foreground" data-testid="saved-analysis-summary">
            {describeAnalysis(analysis)}
          </span>
          <span className="block text-xs text-muted-foreground">
            {fromOther && (
              <>
                From{" "}
                <Link href={`/dashboard/datasets/${analysis.dataset_id}/analytics`} className="underline-offset-2 hover:text-foreground hover:underline">
                  {analysis.dataset_name}
                </Link>{" "}
                ·{" "}
              </>
            )}
            Saved {analysis.created_by_name ? `by ${analysis.created_by_name} ` : ""}
            {timeAgo(analysis.created_at)}
            {analysis.dashboards > 0 && (
              <span data-testid="saved-analysis-dashboards">
                {" "}· on {analysis.dashboards} {analysis.dashboards === 1 ? "dashboard" : "dashboards"}
              </span>
            )}
            {analysis.note && ` · ${analysis.note}`}
          </span>
        </div>
      </div>

      {confirmDelete ? (
        <div className="flex items-center gap-2 text-xs" data-testid="saved-analysis-confirm-delete">
          <span>
            Delete “{analysis.name}”?
            {analysis.dashboards > 0 &&
              ` It's also taken off ${analysis.dashboards} ${analysis.dashboards === 1 ? "dashboard" : "dashboards"}.`}
          </span>
          <button type="button" className="btn-danger btn-sm" disabled={remove.isPending} onClick={() => remove.mutate()}>
            Delete
          </button>
          <button type="button" className="btn-secondary btn-sm" onClick={() => setConfirmDelete(false)}>
            Keep
          </button>
        </div>
      ) : (
        <div className="flex shrink-0 items-center gap-1.5">
          <button
            type="button"
            className={isOpen ? "btn-secondary btn-sm" : "btn-primary btn-sm"}
            data-testid="saved-analysis-open"
            onClick={() => onOpen(analysis)}
          >
            {isOpen ? "Run again" : fromOther ? "Run here" : "Open"}
          </button>
          <button
            type="button"
            className="btn-secondary btn-sm"
            aria-label={`Copy a link to ${analysis.name}`}
            title="Copy link"
            onClick={() => copyLink(datasetId, analysis.id)}
          >
            <Link2 className="h-3.5 w-3.5" />
          </button>
          {canPin && !fromOther && (
            <button
              type="button"
              className="btn-secondary btn-sm"
              aria-label={`Add ${analysis.name} to a dashboard`}
              aria-expanded={pinning}
              title="Add to dashboard"
              onClick={() => setPinning((p) => !p)}
            >
              <LayoutGrid className="h-3.5 w-3.5" />
            </button>
          )}
          {analysis.can_edit && !fromOther && (
            <>
              <button
                type="button"
                className="btn-secondary btn-sm"
                aria-label={`Rename ${analysis.name}`}
                title="Rename"
                onClick={() => {
                  setName(analysis.name);
                  setRenaming(true);
                }}
              >
                <Pencil className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                className="btn-secondary btn-sm"
                aria-label={`Delete ${analysis.name}`}
                title="Delete"
                onClick={() => setConfirmDelete(true)}
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </>
          )}
        </div>
      )}
      {pinning && (
        <AddToDashboard analysis={analysis} organizationId={organizationId} onClose={() => setPinning(false)} />
      )}
    </li>
  );
}

/** Pick a dashboard (one you may change) to add this analysis to, or start a new one with it. */
function AddToDashboard({
  analysis,
  organizationId,
  onClose,
}: {
  analysis: SavedAnalysisOut;
  organizationId: string;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const dashboards = useDashboards(organizationId);
  const [name, setName] = useState("");
  const params = { organization_id: organizationId };
  const editable = (dashboards.data ?? []).filter((d) => d.can_edit);

  const done = (dashboard: DashboardOut) => {
    toast.success(`Added to “${dashboard.name}”`);
    queryClient.invalidateQueries({ queryKey: dashboardsKey(organizationId) });
    queryClient.invalidateQueries({ queryKey: ["saved-analyses", organizationId] });
    queryClient.removeQueries({ queryKey: ["dashboard", organizationId, dashboard.id] });
    onClose();
  };
  const add = useMutation({
    mutationFn: async (dashboardId: string) =>
      (await apiClient.post<DashboardOut>(`/dashboards/${dashboardId}/tiles`, { saved_analysis_id: analysis.id }, { params })).data,
    onSuccess: done,
    onError: (e) => toast.error(extractErrorMessage(e)),
  });
  const create = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<DashboardOut>("/dashboards", { name: name.trim() }, { params });
      return (await apiClient.post<DashboardOut>(`/dashboards/${data.id}/tiles`, { saved_analysis_id: analysis.id }, { params })).data;
    },
    onSuccess: done,
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  return (
    <div className="flex w-full flex-col gap-2 border-t border-border pt-3" data-testid="add-to-dashboard">
      {dashboards.isLoading && <div className="h-8 animate-pulse rounded bg-muted/40" />}
      {editable.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-muted-foreground">Add to:</span>
          {editable.map((d) => (
            <button
              key={d.id}
              type="button"
              className="btn-secondary btn-sm"
              data-testid="add-to-dashboard-option"
              disabled={add.isPending || create.isPending}
              onClick={() => add.mutate(d.id)}
            >
              {d.name}
            </button>
          ))}
        </div>
      )}
      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) create.mutate();
        }}
      >
        <input
          className="input h-8 w-56 text-sm"
          placeholder="New dashboard name"
          aria-label="New dashboard name"
          data-testid="add-to-new-dashboard-name"
          value={name}
          maxLength={120}
          onChange={(e) => setName(e.target.value)}
        />
        <button
          type="submit"
          className="btn-secondary btn-sm"
          data-testid="add-to-new-dashboard"
          disabled={!name.trim() || create.isPending || add.isPending}
        >
          <Plus className="h-3.5 w-3.5" /> {create.isPending ? "Creating…" : "New dashboard with it"}
        </button>
        <button type="button" className="btn-secondary btn-sm" onClick={onClose}>
          Cancel
        </button>
      </form>
    </div>
  );
}

export function SavedAnalyses({
  datasetId,
  organizationId,
  canSave,
  openId,
  onOpen,
}: {
  datasetId: string;
  organizationId: string;
  canSave: boolean;
  openId: string | null;
  onOpen: (analysis: SavedAnalysisOut) => void;
}) {
  const saved = useSavedAnalyses(datasetId, organizationId);
  const own = saved.data?.saved ?? [];
  const others = saved.data?.from_other_datasets ?? [];

  return (
    <section className="card-pad flex flex-col gap-3" data-testid="saved-analyses">
      <div>
        <h2 className="font-medium">Saved analyses</h2>
        <p className="text-xs text-muted-foreground">
          Saved KPIs and charts keep their settings, not their numbers: opening one runs it again on this dataset&apos;s current data.
        </p>
      </div>

      {saved.isLoading && <div className="h-14 animate-pulse rounded-lg bg-muted/40" />}
      {saved.data && own.length === 0 && (
        <p className="flex items-center gap-2 text-sm text-muted-foreground" data-testid="saved-analyses-empty">
          <Bookmark className="h-4 w-4" />
          {canSave
            ? "Nothing saved yet. Compute a KPI or draw a chart below, then save it to come back to it."
            : "Nothing saved on this dataset yet."}
        </p>
      )}
      {own.length > 0 && (
        <ul className="flex flex-col gap-2" data-testid="saved-analyses-list">
          {own.map((a) => (
            <Row key={a.id} analysis={a} datasetId={datasetId} organizationId={organizationId} isOpen={openId === a.id} fromOther={false} canPin={canSave} onOpen={onOpen} />
          ))}
        </ul>
      )}

      {others.length > 0 && (
        <div className="flex flex-col gap-2 border-t border-border pt-3" data-testid="saved-analyses-other">
          <h3 className="text-xs font-medium text-muted-foreground">
            From other datasets with the same columns: run them on this one
          </h3>
          <ul className="flex flex-col gap-2">
            {others.map((a) => (
              <Row key={a.id} analysis={a} datasetId={datasetId} organizationId={organizationId} isOpen={openId === a.id} fromOther canPin={false} onOpen={onOpen} />
            ))}
          </ul>
        </div>
      )}
      {saved.isError && (
        <p className="text-sm text-danger" role="alert">
          {extractErrorMessage(saved.error)}
        </p>
      )}
    </section>
  );
}
