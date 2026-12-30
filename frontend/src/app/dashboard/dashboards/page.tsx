"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { LayoutGrid, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { dashboardsKey, useDashboards } from "@/lib/dashboards";
import { timeAgo } from "@/lib/overview";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { DashboardOut } from "@/types/dashboards";

export default function DashboardsPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const membership = useActiveMembership();
  const canCreate = roleAtLeast(membership?.role, "analyst");
  const router = useRouter();
  const queryClient = useQueryClient();
  const dashboards = useDashboards(organizationId);
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");

  const create = useMutation({
    mutationFn: async () =>
      (
        await apiClient.post<DashboardOut>(
          "/dashboards",
          { name: name.trim(), description: description.trim() },
          { params: { organization_id: organizationId } }
        )
      ).data,
    onSuccess: (dashboard) => {
      queryClient.invalidateQueries({ queryKey: dashboardsKey(organizationId) });
      router.push(`/dashboard/dashboards/${dashboard.id}`);
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const newButton = canCreate && !creating && (
    <button type="button" className="btn-primary" data-testid="dashboard-new" onClick={() => setCreating(true)}>
      <Plus className="h-4 w-4" /> New dashboard
    </button>
  );

  return (
    <div>
      <PageHeader
        title="Dashboards"
        description="Pin saved KPIs and charts from any dataset onto one page. Every tile runs on the current data each time you open it."
        actions={newButton}
      />

      {creating && (
        <form
          className="card-pad mb-6 flex flex-wrap items-end gap-3"
          data-testid="dashboard-create-form"
          onSubmit={(e) => {
            e.preventDefault();
            if (name.trim()) create.mutate();
          }}
        >
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="label">Name</span>
            <input
              className="input w-64"
              value={name}
              maxLength={120}
              autoFocus
              placeholder="Weekly sales review"
              data-testid="dashboard-name-input"
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <label className="flex min-w-64 flex-1 flex-col gap-1.5 text-sm">
            <span className="label">Description (optional)</span>
            <input
              className="input"
              value={description}
              maxLength={500}
              placeholder="What it's for, who reads it"
              onChange={(e) => setDescription(e.target.value)}
            />
          </label>
          <button type="submit" className="btn-primary" disabled={!name.trim() || create.isPending} data-testid="dashboard-create">
            {create.isPending ? "Creating…" : "Create"}
          </button>
          <button type="button" className="btn-secondary" onClick={() => setCreating(false)}>
            Cancel
          </button>
        </form>
      )}

      {dashboards.isLoading && <div className="h-24 animate-pulse rounded-xl bg-muted/40" />}
      {dashboards.isError && <p className="text-sm text-danger">{extractErrorMessage(dashboards.error)}</p>}
      {dashboards.data && dashboards.data.length === 0 && !creating && (
        <EmptyState
          icon={LayoutGrid}
          title="No dashboards yet"
          testId="dashboards-empty"
          description={
            canCreate
              ? "Save a KPI or chart on a dataset's Analytics tab, then make a dashboard here and add it."
              : "Dashboards made by your team will show here."
          }
          action={newButton || undefined}
        />
      )}

      {dashboards.data && dashboards.data.length > 0 && (
        <ul className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3" data-testid="dashboard-list">
          {dashboards.data.map((d) => (
            <li key={d.id}>
              <Link
                href={`/dashboard/dashboards/${d.id}`}
                data-testid="dashboard-card"
                className="card group flex h-full flex-col gap-2 p-5 transition-colors hover:border-primary/40"
              >
                <div className="flex items-start justify-between gap-3">
                  <span className="font-medium group-hover:text-primary" data-testid="dashboard-card-name">
                    {d.name}
                  </span>
                  <span className="shrink-0 rounded-md bg-muted px-2 py-0.5 text-xs text-muted-foreground">
                    {d.tile_count} {d.tile_count === 1 ? "tile" : "tiles"}
                  </span>
                </div>
                {d.description && <p className="text-sm text-muted-foreground">{d.description}</p>}
                <p className="mt-auto pt-2 text-xs text-muted-foreground">
                  {d.created_by_name ? `By ${d.created_by_name} · ` : ""}updated {timeAgo(d.updated_at)}
                </p>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
