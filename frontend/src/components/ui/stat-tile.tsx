import type { LucideIcon } from "lucide-react";

export function StatTile({
  label,
  value,
  sub,
  icon: Icon,
  testId,
}: {
  label: string;
  value: string;
  sub?: string;
  icon?: LucideIcon;
  testId?: string;
}) {
  return (
    <div className="card-pad" data-testid={testId}>
      <div className="flex items-center justify-between gap-2">
        <div className="text-xs font-medium text-muted-foreground">{label}</div>
        {Icon && <Icon className="h-4 w-4 text-muted-foreground/70" aria-hidden />}
      </div>
      <div className="mt-2 text-2xl font-semibold tabular-nums" data-testid={testId ? `${testId}-value` : undefined}>
        {value}
      </div>
      {sub && <div className="mt-1 truncate text-xs text-muted-foreground">{sub}</div>}
    </div>
  );
}
