export interface PeriodComparisonOut {
  current_period: string;
  current_value: number;
  previous_period: string;
  previous_value: number;
  growth_rate_percent: number | null;
  trend: "increase" | "decrease" | "flat";
}

export interface ContributorOut {
  group: string;
  previous_value: number;
  current_value: number;
  delta: number;
  pct_change: number | null;
}

export interface KpiResultOut {
  metric_column: string;
  total: number;
  mean: number;
  row_count: number;
  breakdown: Record<string, number> | null;
  period_comparison: PeriodComparisonOut | null;
  top_contributors_to_change: ContributorOut[] | null;
}

export interface ChartOut {
  figure: { data: unknown[]; layout?: Record<string, unknown> };
}

export interface KpiSettings {
  metric_column: string;
  groupby_column?: string | null;
  date_column?: string | null;
}

export interface ChartSettings {
  chart_type: string;
  x?: string | null;
  y?: string | null;
  color?: string | null;
  nbins?: number | null;
  agg?: string | null;
}

export type SavedAnalysisOut = {
  id: string;
  dataset_id: string;
  dataset_name: string;
  name: string;
  note: string;
  created_by_user_id: string;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
  /** Whoever saved it, or an admin, may rename or delete it. */
  can_edit: boolean;
  /** How many dashboards show it; deleting it removes it from them. */
  dashboards: number;
} & ({ kind: "kpi"; settings: KpiSettings } | { kind: "chart"; settings: ChartSettings });

export interface SavedAnalysesOut {
  saved: SavedAnalysisOut[];
  /** Saved on other datasets, but every column they use is in this one too. */
  from_other_datasets: SavedAnalysisOut[];
}
