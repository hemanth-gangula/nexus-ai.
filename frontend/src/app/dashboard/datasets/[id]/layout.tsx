"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, FileSpreadsheet } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";

import { DatasetTabs } from "@/components/dataset-tabs";
import { EmptyState } from "@/components/ui/empty-state";
import { apiClient } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { SOURCE_LABEL } from "@/types/dataset";
import type { DatasetOut } from "@/types/dataset";

export default function DatasetLayout({ children }: { children: React.ReactNode }) {
  const { id } = useParams<{ id: string }>();
  const organizationId = useAuthStore((s) => s.activeOrganizationId);

  // Same query (and cache) as the datasets list page.
  const datasets = useQuery({
    queryKey: ["datasets", organizationId],
    queryFn: async () =>
      (await apiClient.get<DatasetOut[]>("/ingestion/datasets", { params: { organization_id: organizationId } })).data,
    enabled: !!organizationId,
  });
  const dataset = datasets.data?.find((d) => d.id === id);

  // Deleted, or never in this organization (an old link or notification). Only
  // once the list is fresh: a cached one may predate a dataset just made.
  if (datasets.data && !dataset && !datasets.isFetching) {
    return (
      <EmptyState
        icon={FileSpreadsheet}
        testId="dataset-not-found"
        title="This dataset doesn't exist"
        description="It may have been deleted, or it belongs to another organization."
        action={
          <Link href="/dashboard/datasets" className="btn-secondary btn-sm">
            <ChevronLeft className="h-3.5 w-3.5" /> All datasets
          </Link>
        }
      />
    );
  }

  return (
    <div>
      <div className="mb-6 border-b border-border">
        <Link href="/dashboard/datasets" className="mb-3 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
          <ChevronLeft className="h-3.5 w-3.5" /> All datasets
        </Link>
        <div className="mb-4 flex items-center gap-3">
          <span className="inline-flex h-11 w-11 items-center justify-center rounded-xl border border-primary/25 bg-primary/10 text-primary shadow-[0_0_24px_-6px_rgb(var(--primary)/0.5)]">
            <FileSpreadsheet className="h-5 w-5" />
          </span>
          <div className="min-w-0">
            <div className="truncate text-2xl font-semibold tracking-tight" data-testid="dataset-title">
              {dataset?.name ?? (datasets.isLoading ? "Loading…" : "Dataset")}
            </div>
            {dataset && (
              <div className="mt-0.5 font-mono text-[11px] uppercase tracking-[0.08em] text-muted-foreground">
                {dataset.row_count.toLocaleString()} rows · {dataset.column_count} columns · {SOURCE_LABEL[dataset.source_type]}
                {dataset.sheet_name && <> · sheet {dataset.sheet_name}</>}
              </div>
            )}
          </div>
        </div>
        <DatasetTabs datasetId={id} />
      </div>
      {children}
    </div>
  );
}
