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
    <div className="card group relative overflow-hidden p-5" data-testid={testId}>
      <div
        aria-hidden
        className="pointer-events-none absolute -right-10 -top-10 h-28 w-28 rounded-full bg-primary/10 blur-2xl transition-opacity group-hover:opacity-100 dark:opacity-70"
      />
      <div className="relative flex items-center justify-between gap-2">
        <div className="truncate font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-muted-foreground">{label}</div>
        {Icon && (
          <span className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-border bg-background/60">
            <Icon className="h-3.5 w-3.5 text-primary" aria-hidden />
          </span>
        )}
      </div>
      <div className="relative mt-3 text-3xl font-semibold tabular-nums tracking-tight" data-testid={testId ? `${testId}-value` : undefined}>
        {value}
      </div>
      {sub && <div className="relative mt-1 truncate text-xs text-muted-foreground">{sub}</div>}
    </div>
  );
}
