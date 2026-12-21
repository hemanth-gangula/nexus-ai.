"use client";

import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, FileSpreadsheet } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";

import { DatasetTabs } from "@/components/dataset-tabs";
import { apiClient } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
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

  return (
    <div>
      <div className="mb-6 border-b border-border">
        <Link href="/dashboard/datasets" className="mb-3 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
          <ChevronLeft className="h-3.5 w-3.5" /> All datasets
        </Link>
        <div className="mb-4 flex items-center gap-3">
          <span className="inline-flex h-10 w-10 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <FileSpreadsheet className="h-5 w-5" />
          </span>
          <div className="min-w-0">
            <div className="truncate text-lg font-semibold" data-testid="dataset-title">
              {dataset?.name ?? (datasets.isLoading ? "Loading…" : "Dataset")}
            </div>
            {dataset && (
              <div className="text-xs text-muted-foreground">
                {dataset.row_count.toLocaleString()} rows · {dataset.column_count} columns · {dataset.source_type.toUpperCase()}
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
