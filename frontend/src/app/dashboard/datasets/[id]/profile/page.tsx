"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";

import { ColumnDistributions } from "@/components/column-distributions";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import type { DatasetProfileOut } from "@/types/profiling";

export default function DatasetProfilePage() {
  const params = useParams<{ id: string }>();
  const organizationId = useAuthStore((s) => s.activeOrganizationId);

  const profileQuery = useQuery({
    queryKey: ["dataset-profile", organizationId, params.id],
    queryFn: async () => {
      const { data } = await apiClient.get<DatasetProfileOut>(`/profiling/datasets/${params.id}`, {
        params: { organization_id: organizationId },
      });
      return data;
    },
    enabled: !!organizationId && !!params.id,
  });

  if (profileQuery.isLoading) return <p className="text-sm text-muted-foreground">Profiling dataset…</p>;
  if (profileQuery.isError) {
    return (
      <p role="alert" className="text-sm text-danger">
        {extractErrorMessage(profileQuery.error)}
      </p>
    );
  }
  const profile = profileQuery.data;
  if (!profile) return null;

  return (
    <div className="flex flex-col gap-6" data-testid="dataset-profile">
      <div>
        <h1 className="mb-1 text-xl font-semibold">Data Quality Profile</h1>
        <p className="text-sm text-muted-foreground">
          {profile.row_count.toLocaleString()} rows in the uploaded file · {profile.column_count} columns ·{" "}
          {profile.duplicate_row_count} duplicate rows
        </p>
        {profile.duplicate_row_count > 0 && (
          <p className="mt-1 text-xs text-muted-foreground" data-testid="profile-flagged-note">
            Duplicate and empty rows are left out of the dataset that analytics, ML and AI use. The Datasets page&apos;s
            Recent imports has a report listing them.
          </p>
        )}
      </div>

      <div className="card-pad">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold">Quality score</h2>
          <span className="text-2xl font-semibold" data-testid="quality-score">
            {profile.quality_score.overall_score}
          </span>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          {Object.entries(profile.quality_score.components).map(([key, component]) => (
            <div key={key} className="rounded-md bg-muted/60 p-3">
              <div className="flex items-center justify-between text-sm">
                <span className="capitalize">{key}</span>
                <span className="font-medium">{component.score}</span>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">{component.explanation}</p>
            </div>
          ))}
        </div>
      </div>

      <div className="card overflow-x-auto">
        <table className="data-table">
          <thead>
            <tr>
              <th className="px-3 py-2">Column</th>
              <th className="px-3 py-2">Type</th>
              <th className="px-3 py-2">Null %</th>
              <th className="px-3 py-2">Unique</th>
              <th className="px-3 py-2">Outliers</th>
            </tr>
          </thead>
          <tbody>
            {profile.columns.map((col) => (
              <tr key={col.name} className="border-b border-border/60" data-testid="profile-column-row">
                <td className="px-3 py-2 font-medium">{col.name}</td>
                <td className="px-3 py-2 text-foreground/75">{col.inferred_type}</td>
                <td className="px-3 py-2">{col.null_percentage}%</td>
                <td className="px-3 py-2">{col.unique_count}</td>
                <td className="px-3 py-2">{col.statistics?.outlier_count ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <ColumnDistributions columns={profile.columns} />
    </div>
  );
}
