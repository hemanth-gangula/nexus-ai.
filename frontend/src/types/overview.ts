export type OverviewKind = "nl_sql" | "agents" | "rag";

export type OverviewMetric = { current: number | null; previous: number | null };

export type OverviewBucket = {
  start: string;
  nl_sql: number;
  agents: number;
  rag: number;
  tokens: number;
  answered: number;
  uploads: number;
};

export type OverviewRecent = {
  id: string;
  created_at: string;
  kind: OverviewKind;
  outcome: string;
  latency_ms: number;
  total_tokens: number | null;
  dataset_name: string | null;
  mine: boolean;
};

export type OverviewActivityOut = {
  days: number;
  bucket: "hour" | "day";
  metrics: {
    ai_requests: OverviewMetric;
    success_rate: OverviewMetric;
    tokens: OverviewMetric;
    uploads: OverviewMetric;
  };
  by_kind: Record<OverviewKind, number>;
  series: OverviewBucket[];
  recent: OverviewRecent[];
};
