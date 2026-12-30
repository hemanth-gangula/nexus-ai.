"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  BellRing,
  Bot,
  ChevronRight,
  ChevronsUpDown,
  Database,
  FileChartColumn,
  FileText,
  Home,
  KeyRound,
  LayoutDashboard,
  LayoutGrid,
  LogOut,
  Menu,
  ScrollText,
  Search,
  Settings,
  Users,
  Workflow,
  X,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { CommandMenu } from "@/components/command-menu";
import { DATASET_LINKS } from "@/components/dataset-tabs";
import { NotificationBell } from "@/components/notification-bell";
import { Logo } from "@/components/ui/logo";
import { apiClient, signOut } from "@/lib/api-client";
import { ThemeToggle } from "@/components/ui/theme-toggle";
import { useAuthStore } from "@/lib/auth-store";
import { useOverviewActivity } from "@/lib/overview";
import { refreshCurrentUser, roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { DatasetOut } from "@/types/dataset";
import type { OrgRole } from "@/types/organizations";
import type { DocumentOut } from "@/types/rag";

type NavItem = { href: string; label: string; icon: LucideIcon; minRole?: OrgRole; count?: "datasets" | "documents" };

const NAV_SECTIONS: { title: string; items: NavItem[] }[] = [
  {
    title: "Workspace",
    items: [
      { href: "/dashboard", label: "Overview", icon: LayoutDashboard },
      { href: "/dashboard/datasets", label: "Datasets", icon: Database, count: "datasets" },
      { href: "/dashboard/dashboards", label: "Dashboards", icon: LayoutGrid },
      { href: "/dashboard/documents", label: "Documents", icon: FileText, count: "documents" },
      { href: "/dashboard/reports", label: "Reports", icon: FileChartColumn },
      { href: "/dashboard/alerts", label: "Alerts", icon: BellRing },
    ],
  },
  {
    title: "AI & automation",
    items: [
      { href: "/dashboard/agents", label: "AI Agents", icon: Bot },
      { href: "/dashboard/automation", label: "Automation", icon: Workflow },
      { href: "/dashboard/ai-observability", label: "AI observability", icon: Activity, minRole: "admin" },
    ],
  },
  {
    title: "Organization",
    items: [
      { href: "/dashboard/team", label: "Team", icon: Users },
      { href: "/dashboard/api-keys", label: "API keys", icon: KeyRound, minRole: "admin" },
      { href: "/dashboard/audit", label: "Audit log", icon: ScrollText, minRole: "admin" },
      { href: "/dashboard/account", label: "Account", icon: Settings },
    ],
  },
];

const ALL_ITEMS = NAV_SECTIONS.flatMap((s) => s.items.map((item) => ({ ...item, section: s.title })));

const DATASET_TABS: Record<string, string> = Object.fromEntries(DATASET_LINKS.map((l) => [l.path, l.label]));

function isActive(pathname: string, href: string) {
  return href === "/dashboard" ? pathname === href : pathname === href || pathname.startsWith(`${href}/`);
}

function initials(name: string | null | undefined, email: string | undefined) {
  const source = (name || email || "?").trim();
  const parts = source.split(/[\s@._-]+/).filter(Boolean);
  return ((parts[0]?.[0] ?? "?") + (name ? parts[1]?.[0] ?? "" : "")).toUpperCase();
}

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const queryClient = useQueryClient();
  const hasHydrated = useAuthStore((s) => s.hasHydrated);
  const accessToken = useAuthStore((s) => s.accessToken);
  const user = useAuthStore((s) => s.user);
  const activeOrganizationId = useAuthStore((s) => s.activeOrganizationId);
  const setActiveOrganization = useAuthStore((s) => s.setActiveOrganization);
  const membership = useActiveMembership();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const orgParams = { params: { organization_id: activeOrganizationId } };
  // Same keys as the Datasets/Documents pages: these share one cache entry.
  const datasets = useQuery({
    queryKey: ["datasets", activeOrganizationId],
    queryFn: async () => (await apiClient.get<DatasetOut[]>("/ingestion/datasets", orgParams)).data,
    enabled: !!accessToken && !!activeOrganizationId,
  });
  const documents = useQuery({
    queryKey: ["rag-documents", activeOrganizationId],
    queryFn: async () => (await apiClient.get<DocumentOut[]>("/rag/documents", orgParams)).data,
    enabled: !!accessToken && !!activeOrganizationId,
  });
  const weekly = useOverviewActivity(accessToken ? activeOrganizationId : null, 7, false);
  // Real service status for the header pill (not a decoration).
  const health = useQuery({
    queryKey: ["health"],
    queryFn: async () => (await apiClient.get<{ groq_configured: boolean; database_configured: boolean }>("/health")).data,
    enabled: !!accessToken,
    staleTime: 60_000,
  });

  useEffect(() => {
    if (hasHydrated && !accessToken) {
      router.replace("/login");
    }
  }, [hasHydrated, accessToken, router]);

  // The persisted user (and so the role) can be stale: an admin may have
  // changed it, or removed this user, since the last sign-in.
  useEffect(() => {
    if (hasHydrated && accessToken) {
      void refreshCurrentUser();
    }
  }, [hasHydrated, accessToken]);

  useEffect(() => setMobileOpen(false), [pathname]);

  if (!hasHydrated) {
    return (
      <div className="flex min-h-screen items-center justify-center gap-3 text-sm text-muted-foreground">
        <span className="h-4 w-4 animate-spin rounded-full border-2 border-primary/30 border-t-primary" />
        Loading…
      </div>
    );
  }

  if (!accessToken) {
    return null; // redirect effect above will navigate away
  }

  const memberships = user?.memberships ?? [];
  const current = ALL_ITEMS.filter((i) => isActive(pathname, i.href)).sort((a, b) => b.href.length - a.href.length)[0];
  const visibleItems = ALL_ITEMS.filter((item) => !item.minRole || roleAtLeast(membership?.role, item.minRole));
  const counts = { datasets: datasets.data?.length, documents: documents.data?.length };

  // Breadcrumbs: section › page, plus dataset name › tab inside a dataset.
  const crumbs: { label: string; href?: string }[] = [];
  if (current) {
    crumbs.push({ label: current.section });
    crumbs.push({ label: current.label, href: current.href });
    const match = pathname.match(/^\/dashboard\/datasets\/([^/]+)(?:\/([^/]+))?/);
    if (match) {
      const dataset = datasets.data?.find((d) => d.id === match[1]);
      crumbs.push({ label: dataset?.name ?? "Dataset", href: `/dashboard/datasets/${match[1]}/profile` });
      if (match[2] && DATASET_TABS[match[2]]) crumbs.push({ label: DATASET_TABS[match[2]] });
    }
  }
  const week = weekly.data?.metrics;

  const sidebar = (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center justify-between px-4">
        <Link href="/dashboard">
          <Logo subtitle />
        </Link>
        <button className="btn-ghost h-8 w-8 px-0 lg:hidden" onClick={() => setMobileOpen(false)} aria-label="Close menu">
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="px-3 pb-3">
        <div className="card p-2.5">
          <div className="mb-1.5 flex items-center justify-between px-0.5 font-mono text-[10px] font-medium uppercase tracking-[0.14em] text-muted-foreground">
            Organization
            {membership && (
              <span className="badge-primary px-1.5 py-0 text-[10px] normal-case tracking-normal" data-testid="current-role">
                {membership.role}
              </span>
            )}
          </div>
          {memberships.length > 1 ? (
            <div className="relative">
              <select
                aria-label="Organization"
                data-testid="org-switcher"
                className="input h-8 w-full appearance-none pr-8 text-sm font-medium"
                value={activeOrganizationId ?? ""}
                onChange={(e) => {
                  setActiveOrganization(e.target.value);
                  // Everything cached belongs to the previous organization.
                  queryClient.clear();
                }}
              >
                {memberships.map((m) => (
                  <option key={m.organization_id} value={m.organization_id}>
                    {m.organization_name}
                  </option>
                ))}
              </select>
              <ChevronsUpDown className="pointer-events-none absolute right-2.5 top-2 h-4 w-4 text-muted-foreground" />
            </div>
          ) : (
            <div className="flex items-center gap-2 px-0.5">
              <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-gradient-to-br from-primary/80 to-teal/70 text-[11px] font-semibold text-white">
                {(membership?.organization_name ?? "?").slice(0, 1).toUpperCase()}
              </span>
              <span className="truncate text-sm font-medium" data-testid="org-name">
                {membership?.organization_name}
              </span>
            </div>
          )}
        </div>
      </div>

      <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-2">
        {NAV_SECTIONS.map((section) => {
          const items = section.items.filter((item) => !item.minRole || roleAtLeast(membership?.role, item.minRole));
          if (items.length === 0) return null;
          return (
            <div key={section.title}>
              <div className="mb-1.5 px-3 font-mono text-[10px] font-medium uppercase tracking-[0.14em] text-muted-foreground/80">
                {section.title}
              </div>
              <div className="space-y-0.5">
                {items.map((item) => {
                  const active = current?.href === item.href;
                  const Icon = item.icon;
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      data-testid={`nav-${item.href.split("/").pop()}`}
                      aria-current={active ? "page" : undefined}
                      className={`group relative flex items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors ${
                        active
                          ? "bg-accent font-medium text-foreground shadow-[inset_0_0_0_1px_rgb(var(--border))]"
                          : "text-muted-foreground hover:bg-accent/60 hover:text-foreground"
                      }`}
                    >
                      {active && <span aria-hidden className="absolute -left-3 top-1/2 h-5 w-[3px] -translate-y-1/2 rounded-r bg-primary shadow-[0_0_12px_rgb(var(--primary))]" />}
                      <Icon className={`h-4 w-4 ${active ? "text-primary" : "text-muted-foreground group-hover:text-foreground"}`} />
                      <span className="flex-1">{item.label}</span>
                      {item.count && counts[item.count] !== undefined && counts[item.count]! > 0 && (
                        <span
                          className={`rounded-full px-1.5 py-px font-mono text-[10px] tabular-nums ${
                            active ? "bg-primary/20 text-primary" : "bg-foreground/[0.07] text-muted-foreground"
                          }`}
                        >
                          {counts[item.count]}
                        </span>
                      )}
                    </Link>
                  );
                })}
              </div>
            </div>
          );
        })}
      </nav>

      <div className="border-t border-border p-3">
        {week && (
          <Link href="/dashboard" className="mb-2 block rounded-lg border border-border bg-background/40 p-3 transition-colors hover:border-primary/40" data-testid="sidebar-ai-meter">
            <div className="flex items-center justify-between font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground">
              AI answered · 7d
              <span className="text-foreground">{week.success_rate.current === null ? "—" : `${week.success_rate.current}%`}</span>
            </div>
            <div className="mt-2 h-1.5 rounded-full bg-foreground/10">
              <div
                className="h-1.5 rounded-full bg-gradient-to-r from-primary to-teal transition-all"
                style={{ width: `${week.success_rate.current ?? 0}%` }}
              />
            </div>
            <div className="mt-2 flex justify-between text-[11px] text-muted-foreground">
              <span>{(week.ai_requests.current ?? 0).toLocaleString()} requests</span>
              <span>{(week.tokens.current ?? 0).toLocaleString()} tokens</span>
            </div>
          </Link>
        )}
        <div className="flex items-center gap-3 rounded-md px-2 py-2">
          <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-border bg-gradient-to-br from-primary/25 to-teal/20 text-xs font-semibold text-foreground">
            {initials(user?.full_name, user?.email)}
          </span>
          <div className="min-w-0 flex-1">
            {user?.full_name && <div className="truncate text-sm font-medium">{user.full_name}</div>}
            <div className="truncate text-xs text-muted-foreground" data-testid="current-user-email">
              {user?.email}
            </div>
          </div>
          <button onClick={() => void signOut()} data-testid="logout" className="btn-ghost h-8 w-8 px-0" title="Sign out" aria-label="Sign out">
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="relative min-h-screen bg-background">
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-border bg-sidebar lg:block">{sidebar}</aside>

      {/* Mobile drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-foreground/30 backdrop-blur-sm" onClick={() => setMobileOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 border-r border-border bg-sidebar shadow-pop">{sidebar}</aside>
        </div>
      )}

      <div className="lg:pl-64">
        <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-border/70 bg-background/70 px-4 backdrop-blur-xl sm:px-8">
          <button className="btn-ghost h-9 w-9 px-0 lg:hidden" onClick={() => setMobileOpen(true)} aria-label="Open menu">
            <Menu className="h-5 w-5" />
          </button>
          <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-sm" data-testid="breadcrumbs">
            <Link href="/dashboard" className="hidden text-muted-foreground hover:text-foreground sm:inline" aria-label="Overview">
              <Home className="h-4 w-4" />
            </Link>
            {crumbs.map((crumb, i) => {
              const last = i === crumbs.length - 1;
              return (
                <span key={`${crumb.label}-${i}`} className={`items-center gap-1.5 ${last ? "flex min-w-0" : "hidden md:flex"}`}>
                  <ChevronRight className={`h-3.5 w-3.5 shrink-0 text-muted-foreground/50 ${last ? "hidden sm:block" : ""}`} />
                  {last || !crumb.href ? (
                    <span className={`truncate ${last ? "font-medium text-foreground" : "text-muted-foreground"}`} aria-current={last ? "page" : undefined}>
                      {crumb.label}
                    </span>
                  ) : (
                    <Link href={crumb.href} className="truncate text-muted-foreground hover:text-foreground">
                      {crumb.label}
                    </Link>
                  )}
                </span>
              );
            })}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <button
              type="button"
              onClick={() => setSearchOpen(true)}
              className="hidden h-9 items-center gap-2 rounded-lg border border-border bg-card/70 pl-3 pr-1.5 text-sm text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground md:flex"
              data-testid="open-search"
            >
              <Search className="h-4 w-4" />
              <span className="w-28 text-left">Search…</span>
              <span className="kbd">Ctrl K</span>
            </button>
            <button type="button" onClick={() => setSearchOpen(true)} className="btn-ghost h-9 w-9 px-0 md:hidden" aria-label="Search">
              <Search className="h-4 w-4" />
            </button>
            {health.data && (
              <span
                className="hidden items-center gap-2 rounded-full border border-border bg-card px-3 py-1 font-mono text-[11px] text-muted-foreground sm:inline-flex"
                data-testid="service-status"
                title={health.data.groq_configured ? "Database and AI model are connected" : "AI model not configured: AI answers are disabled"}
              >
                {health.data.groq_configured ? <span className="status-dot" /> : <span className="h-2 w-2 rounded-full bg-warning" />}
                {health.data.groq_configured ? "AI online" : "AI offline"}
              </span>
            )}
            <NotificationBell organizationId={activeOrganizationId} />
            <ThemeToggle />
            <Link href="/dashboard/datasets" className="btn-primary btn-sm hidden sm:inline-flex">
              Upload data
            </Link>
          </div>
        </header>
        <CommandMenu
          open={searchOpen}
          onOpenChange={setSearchOpen}
          organizationId={activeOrganizationId}
          pages={visibleItems.map((i) => ({ href: i.href, label: i.label, icon: i.icon, group: i.section }))}
        />

        <div aria-hidden className="glow-backdrop pointer-events-none fixed inset-x-0 top-0 -z-0 h-[420px] lg:left-64" />
        <main className="relative mx-auto w-full max-w-7xl px-4 py-8 sm:px-8">
          {user && memberships.length === 0 ? (
            <div className="card-pad max-w-lg text-sm text-muted-foreground" data-testid="no-organization">
              You are not a member of any organization anymore. Ask an admin for a new invitation link.
            </div>
          ) : (
            children
          )}
        </main>
      </div>
    </div>
  );
}
