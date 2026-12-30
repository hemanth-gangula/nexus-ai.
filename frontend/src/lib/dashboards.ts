import { useQuery } from "@tanstack/react-query";

import { apiClient } from "@/lib/api-client";
import type { DashboardSummaryOut } from "@/types/dashboards";

export const dashboardsKey = (organizationId: string | null) => ["dashboards", organizationId];

export function useDashboards(organizationId: string | null) {
  return useQuery({
    queryKey: dashboardsKey(organizationId),
    queryFn: async () =>
      (await apiClient.get<DashboardSummaryOut[]>("/dashboards", { params: { organization_id: organizationId } })).data,
    enabled: !!organizationId,
  });
}
