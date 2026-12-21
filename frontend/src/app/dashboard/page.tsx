"use client";

import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Bot,
  Check,
  Copy,
  Database,
  FileText,
  Upload,
  Workflow,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { BarChart, Donut, Ring, Sparkline } from "@/components/ui/charts";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { apiClient } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { KIND_COLOR, KIND_LABEL, REFRESH_MS, compactNumber, timeAgo, useOverviewActivity } from "@/lib/overview";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { DatasetOut } from "@/types/dataset";
import type { MemberOut } from "@/types/organizations";
import type { OverviewActivityOut, OverviewKind, OverviewMetric } from "@/types/overview";
import type { DocumentOut } from "@/types/rag";

const ACTIONS: { href: string; title: string; text: string; icon: LucideIcon }[] = [
  { href: "/dashboard/datasets", title: "Upload a dataset", text: "CSV or Excel, profiled automatically", icon: Upload },
  { href: "/dashboard/agents", title: "Ask the AI agents", text: "Plan, query and report in one go", icon: Bot },
  { href: "/dashboard/documents", title: "Ask your documents", text: "Answers with cited sources", icon: FileText },
  { href: "/dashboard/automation", title: "Automate a workflow", text: "Trigger n8n with approvals", icon: Workflow },
];

const RANGES = [
  { days: 1, label: "24h" },
  { days: 7, label: "7 days" },
  { days: 30, label: "30 days" },
];

const KINDS: OverviewKind[] = ["nl_sql", "agents", "rag"];

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

export default function DashboardOverviewPage() {
  const user = useAuthStore((s) => s.user);
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const membership = useActiveMembership();
  const isAdmin = roleAtLeast(membership?.role, "admin");
  const [days, setDays] = useState(7);
  const params = { params: { organization_id: organizationId } };

  const datasets = useQuery({
    queryKey: ["datasets", organizationId],
    queryFn: async () => (await apiClient.get<DatasetOut[]>("/ingestion/datasets", params)).data,
    enabled: !!organizationId,
  });
  const documents = useQuery({
    queryKey: ["rag-documents", organizationId],
    queryFn: async () => (await apiClient.get<DocumentOut[]>("/rag/documents", params)).data,
    enabled: !!organizationId,
  });
  const members = useQuery({
    queryKey: ["members", organizationId],
    queryFn: async () => (await apiClient.get<MemberOut[]>(`/organizations/${organizationId}/members`)).data,
    enabled: !!organizationId,
  });
  const health = useQuery({
    queryKey: ["health"],
    queryFn: async () => (await apiClient.get<{ groq_configured: boolean }>("/health")).data,
    staleTime: 60_000,
  });
  const activity = useOverviewActivity(organizationId, days);
  const month = useOverviewActivity(organizationId, 30, false);

  const totalRows = datasets.data?.reduce((sum, d) => sum + (d.row_count ?? 0), 0) ?? 0;
  const recent = [...(datasets.data ?? [])].sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, 5);
  const loading = datasets.isLoading || documents.isLoading || members.isLoading;

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow={membership?.organization_name}
        title={
          <span data-testid="dashboard-heading">
            {greeting()}
            {user?.full_name ? (
              <>
                , <em className="accent-word">{user.full_name}</em>
              </>
            ) : (
              ""
            )}
          </span>
        }
        description="Here's what's happening in your workspace."
        actions={
          <>
            <Link href="/dashboard/agents" className="btn-secondary">
              <Bot className="h-4 w-4" /> Ask the AI agents
            </Link>
            <Link href="/dashboard/datasets" className="btn-primary">
              <Upload className="h-4 w-4" /> Upload data
            </Link>
          </>
        }
      />

      {health.data && !health.data.groq_configured && (
        <div className="-mt-2 flex items-center gap-3 rounded-xl border border-warning/30 bg-warning/10 px-4 py-3 text-sm" role="status" data-testid="ai-offline-notice">
          <AlertTriangle className="h-4 w-4 shrink-0 text-warning" />
          <span className="flex-1">
            <span className="font-medium">AI answers are turned off.</span>{" "}
            <span className="text-muted-foreground">No AI model key is configured on the server, so questions, agents and document Q&amp;A are unavailable.</span>
          </span>
        </div>
      )}

      {!loading && (
        <GettingStarted
          steps={[
            { done: (datasets.data?.length ?? 0) > 0, title: "Upload a dataset", href: "/dashboard/datasets" },
            { done: (documents.data?.length ?? 0) > 0, title: "Add a document", href: "/dashboard/documents" },
            { done: (members.data?.length ?? 0) > 1, title: "Invite a teammate", href: "/dashboard/team" },
          ]}
        />
      )}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
        <WorkspaceCard
          rate={month.data?.metrics.success_rate.current ?? null}
          requests={month.data?.metrics.ai_requests.current ?? 0}
          stats={[
            { label: "Datasets", value: datasets.isLoading ? "…" : String(datasets.data?.length ?? 0), testId: "overview-datasets" },
            { label: "Rows", value: datasets.isLoading ? "…" : compactNumber(totalRows) },
            { label: "Documents", value: documents.isLoading ? "…" : String(documents.data?.length ?? 0) },
            { label: "Members", value: members.isLoading ? "…" : String(members.data?.length ?? 0) },
          ]}
          role={membership?.role}
        />
        <AccessCard organizationId={organizationId} online={health.data?.groq_configured} />
      </div>

      <section className="space-y-4" data-testid="activity">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <h2 className="text-lg font-semibold">Activity</h2>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-success/25 bg-success/10 px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-success" title={`Refreshes every ${REFRESH_MS / 1000} seconds`}>
              <span className="status-dot" /> Live
            </span>
          </div>
          <div className="inline-flex rounded-lg border border-border bg-card/70 p-0.5" role="tablist" aria-label="Time range">
            {RANGES.map((r) => (
              <button
                key={r.days}
                role="tab"
                aria-selected={days === r.days}
                onClick={() => setDays(r.days)}
                data-testid={`range-${r.days}`}
                className={`rounded-md px-3 py-1 text-xs font-medium transition-colors ${
                  days === r.days ? "bg-accent text-foreground shadow-[inset_0_0_0_1px_rgb(var(--border))]" : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {r.label}
              </button>
            ))}
          </div>
        </div>

        <ActivityMetrics data={activity.data} loading={activity.isLoading} />

        <div className="grid gap-4 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
          <ActivityChart data={activity.data} />
          <KindBreakdown data={activity.data} />
        </div>

        <div className="grid gap-4 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
          <RecentRequests data={activity.data} isAdmin={isAdmin} />
          <RecentDatasets datasets={recent} loading={datasets.isLoading} />
        </div>
      </section>

      <section className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {ACTIONS.map(({ href, title, text, icon: Icon }) => (
          <Link key={href} href={href} className="card card-hover group flex items-center gap-3 p-3.5">
            <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-primary/20 bg-primary/10 text-primary">
              <Icon className="h-[18px] w-[18px]" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-medium">{title}</span>
              <span className="block truncate text-xs text-muted-foreground">{text}</span>
            </span>
            <ArrowRight className="h-4 w-4 shrink-0 text-muted-foreground transition group-hover:translate-x-0.5 group-hover:text-primary" />
          </Link>
        ))}
      </section>
    </div>
  );
}

function WorkspaceCard({
  rate,
  requests,
  stats,
  role,
}: {
  rate: number | null;
  requests: number;
  stats: { label: string; value: string; testId?: string }[];
  role?: string;
}) {
  return (
    <section className="card relative overflow-hidden p-5">
      <div aria-hidden className="pointer-events-none absolute -right-16 -top-20 h-56 w-56 rounded-full bg-primary/15 blur-3xl" />
      <div aria-hidden className="pointer-events-none absolute -bottom-24 left-1/3 h-48 w-48 rounded-full bg-teal/10 blur-3xl" />
      <div className="relative flex flex-wrap items-center gap-2">
        <span className="pill">Workspace</span>
        {role && <span className="pill capitalize">{role}</span>}
      </div>
      <div className="relative mt-5 flex items-center gap-5">
        <Ring value={rate}>
          <span className="text-lg font-semibold tabular-nums">{rate === null ? "—" : `${Math.round(rate)}%`}</span>
        </Ring>
        <div className="min-w-0">
          <div className="font-mono text-[11px] uppercase tracking-[0.12em] text-muted-foreground">AI answered · last 30 days</div>
          <div className="mt-1 text-3xl font-semibold tabular-nums tracking-tight">
            {requests.toLocaleString()} <span className="text-base font-normal text-muted-foreground">AI requests</span>
          </div>
          <div className="mt-1 text-sm text-muted-foreground">
            {requests === 0 ? "Ask a question about a dataset or document to get started." : "Share of questions that got an answer."}
          </div>
        </div>
      </div>
      <div className="relative mt-5 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {stats.map((s) => (
          <div key={s.label} className="rounded-lg border border-border bg-background/50 px-3 py-2.5" data-testid={s.testId}>
            <div className="font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground">{s.label}</div>
            <div className="mt-1 text-lg font-semibold tabular-nums" data-testid={s.testId ? `${s.testId}-value` : undefined}>
              {s.value}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

function CopyField({ label, value, testId }: { label: string; value: string; testId?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div>
      <div className="mb-1 font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground">{label}</div>
      <div className="flex items-center gap-2 rounded-lg border border-border bg-background/60 py-1.5 pl-3 pr-1.5">
        <code className="min-w-0 flex-1 truncate font-mono text-xs" data-testid={testId}>
          {value}
        </code>
        <button
          type="button"
          className="btn-ghost h-7 w-7 shrink-0 px-0"
          aria-label={`Copy ${label}`}
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(value);
              setCopied(true);
              setTimeout(() => setCopied(false), 1500);
            } catch {
              toast.error("Couldn't copy to the clipboard");
            }
          }}
        >
          {copied ? <Check className="h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}
        </button>
      </div>
    </div>
  );
}

function AccessCard({ organizationId, online }: { organizationId: string | null; online?: boolean }) {
  const apiBase = apiClient.defaults.baseURL ?? "";
  return (
    <section className="card flex flex-col p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="font-semibold">API access</h2>
          <p className="text-xs text-muted-foreground">Use the REST API with your sign-in token</p>
        </div>
        {online !== undefined && (
          <span className={online ? "badge-success" : "badge-warning"}>
            {online ? <span className="status-dot" /> : null} {online ? "AI online" : "AI offline"}
          </span>
        )}
      </div>
      <div className="mt-4 space-y-3">
        <CopyField label="Base URL" value={apiBase} />
        <CopyField label="Organization ID" value={organizationId ?? ""} testId="organization-id" />
      </div>
      <a href={apiBase.replace(/\/api\/v1\/?$/, "") + "/docs"} target="_blank" rel="noreferrer" className="link mt-auto inline-flex items-center gap-1 pt-4 text-sm">
        API reference <ArrowUpRight className="h-3.5 w-3.5" />
      </a>
    </section>
  );
}

function change(metric: OverviewMetric, kind: "percent" | "points") {
  const { current, previous } = metric;
  if (current === null || previous === null) return null;
  if (kind === "points") return { value: current - previous, text: `${Math.abs(current - previous).toFixed(1)} pts` };
  if (previous === 0) return current === 0 ? { value: 0, text: "0%" } : { value: 1, text: "new" };
  const pct = ((current - previous) / previous) * 100;
  return { value: pct, text: `${Math.abs(pct).toFixed(pct >= 100 ? 0 : 1)}%` };
}

function ActivityMetrics({ data, loading }: { data?: OverviewActivityOut; loading: boolean }) {
  const series = data?.series ?? [];
  const cards: { key: string; label: string; value: string; metric?: OverviewMetric; kind: "percent" | "points"; spark: number[]; color: string; suffix?: string }[] = [
    {
      key: "requests",
      label: "AI requests",
      value: (data?.metrics.ai_requests.current ?? 0).toLocaleString(),
      metric: data?.metrics.ai_requests,
      kind: "percent",
      spark: series.map((b) => b.nl_sql + b.agents + b.rag),
      color: "rgb(var(--primary))",
    },
    {
      key: "success",
      label: "Answered",
      value: data?.metrics.success_rate.current == null ? "—" : String(data.metrics.success_rate.current),
      suffix: data?.metrics.success_rate.current == null ? undefined : "%",
      metric: data?.metrics.success_rate,
      kind: "points",
      spark: series.map((b) => {
        const total = b.nl_sql + b.agents + b.rag;
        return total ? (b.answered / total) * 100 : 0;
      }),
      color: "rgb(var(--success))",
    },
    {
      key: "tokens",
      label: "Tokens used",
      value: compactNumber(data?.metrics.tokens.current ?? 0),
      metric: data?.metrics.tokens,
      kind: "percent",
      spark: series.map((b) => b.tokens),
      color: "rgb(var(--sky))",
    },
    {
      key: "uploads",
      label: "Files added",
      value: (data?.metrics.uploads.current ?? 0).toLocaleString(),
      metric: data?.metrics.uploads,
      kind: "percent",
      spark: series.map((b) => b.uploads),
      color: "rgb(var(--teal))",
    },
  ];
  return (
    <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
      {cards.map((c) => {
        const delta = c.metric ? change(c.metric, c.kind) : null;
        const up = (delta?.value ?? 0) > 0;
        const flat = !delta || delta.value === 0;
        return (
          <div key={c.key} className="card relative overflow-hidden p-4 pb-12" data-testid={`metric-${c.key}`}>
            <div className="font-mono text-[11px] uppercase tracking-[0.08em] text-muted-foreground">{c.label}</div>
            <div className="mt-2 text-2xl font-semibold tabular-nums tracking-tight sm:text-3xl" data-testid={`metric-${c.key}-value`}>
              {loading ? "…" : c.value}
              {c.suffix && <span className="ml-0.5 text-base text-muted-foreground">{c.suffix}</span>}
            </div>
            <div className={`mt-1 flex items-center gap-1 text-xs ${flat ? "text-muted-foreground" : up ? "text-success" : "text-danger"}`}>
              {!flat && (up ? <ArrowUpRight className="h-3.5 w-3.5" /> : <ArrowDownRight className="h-3.5 w-3.5" />)}
              {delta ? (
                <>
                  <span className="tabular-nums">{delta.text}</span>
                  <span className="text-muted-foreground">vs previous</span>
                </>
              ) : (
                <span>no earlier data</span>
              )}
            </div>
            <Sparkline values={c.spark} color={c.color} className="absolute inset-x-0 bottom-0 h-10 w-full" />
          </div>
        );
      })}
    </div>
  );
}

type ChartTab = "requests" | "tokens" | "uploads";

function bucketLabel(iso: string, bucket: "hour" | "day") {
  const d = new Date(iso);
  return bucket === "hour"
    ? d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function ActivityChart({ data }: { data?: OverviewActivityOut }) {
  const [tab, setTab] = useState<ChartTab>("requests");
  const series = data?.series ?? [];
  const labels = series.map((b) => bucketLabel(b.start, data?.bucket ?? "day"));
  const bars =
    tab === "requests"
      ? KINDS.map((k) => ({ key: k, label: KIND_LABEL[k], color: KIND_COLOR[k], values: series.map((b) => b[k]) }))
      : tab === "tokens"
        ? [{ key: "tokens", label: "Tokens", color: "rgb(var(--sky))", values: series.map((b) => b.tokens) }]
        : [{ key: "uploads", label: "Files added", color: "rgb(var(--teal))", values: series.map((b) => b.uploads) }];
  return (
    <section className="card p-5" data-testid="activity-chart">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold">Usage over time</h3>
          <p className="text-xs text-muted-foreground">
            {data?.bucket === "hour" ? "Last 24 hours, hourly" : `Last ${data?.days ?? 7} days, daily`}
          </p>
        </div>
        <div className="inline-flex rounded-lg border border-border bg-background/50 p-0.5">
          {(["requests", "tokens", "uploads"] as ChartTab[]).map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              aria-pressed={tab === t}
              className={`rounded-md px-2.5 py-1 text-xs capitalize transition-colors ${
                tab === t ? "bg-accent text-foreground" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {t === "uploads" ? "Files" : t}
            </button>
          ))}
        </div>
      </div>
      <BarChart labels={labels} series={bars} format={(v) => compactNumber(v)} />
      {tab === "requests" && (
        <div className="mt-3 flex flex-wrap gap-4 text-xs text-muted-foreground">
          {KINDS.map((k) => (
            <span key={k} className="flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-sm" style={{ background: KIND_COLOR[k] }} />
              {KIND_LABEL[k]}
            </span>
          ))}
        </div>
      )}
    </section>
  );
}

function KindBreakdown({ data }: { data?: OverviewActivityOut }) {
  const total = KINDS.reduce((s, k) => s + (data?.by_kind[k] ?? 0), 0);
  return (
    <section className="card p-5" data-testid="kind-breakdown">
      <h3 className="font-semibold">AI requests by type</h3>
      <p className="text-xs text-muted-foreground">Share of requests in this range</p>
      <div className="mt-5 flex flex-col items-center gap-5 sm:flex-row lg:flex-col xl:flex-row">
        <Donut parts={KINDS.map((k) => ({ value: data?.by_kind[k] ?? 0, color: KIND_COLOR[k] }))}>
          <span className="text-2xl font-semibold tabular-nums">{compactNumber(total)}</span>
          <span className="text-[11px] text-muted-foreground">requests</span>
        </Donut>
        <ul className="w-full flex-1 space-y-3">
          {KINDS.map((k) => {
            const n = data?.by_kind[k] ?? 0;
            const pct = total ? (n / total) * 100 : 0;
            return (
              <li key={k}>
                <div className="flex items-center justify-between text-sm">
                  <span className="flex items-center gap-2">
                    <span className="h-2 w-2 rounded-full" style={{ background: KIND_COLOR[k] }} />
                    {KIND_LABEL[k]}
                  </span>
                  <span className="font-mono text-xs tabular-nums text-muted-foreground">{n.toLocaleString()}</span>
                </div>
                <div className="mt-1.5 h-1 rounded-full bg-foreground/10">
                  <div className="h-1 rounded-full transition-all" style={{ width: `${pct}%`, background: KIND_COLOR[k] }} />
                </div>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}

function outcomeBadge(outcome: string) {
  const cls = outcome === "answered" ? "badge-success" : outcome === "blocked" || outcome === "no_documents" ? "badge-warning" : "badge-danger";
  return <span className={`${cls} font-mono text-[10px]`}>{outcome.replaceAll("_", " ")}</span>;
}

function RecentRequests({ data, isAdmin }: { data?: OverviewActivityOut; isAdmin: boolean }) {
  const rows = data?.recent ?? [];
  return (
    <section className="card overflow-hidden" data-testid="recent-requests">
      <div className="flex items-start justify-between gap-3 p-5 pb-3">
        <div>
          <h3 className="font-semibold">Recent AI requests</h3>
          <p className="text-xs text-muted-foreground">Updates every {REFRESH_MS / 1000} seconds</p>
        </div>
        {isAdmin && (
          <Link href="/dashboard/ai-observability" className="link inline-flex items-center gap-1 text-sm">
            All logs <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        )}
      </div>
      {rows.length === 0 ? (
        <div className="px-5 pb-6 text-sm text-muted-foreground">No AI requests in this range yet.</div>
      ) : (
        <div className="overflow-x-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th>Time</th>
                <th>Type</th>
                <th>Dataset</th>
                <th className="text-right">Tokens</th>
                <th className="text-right">Latency</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody className="font-mono text-xs">
              {rows.map((r) => (
                <tr key={r.id} data-testid="recent-request-row">
                  <td className="whitespace-nowrap text-muted-foreground">
                    {timeAgo(r.created_at)}
                    {r.mine && <span className="ml-1.5 rounded bg-primary/15 px-1 py-px font-sans text-[10px] text-primary">you</span>}
                  </td>
                  <td className="whitespace-nowrap">
                    <span className="inline-flex items-center gap-1.5">
                      <span className="h-1.5 w-1.5 rounded-full" style={{ background: KIND_COLOR[r.kind] }} />
                      {KIND_LABEL[r.kind]}
                    </span>
                  </td>
                  <td className="max-w-[160px] truncate text-muted-foreground">{r.dataset_name ?? "—"}</td>
                  <td className="text-right tabular-nums">{r.total_tokens?.toLocaleString() ?? "—"}</td>
                  <td className="text-right tabular-nums">{(r.latency_ms / 1000).toFixed(1)}s</td>
                  <td>{outcomeBadge(r.outcome)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function RecentDatasets({ datasets, loading }: { datasets: DatasetOut[]; loading: boolean }) {
  return (
    <section className="card flex flex-col p-5">
      <div className="mb-3 flex items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold">Recent datasets</h3>
          <p className="text-xs text-muted-foreground">Latest uploads</p>
        </div>
        <Link href="/dashboard/datasets" className="link text-sm">
          View all
        </Link>
      </div>
      {loading ? (
        <div className="h-32 animate-pulse rounded-lg bg-muted/40" />
      ) : datasets.length === 0 ? (
        <EmptyState
          icon={Database}
          title="No datasets yet"
          description="Upload a CSV or Excel file to profile it and ask questions."
          action={
            <Link href="/dashboard/datasets" className="btn-primary btn-sm">
              Upload your first dataset
            </Link>
          }
        />
      ) : (
        <ul className="-mx-2 space-y-0.5">
          {datasets.map((d) => (
            <li key={d.id}>
              <Link href={`/dashboard/datasets/${d.id}/analytics`} className="group flex items-center gap-3 rounded-lg px-2 py-2 hover:bg-accent/60">
                <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border bg-background/60">
                  <Database className="h-3.5 w-3.5 text-primary" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium">{d.name}</span>
                  <span className="block font-mono text-[11px] text-muted-foreground">
                    {d.row_count.toLocaleString()} rows · {d.column_count} cols
                  </span>
                </span>
                <span className={d.status === "ready" ? "badge-success" : d.status === "failed" ? "badge-danger" : "badge-warning"}>{d.status}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** First-run checklist, from real workspace counts. Hidden once all steps are done. */
function GettingStarted({ steps }: { steps: { done: boolean; title: string; href: string }[] }) {
  const done = steps.filter((s) => s.done).length;
  if (done === steps.length) return null;
  return (
    <section className="card relative overflow-hidden p-5" data-testid="getting-started">
      <div aria-hidden className="bg-grid pointer-events-none absolute inset-0 opacity-60 [mask-image:linear-gradient(to_left,black,transparent_70%)]" />
      <div className="relative flex flex-col gap-4">
        <div className="flex items-center gap-4">
          <div className="eyebrow-plain whitespace-nowrap">Get started · {done} of {steps.length} done</div>
          <div className="h-1 flex-1 rounded-full bg-foreground/10">
            <div
              className="h-1 rounded-full bg-gradient-to-r from-primary to-teal transition-all"
              style={{ width: `${(done / steps.length) * 100}%` }}
            />
          </div>
        </div>
        <ol className="grid gap-2 sm:grid-cols-3">
          {steps.map((s, i) => (
            <li key={s.title}>
              <Link
                href={s.href}
                className={`flex items-center gap-2.5 rounded-lg border px-3 py-2.5 text-sm transition-colors ${
                  s.done
                    ? "border-success/25 bg-success/10 text-foreground/70"
                    : "border-border bg-background/60 hover:border-primary/40"
                }`}
              >
                <span
                  className={`inline-flex h-5 w-5 items-center justify-center rounded-full font-mono text-[10px] ${
                    s.done ? "bg-success/20 text-success" : "border border-border text-muted-foreground"
                  }`}
                >
                  {s.done ? <Check className="h-3 w-3" /> : i + 1}
                </span>
                <span className={s.done ? "line-through decoration-foreground/30" : ""}>{s.title}</span>
              </Link>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
