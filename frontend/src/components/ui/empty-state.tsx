import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
  testId,
}: {
  icon: LucideIcon;
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  testId?: string;
}) {
  return (
    <div
      className="relative flex flex-col items-center justify-center overflow-hidden rounded-xl border border-dashed border-border bg-card/40 px-6 py-14 text-center"
      data-testid={testId}
    >
      <div aria-hidden className="bg-dots pointer-events-none absolute inset-0 opacity-50 [mask-image:radial-gradient(60%_70%_at_50%_40%,black,transparent)]" />
      <span className="relative mb-4 inline-flex h-12 w-12 items-center justify-center rounded-xl border border-primary/25 bg-primary/10 text-primary shadow-[0_0_30px_-6px_rgb(var(--primary)/0.5)]">
        <Icon className="h-5 w-5" />
      </span>
      <div className="relative text-[15px] font-medium">{title}</div>
      {description && <p className="relative mt-1.5 max-w-sm text-sm text-muted-foreground">{description}</p>}
      {action && <div className="relative mt-5">{action}</div>}
    </div>
  );
}
