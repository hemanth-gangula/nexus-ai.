"use client";

import { BarChart3, Bell, BrainCircuit, ClipboardCheck, FileDown, Sparkles, Wand2, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

export const DATASET_LINKS: { path: string; label: string; testId: string; icon: LucideIcon }[] = [
  { path: "profile", label: "Profile", testId: "view-profile-link", icon: ClipboardCheck },
  { path: "etl", label: "Clean / Transform", testId: "view-etl-link", icon: Wand2 },
  { path: "analytics", label: "Analytics", testId: "view-analytics-link", icon: BarChart3 },
  { path: "ml", label: "ML", testId: "view-ml-link", icon: BrainCircuit },
  { path: "ai", label: "Ask AI", testId: "view-ai-link", icon: Sparkles },
  { path: "reports", label: "Reports", testId: "view-reports-link", icon: FileDown },
  { path: "alerts", label: "Alerts", testId: "view-alerts-link", icon: Bell },
];

export function DatasetTabs({ datasetId }: { datasetId: string }) {
  const pathname = usePathname();
  return (
    <nav className="-mb-px flex gap-1 overflow-x-auto [scrollbar-width:none]" aria-label="Dataset sections">
      {DATASET_LINKS.map(({ path, label, icon: Icon }) => {
        const href = `/dashboard/datasets/${datasetId}/${path}`;
        const active = pathname === href;
        return (
          <Link
            key={path}
            href={href}
            aria-current={active ? "page" : undefined}
            className={`flex shrink-0 items-center gap-2 border-b-2 px-3 py-2.5 text-sm transition-colors ${
              active
                ? "border-primary font-medium text-foreground"
                : "border-transparent text-muted-foreground hover:border-border hover:text-foreground"
            }`}
          >
            <Icon className="h-4 w-4" />
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
