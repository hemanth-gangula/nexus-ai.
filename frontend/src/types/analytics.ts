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
