import {
  ArrowRight,
  BarChart3,
  Bell,
  Bot,
  Database,
  FileSearch,
  LineChart,
  ShieldCheck,
  Sparkles,
  Workflow,
} from "lucide-react";
import Link from "next/link";

import { Logo } from "@/components/ui/logo";
import { ThemeToggle } from "@/components/ui/theme-toggle";

const FEATURES = [
  {
    icon: Database,
    title: "Data ingestion & quality",
    text: "Upload CSV and Excel files, get automatic profiling and an explainable data-quality score.",
  },
  {
    icon: BarChart3,
    title: "Analytics & KPIs",
    text: "Compute KPIs, group and compare metrics, and turn results into interactive charts.",
  },
  {
    icon: LineChart,
    title: "Forecasting",
    text: "Forecast any metric over time, with the observed history and the forecast shown side by side.",
  },
  {
    icon: Sparkles,
    title: "Ask in plain English",
    text: "Natural-language questions become safe, validated SQL. Every number in an answer is checked against the data.",
  },
  {
    icon: Bot,
    title: "Multi-agent analysis",
    text: "A supervisor plans the work; data, SQL, forecasting and research agents carry it out and report back.",
  },
  {
    icon: FileSearch,
    title: "Document intelligence",
    text: "Search your policies and reports semantically, with cited excerpts you can verify.",
  },
  {
    icon: Bell,
    title: "Alerts & reports",
    text: "Threshold alerts on your metrics and generated PDF reports, ready to share.",
  },
  {
    icon: Workflow,
    title: "Automation",
    text: "Trigger n8n workflows from NEXUS AI, with admin approval for anything that leaves the platform.",
  },
  {
    icon: ShieldCheck,
    title: "Enterprise controls",
    text: "Organizations, roles, invitations, a full audit log, rate limits and AI observability.",
  },
];

export default function LandingPage() {
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-20 border-b border-border/70 bg-background/80 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-6">
          <Logo />
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <Link href="/login" data-testid="nav-login" className="btn-ghost">
              Sign in
            </Link>
            <Link href="/register" data-testid="nav-register" className="btn-primary">
              Get started
            </Link>
          </div>
        </div>
      </header>

      <main>
        <section className="relative overflow-hidden">
          <div
            aria-hidden
            className="pointer-events-none absolute inset-x-0 top-0 h-[520px] opacity-60 dark:opacity-40"
            style={{
              background:
                "radial-gradient(50% 60% at 50% 0%, rgb(var(--primary) / 0.18), transparent 70%)",
            }}
          />
          <div className="relative mx-auto max-w-4xl px-6 pb-20 pt-24 text-center">
            <span className="badge-primary mb-6">
              <Sparkles className="h-3.5 w-3.5" /> AI-powered business intelligence
            </span>
            <h1 className="text-4xl font-semibold leading-[1.1] tracking-tight sm:text-6xl">
              NEXUS AI
              <span className="mt-3 block text-2xl font-medium text-muted-foreground sm:text-3xl">
                From raw data to trusted decisions.
              </span>
            </h1>
            <p className="mx-auto mt-6 max-w-2xl text-base text-muted-foreground sm:text-lg">
              One platform to ingest, analyze, forecast and question your business data, with AI agents that
              do the work and checks that keep their answers honest.
            </p>
            <div className="mt-10 flex flex-wrap items-center justify-center gap-3">
              <Link href="/register" className="btn-primary h-11 px-6 text-[15px]">
                Create your workspace <ArrowRight className="h-4 w-4" />
              </Link>
              <Link href="/login" className="btn-secondary h-11 px-6 text-[15px]">
                Sign in
              </Link>
            </div>
          </div>
        </section>

        <section className="border-t border-border bg-card/40">
          <div className="mx-auto max-w-6xl px-6 py-20">
            <div className="mx-auto mb-12 max-w-2xl text-center">
              <h2 className="text-3xl font-semibold">Everything your data team needs</h2>
              <p className="mt-3 text-muted-foreground">
                Built for organizations: every feature respects roles, and every change is audited.
              </p>
            </div>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {FEATURES.map(({ icon: Icon, title, text }) => (
                <div key={title} className="card-pad transition hover:-translate-y-0.5 hover:shadow-pop">
                  <span className="inline-flex h-9 w-9 items-center justify-center rounded-lg bg-primary/10 text-primary">
                    <Icon className="h-[18px] w-[18px]" />
                  </span>
                  <h3 className="mt-4 font-semibold">{title}</h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{text}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-6 py-20">
          <div className="card flex flex-col items-center gap-6 overflow-hidden px-8 py-12 text-center sm:flex-row sm:text-left">
            <div className="flex-1">
              <h2 className="text-2xl font-semibold">Ready to put your data to work?</h2>
              <p className="mt-2 text-muted-foreground">
                Create an organization, invite your team, and upload your first dataset.
              </p>
            </div>
            <Link href="/register" className="btn-primary h-11 px-6">
              Get started <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </section>
      </main>

      <footer className="border-t border-border">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-2 px-6 py-8 text-sm text-muted-foreground sm:flex-row">
          <Logo />
          <span>Enterprise BI &amp; AI operations platform</span>
        </div>
      </footer>
    </div>
  );
}
