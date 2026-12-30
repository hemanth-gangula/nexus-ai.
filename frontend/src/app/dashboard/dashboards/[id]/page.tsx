"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDown,
  ArrowUp,
  ChevronLeft,
  ExternalLink,
  LayoutGrid,
  Maximize2,
  Minimize2,
  Pencil,
  Plus,
  RefreshCw,
  Trash2,
  X,
} from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { AnalysisResult } from "@/components/analysis-result";
import { describeAnalysis } from "@/components/saved-analyses";
import { EmptyState } from "@/components/ui/empty-state";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { dashboardsKey } from "@/lib/dashboards";
import { timeAgo } from "@/lib/overview";
import type { SavedAnalysisOut } from "@/types/analytics";
import type { DashboardOut, DashboardTileOut } from "@/types/dashboards";

export default function DashboardPage() {
  const { id } = useParams<{ id: string }>();
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const queryClient = useQueryClient();
  const router = useRouter();
  const params = { organization_id: organizationId };
  const key = ["dashboard", organizationId, id];

  const dashboard = useQuery({
    queryKey: key,
    queryFn: async () => (await apiClient.get<DashboardOut>(`/dashboards/${id}`, { params })).data,
    enabled: !!organizationId,
    retry: (count, error) => (error as { response?: { status?: number } })?.response?.status !== 404 && count < 2,
  });

  const [picking, setPicking] = useState(false);
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  /** Every tile change returns the whole dashboard: show it as it now is. */
  const changed = (data: DashboardOut) => {
    queryClient.setQueryData(key, data);
    queryClient.invalidateQueries({ queryKey: dashboardsKey(organizationId) });
    queryClient.invalidateQueries({ queryKey: ["saved-analyses-all", organizationId] });
  };
  const onError = (e: unknown) => toast.error(extractErrorMessage(e));

  const addTile = useMutation({
    mutationFn: async (analysisId: string) =>
      (await apiClient.post<DashboardOut>(`/dashboards/${id}/tiles`, { saved_analysis_id: analysisId }, { params })).data,
    onSuccess: changed,
    onError,
  });
  const setWidth = useMutation({
    mutationFn: async ({ tile, width }: { tile: string; width: "half" | "full" }) =>
      (await apiClient.patch<DashboardOut>(`/dashboards/${id}/tiles/${tile}`, { width }, { params })).data,
    onSuccess: changed,
    onError,
  });
  const removeTile = useMutation({
    mutationFn: async (tile: string) => (await apiClient.delete<DashboardOut>(`/dashboards/${id}/tiles/${tile}`, { params })).data,
    onSuccess: changed,
    onError,
  });
  const reorder = useMutation({
    mutationFn: async (tileIds: string[]) =>
      (await apiClient.put<DashboardOut>(`/dashboards/${id}/tiles/order`, { tile_ids: tileIds }, { params })).data,
    onSuccess: changed,
    onError,
  });
  const remove = useMutation({
    mutationFn: async () => apiClient.delete(`/dashboards/${id}`, { params }),
    onSuccess: () => {
      toast.success("Dashboard deleted");
      queryClient.invalidateQueries({ queryKey: dashboardsKey(organizationId) });
      router.push("/dashboard/dashboards");
    },
    onError,
  });

  const back = (
    <Link href="/dashboard/dashboards" className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
      <ChevronLeft className="h-4 w-4" /> All dashboards
    </Link>
  );

  if (dashboard.isError) {
    const missing = (dashboard.error as { response?: { status?: number } })?.response?.status === 404;
    return (
      <div className="flex flex-col gap-4">
        {back}
        <EmptyState
          icon={LayoutGrid}
          title={missing ? "This dashboard doesn't exist" : "Couldn't load this dashboard"}
          description={missing ? "It may have been deleted." : extractErrorMessage(dashboard.error)}
          testId="dashboard-missing"
        />
      </div>
    );
  }
  if (!dashboard.data || !organizationId) return <div className="h-40 animate-pulse rounded-xl bg-muted/40" />;

  const d = dashboard.data;
  const tiles = d.tiles;
  const move = (index: number, by: -1 | 1) => {
    const ids = tiles.map((t) => t.id);
    [ids[index], ids[index + by]] = [ids[index + by], ids[index]];
    reorder.mutate(ids);
  };
  const busy = addTile.isPending || setWidth.isPending || removeTile.isPending || reorder.isPending;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-3">
        {back}
        {editing ? (
          <EditHeader dashboard={d} onDone={() => setEditing(false)} onSaved={changed} />
        ) : (
          <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
            <div className="min-w-0">
              <h1 className="text-[1.75rem] font-semibold leading-tight sm:text-3xl" data-testid="dashboard-title">
                {d.name}
              </h1>
              {d.description && (
                <p className="mt-2 max-w-3xl text-[15px] text-muted-foreground" data-testid="dashboard-description">
                  {d.description}
                </p>
              )}
              <p className="mt-1 text-xs text-muted-foreground">
                {d.created_by_name ? `By ${d.created_by_name} · ` : ""}updated {timeAgo(d.updated_at)} · each tile runs on its
                dataset&apos;s current data
              </p>
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <button
                type="button"
                className="btn-secondary"
                data-testid="dashboard-refresh"
                onClick={() => queryClient.invalidateQueries({ queryKey: ["analysis-result", organizationId] })}
              >
                <RefreshCw className="h-4 w-4" /> Refresh
              </button>
              {d.can_edit && (
                <>
                  <button type="button" className="btn-primary" data-testid="dashboard-add-tile" onClick={() => setPicking((p) => !p)}>
                    <Plus className="h-4 w-4" /> Add tile
                  </button>
                  <button type="button" className="btn-secondary" aria-label="Rename dashboard" title="Rename" onClick={() => setEditing(true)}>
                    <Pencil className="h-4 w-4" />
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    aria-label="Delete dashboard"
                    title="Delete"
                    onClick={() => setConfirmDelete(true)}
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </>
              )}
            </div>
          </div>
        )}
        {confirmDelete && (
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-danger/40 bg-danger/5 px-4 py-3 text-sm" data-testid="dashboard-confirm-delete">
            <span>
              Delete “{d.name}”? Its saved analyses stay; only this page goes. This can&apos;t be undone.
            </span>
            <button type="button" className="btn-danger btn-sm" disabled={remove.isPending} onClick={() => remove.mutate()}>
              Delete dashboard
            </button>
            <button type="button" className="btn-secondary btn-sm" onClick={() => setConfirmDelete(false)}>
              Keep
            </button>
          </div>
        )}
      </div>

      {picking && (
        <TilePicker
          organizationId={organizationId}
          onTile={new Set(tiles.map((t) => t.analysis.id))}
          adding={addTile.isPending ? addTile.variables : null}
          onAdd={(analysisId) => addTile.mutate(analysisId)}
          onClose={() => setPicking(false)}
        />
      )}

      {tiles.length === 0 ? (
        <EmptyState
          icon={LayoutGrid}
          title="No tiles yet"
          testId="dashboard-empty"
          description={
            d.can_edit
              ? "Add saved KPIs and charts from any dataset. To save one, compute it on a dataset's Analytics tab and press Save."
              : "Nothing has been added to this dashboard yet."
          }
          action={
            d.can_edit && !picking ? (
              <button type="button" className="btn-primary" onClick={() => setPicking(true)}>
                <Plus className="h-4 w-4" /> Add tile
              </button>
            ) : undefined
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2" data-testid="dashboard-tiles">
          {tiles.map((tile, i) => (
            <Tile
              key={tile.id}
              tile={tile}
              organizationId={organizationId}
              canEdit={d.can_edit}
              busy={busy}
              first={i === 0}
              last={i === tiles.length - 1}
              onMove={(by) => move(i, by)}
              onWidth={(width) => setWidth.mutate({ tile: tile.id, width })}
              onRemove={() => removeTile.mutate(tile.id)}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function Tile({
  tile,
  organizationId,
  canEdit,
  busy,
  first,
  last,
  onMove,
  onWidth,
  onRemove,
}: {
  tile: DashboardTileOut;
  organizationId: string;
  canEdit: boolean;
  busy: boolean;
  first: boolean;
  last: boolean;
  onMove: (by: -1 | 1) => void;
  onWidth: (width: "half" | "full") => void;
  onRemove: () => void;
}) {
  const a = tile.analysis;
  const full = tile.width === "full";
  return (
    <section
      className={`card flex min-w-0 flex-col gap-3 p-5 ${full ? "lg:col-span-2" : ""}`}
      data-testid="dashboard-tile"
      data-width={tile.width}
      aria-label={a.name}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="truncate font-medium" data-testid="dashboard-tile-name">
            {a.name}
          </h2>
          <p className="truncate text-xs text-muted-foreground" data-testid="dashboard-tile-summary">
            {describeAnalysis(a)} · {a.dataset_name}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <Link
            href={`/dashboard/datasets/${a.dataset_id}/analytics?analysis=${a.id}`}
            className="btn-secondary btn-sm"
            aria-label={`Open ${a.name} in Analytics`}
            title="Open in Analytics"
          >
            <ExternalLink className="h-3.5 w-3.5" />
          </Link>
          {canEdit && (
            <>
              <button type="button" className="btn-secondary btn-sm" aria-label={`Move ${a.name} earlier`} title="Move earlier" disabled={first || busy} onClick={() => onMove(-1)}>
                <ArrowUp className="h-3.5 w-3.5" />
              </button>
              <button type="button" className="btn-secondary btn-sm" aria-label={`Move ${a.name} later`} title="Move later" disabled={last || busy} onClick={() => onMove(1)}>
                <ArrowDown className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                className="btn-secondary btn-sm"
                aria-label={full ? `Make ${a.name} half width` : `Make ${a.name} full width`}
                title={full ? "Half width" : "Full width"}
                disabled={busy}
                onClick={() => onWidth(full ? "half" : "full")}
              >
                {full ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
              </button>
              <button type="button" className="btn-secondary btn-sm" aria-label={`Remove ${a.name} from this dashboard`} title="Remove from dashboard" disabled={busy} onClick={onRemove}>
                <X className="h-3.5 w-3.5" />
              </button>
            </>
          )}
        </div>
      </div>
      <AnalysisResult organizationId={organizationId} analysis={a} height={full ? 340 : 280} />
    </section>
  );
}

function TilePicker({
  organizationId,
  onTile,
  adding,
  onAdd,
  onClose,
}: {
  organizationId: string;
  onTile: Set<string>;
  adding: string | null | undefined;
  onAdd: (analysisId: string) => void;
  onClose: () => void;
}) {
  const [search, setSearch] = useState("");
  const all = useQuery({
    queryKey: ["saved-analyses-all", organizationId],
    queryFn: async () =>
      (await apiClient.get<SavedAnalysisOut[]>("/analytics/saved", { params: { organization_id: organizationId } })).data,
  });
  const groups = useMemo(() => {
    const q = search.trim().toLowerCase();
    const map = new Map<string, SavedAnalysisOut[]>();
    for (const a of all.data ?? []) {
      if (q && !`${a.name} ${a.dataset_name} ${describeAnalysis(a)}`.toLowerCase().includes(q)) continue;
      map.set(a.dataset_name, [...(map.get(a.dataset_name) ?? []), a]);
    }
    return [...map.entries()];
  }, [all.data, search]);

  return (
    <section className="card-pad flex flex-col gap-3" data-testid="tile-picker">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-medium">Add a saved analysis</h2>
          <p className="text-xs text-muted-foreground">From any dataset in this organization.</p>
        </div>
        <div className="flex items-center gap-2">
          <input
            className="input h-9 w-56 text-sm"
            placeholder="Search…"
            aria-label="Search saved analyses"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <button type="button" className="btn-secondary btn-sm" onClick={onClose}>
            Done
          </button>
        </div>
      </div>
      {all.isLoading && <div className="h-14 animate-pulse rounded-lg bg-muted/40" />}
      {all.data?.length === 0 && (
        <p className="text-sm text-muted-foreground" data-testid="tile-picker-empty">
          No saved analyses yet. Compute a KPI or draw a chart on a dataset&apos;s Analytics tab and press Save.
        </p>
      )}
      {all.data && all.data.length > 0 && groups.length === 0 && <p className="text-sm text-muted-foreground">Nothing matches.</p>}
      {groups.map(([dataset, analyses]) => (
        <div key={dataset} className="flex flex-col gap-1.5">
          <h3 className="text-xs font-medium text-muted-foreground">{dataset}</h3>
          <ul className="flex flex-col gap-1.5">
            {analyses.map((a) => {
              const added = onTile.has(a.id);
              return (
                <li
                  key={a.id}
                  data-testid="tile-picker-option"
                  className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-2 text-sm"
                >
                  <span className="min-w-0">
                    <span className="font-medium">{a.name}</span>
                    <span className="block truncate text-xs text-muted-foreground">{describeAnalysis(a)}</span>
                  </span>
                  {added ? (
                    <span className="shrink-0 text-xs text-muted-foreground">On this dashboard</span>
                  ) : (
                    <button
                      type="button"
                      className="btn-secondary btn-sm shrink-0"
                      aria-label={`Add ${a.name}`}
                      disabled={!!adding}
                      onClick={() => onAdd(a.id)}
                    >
                      <Plus className="h-3.5 w-3.5" /> {adding === a.id ? "Adding…" : "Add"}
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </section>
  );
}

function EditHeader({
  dashboard,
  onDone,
  onSaved,
}: {
  dashboard: DashboardOut;
  onDone: () => void;
  onSaved: (d: DashboardOut) => void;
}) {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const [name, setName] = useState(dashboard.name);
  const [description, setDescription] = useState(dashboard.description);
  const save = useMutation({
    mutationFn: async () =>
      (
        await apiClient.patch<DashboardOut>(
          `/dashboards/${dashboard.id}`,
          { name: name.trim(), description: description.trim() },
          { params: { organization_id: organizationId } }
        )
      ).data,
    onSuccess: (d) => {
      onSaved(d);
      onDone();
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });
  return (
    <form
      className="card-pad flex flex-wrap items-end gap-3"
      data-testid="dashboard-edit-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (name.trim()) save.mutate();
      }}
    >
      <label className="flex flex-col gap-1.5 text-sm">
        <span className="label">Name</span>
        <input className="input w-64" value={name} maxLength={120} autoFocus aria-label="Dashboard name" onChange={(e) => setName(e.target.value)} />
      </label>
      <label className="flex min-w-64 flex-1 flex-col gap-1.5 text-sm">
        <span className="label">Description</span>
        <input className="input" value={description} maxLength={500} aria-label="Dashboard description" onChange={(e) => setDescription(e.target.value)} />
      </label>
      <button type="submit" className="btn-primary" disabled={!name.trim() || save.isPending}>
        {save.isPending ? "Saving…" : "Save"}
      </button>
      <button type="button" className="btn-secondary" onClick={onDone}>
        Cancel
      </button>
    </form>
  );
}
