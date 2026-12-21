"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Bot, Check, Database, FileText, Rows3, Sparkles, Upload, Users, Workflow, type LucideIcon } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader, SectionTitle } from "@/components/ui/page-header";
import { StatTile } from "@/components/ui/stat-tile";
import { apiClient } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { useActiveMembership } from "@/lib/roles";
import type { DatasetOut } from "@/types/dataset";
import type { MemberOut } from "@/types/organizations";
import type { DocumentOut } from "@/types/rag";

const ACTIONS: { href: string; title: string; text: string; icon: LucideIcon }[] = [
  { href: "/dashboard/datasets", title: "Upload a dataset", text: "CSV or Excel, profiled automatically", icon: Upload },
  { href: "/dashboard/agents", title: "Ask the AI agents", text: "Plan, query and report in one go", icon: Bot },
  { href: "/dashboard/documents", title: "Ask your documents", text: "Answers with cited sources", icon: FileText },
  { href: "/dashboard/automation", title: "Automate a workflow", text: "Trigger n8n with approvals", icon: Workflow },
];

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

export default function DashboardOverviewPage() {
  const user = useAuthStore((s) => s.user);
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const membership = useActiveMembership();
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

  const count = (q: { data?: unknown[]; isLoading: boolean }) => (q.isLoading ? "…" : String(q.data?.length ?? 0));
  const totalRows = datasets.data?.reduce((sum, d) => sum + (d.row_count ?? 0), 0) ?? 0;
  const recent = [...(datasets.data ?? [])].sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, 5);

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
        description={
          user?.memberships.length
            ? `You belong to ${user.memberships.length} organization${user.memberships.length > 1 ? "s" : ""}. Here's what's in this workspace.`
            : "No organization memberships found."
        }
        actions={
          <Link href="/dashboard/datasets" className="btn-primary">
            <Upload className="h-4 w-4" /> Upload data
          </Link>
        }
      />

      {!datasets.isLoading && !documents.isLoading && !members.isLoading && (
        <GettingStarted
          steps={[
            { done: (datasets.data?.length ?? 0) > 0, title: "Upload a dataset", href: "/dashboard/datasets" },
            { done: (documents.data?.length ?? 0) > 0, title: "Add a document", href: "/dashboard/documents" },
            { done: (members.data?.length ?? 0) > 1, title: "Invite a teammate", href: "/dashboard/team" },
          ]}
        />
      )}

      <section className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatTile label="Datasets" value={count(datasets)} sub="uploaded files" icon={Database} testId="overview-datasets" />
        <StatTile
          label="Rows"
          value={datasets.isLoading ? "…" : totalRows.toLocaleString()}
          sub="across all datasets"
          icon={Rows3}
        />
        <StatTile label="Documents" value={count(documents)} sub="searchable with AI" icon={FileText} />
        <StatTile label="Members" value={count(members)} sub={`your role: ${membership?.role ?? "—"}`} icon={Users} />
      </section>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <section>
          <SectionTitle
            actions={
              <Link href="/dashboard/datasets" className="link text-sm">
                View all
              </Link>
            }
          >
            Recent datasets
          </SectionTitle>
          {datasets.isLoading ? (
            <div className="card h-40 animate-pulse bg-muted/40" />
          ) : recent.length === 0 ? (
            <EmptyState
              icon={Database}
              title="No datasets yet"
              description="Upload a CSV or Excel file to profile it, compute KPIs, forecast and ask questions."
              action={
                <Link href="/dashboard/datasets" className="btn-primary btn-sm">
                  Upload your first dataset
                </Link>
              }
            />
          ) : (
            <div className="card overflow-hidden">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th className="text-right">Rows</th>
                    <th className="text-right">Columns</th>
                    <th>Status</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {recent.map((d) => (
                    <tr key={d.id}>
                      <td className="font-medium">{d.name}</td>
                      <td className="text-right tabular-nums">{d.row_count.toLocaleString()}</td>
                      <td className="text-right tabular-nums">{d.column_count}</td>
                      <td>
                        <span
                          className={
                            d.status === "ready" ? "badge-success" : d.status === "failed" ? "badge-danger" : "badge-warning"
                          }
                        >
                          {d.status}
                        </span>
                      </td>
                      <td className="text-right">
                        <Link href={`/dashboard/datasets/${d.id}/analytics`} className="link text-xs">
                          Analyze
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section>
          <SectionTitle>Quick actions</SectionTitle>
          <div className="space-y-2">
            {ACTIONS.map(({ href, title, text, icon: Icon }) => (
              <Link key={href} href={href} className="card card-hover group flex items-center gap-3 p-3.5">
                <span className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-primary/20 bg-primary/10 text-primary">
                  <Icon className="h-[18px] w-[18px]" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium">{title}</span>
                  <span className="block truncate text-xs text-muted-foreground">{text}</span>
                </span>
                <ArrowRight className="h-4 w-4 text-muted-foreground transition group-hover:translate-x-0.5 group-hover:text-primary" />
              </Link>
            ))}
          </div>
          <Link
            href="/dashboard/datasets"
            className="relative mt-4 flex items-center gap-3 overflow-hidden rounded-xl border border-primary/25 bg-primary/[0.07] p-4 text-sm text-foreground/80"
          >
            <Sparkles className="h-4 w-4 shrink-0 text-primary" />
            <span>
              Open any dataset and choose <span className="font-medium text-foreground">Ask AI</span> to query it in
              plain English.
            </span>
          </Link>
        </section>
      </div>
    </div>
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
