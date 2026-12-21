import { useQuery } from "@tanstack/react-query";

import { apiClient } from "@/lib/api-client";
import type { OverviewActivityOut, OverviewKind } from "@/types/overview";

export const KIND_LABEL: Record<OverviewKind, string> = {
  nl_sql: "Data Q&A",
  agents: "AI agents",
  rag: "Document Q&A",
};

/** CSS colours per request type, shared by the charts and legends. */
export const KIND_COLOR: Record<OverviewKind, string> = {
  nl_sql: "rgb(var(--primary))",
  agents: "rgb(var(--sky))",
  rag: "rgb(var(--teal))",
};

export const REFRESH_MS = 15_000;

export function useOverviewActivity(organizationId: string | null, days: number, live = true) {
  return useQuery({
    queryKey: ["overview-activity", organizationId, days],
    queryFn: async () =>
      (
        await apiClient.get<OverviewActivityOut>("/overview/activity", {
          params: { organization_id: organizationId, days },
        })
      ).data,
    enabled: !!organizationId,
    refetchInterval: live ? REFRESH_MS : false,
    placeholderData: (previous) => previous,
  });
}

export function compactNumber(value: number) {
  return Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(value);
}

export function timeAgo(iso: string, now = Date.now()) {
  const seconds = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `${hours}h ago`;
  return `${Math.round(hours / 24)}d ago`;
}
