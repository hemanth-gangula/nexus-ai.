import {
  ArrowRight,
  Bell,
  Bot,
  Check,
  FileSearch,
  Gauge,
  LineChart,
  Lock,
  ShieldCheck,
  Sparkles,
  Upload,
  Workflow,
} from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { Logo } from "@/components/ui/logo";
import { ThemeToggle } from "@/components/ui/theme-toggle";

const STACK = [
  "CSV",
  "Excel",
  "PDF",
  "DOCX",
  "PostgreSQL",
  "pgvector",
  "Groq",
  "LangGraph",
  "n8n",
  "Plotly",
  "Prophet-style forecasting",
  "Cross-encoder reranking",
];

const PRINCIPLES = [
  {
    icon: Gauge,
    title: "No fabricated metrics",
    text: "Every number in an AI answer is traced back to the data. Untraceable numbers are flagged, not hidden.",
  },
  {
    icon: Lock,
    title: "Read-only, validated SQL",
    text: "Generated SQL must be a single SELECT on the allowed columns, or it never runs.",
  },
  {
    icon: FileSearch,
    title: "Documents are data, not orders",
    text: "Uploaded text is fenced off from instructions, and answers cite the excerpt behind each claim.",
  },
  {
    icon: ShieldCheck,
    title: "Approval before anything leaves",
    text: "Outbound automations wait for an explicit approval, and every change lands in the audit log.",
  },
];

export default function LandingPage() {
  return (
    <div className="min-h-screen overflow-x-hidden">
      <header className="sticky top-0 z-30 border-b border-border/60 bg-background/70 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-6 px-6">
          <Link href="/" aria-label="NEXUS AI home">
            <Logo />
          </Link>
          <nav className="hidden items-center gap-7 text-sm text-muted-foreground md:flex">
            <a href="#platform" className="transition-colors hover:text-foreground">
              Platform
            </a>
            <a href="#how-it-works" className="transition-colors hover:text-foreground">
              How it works
            </a>
            <a href="#trust" className="transition-colors hover:text-foreground">
              Trust
            </a>
          </nav>
          <div className="flex items-center gap-1.5">
            <ThemeToggle />
            <Link href="/login" data-testid="nav-login" className="btn-ghost hidden sm:inline-flex">
              Sign in
            </Link>
            <Link href="/register" data-testid="nav-register" className="btn-primary">
              Get started
            </Link>
          </div>
        </div>
      </header>

      <main>
        {/* Hero */}
        <section className="relative">
          <div aria-hidden className="glow-backdrop pointer-events-none absolute inset-x-0 top-0 h-[760px]" />
          <div aria-hidden className="bg-dots mask-fade-b pointer-events-none absolute inset-x-0 top-0 h-[620px] opacity-60" />
          <div className="relative mx-auto max-w-6xl px-6 pb-16 pt-20 sm:pt-28">
            <div className="mx-auto max-w-3xl text-center">
              <Link href="/register" className="pill animate-fade-up hover:bg-primary/15">
                <Sparkles className="h-3.5 w-3.5" />
                New: ask your documents, with cited answers
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
              <h1 className="animate-fade-up mt-7 text-5xl font-semibold leading-[1.02] sm:text-7xl" style={{ animationDelay: "60ms" }}>
                Business intelligence
                <br />
                that <em className="accent-word">shows its work.</em>
              </h1>
              <p
                className="animate-fade-up mx-auto mt-6 max-w-2xl text-base leading-relaxed text-muted-foreground sm:text-lg"
                style={{ animationDelay: "120ms" }}
              >
                Upload your data and documents, ask in plain English, and let AI agents profile, query, forecast and
                report. Every answer comes with the SQL, the sources and the checks behind it.
              </p>
              <div className="animate-fade-up mt-9 flex flex-wrap items-center justify-center gap-3" style={{ animationDelay: "180ms" }}>
                <Link href="/register" className="btn-primary btn-lg">
                  Create your workspace <ArrowRight className="h-4 w-4" />
                </Link>
                <Link href="/login" className="btn-secondary btn-lg">
                  Sign in
                </Link>
              </div>
              <ul className="mt-7 flex flex-wrap items-center justify-center gap-x-6 gap-y-2 text-sm text-muted-foreground">
                {["Numbers checked against your data", "Roles & full audit trail", "CSV, Excel, PDF and DOCX"].map((t) => (
                  <li key={t} className="flex items-center gap-1.5">
                    <Check className="h-3.5 w-3.5 text-teal" /> {t}
                  </li>
                ))}
              </ul>
            </div>

            <HeroConsole />
          </div>

          {/* Stack marquee */}
          <div className="relative border-y border-border/60 bg-card/30 py-5">
            <div className="mask-fade-x overflow-hidden">
              <div className="animate-marquee flex w-max gap-3">
                {[...STACK, ...STACK].map((item, i) => (
                  <span key={i} className="chip shrink-0" aria-hidden={i >= STACK.length}>
                    {item}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </section>

        {/* Platform bento */}
        <section id="platform" className="mx-auto max-w-6xl scroll-mt-20 px-6 py-24">
          <SectionHeading
            eyebrow="Platform"
            title={
              <>
                From upload to answer, <em className="accent-word">in one place.</em>
              </>
            }
            text="Ingestion, profiling, analytics, forecasting, AI agents and document search share one workspace, one permission model and one audit trail."
          />

          <div className="mt-12 grid gap-4 md:grid-cols-6">
            <BentoCard
              className="md:col-span-4"
              icon={Sparkles}
              title="Ask in plain English"
              text="Questions become validated, read-only SQL. The answer, the query and the result rows arrive together."
            >
              <div className="window">
                <div className="window-bar">
                  <span className="window-dot" />
                  <span className="window-dot" />
                  <span className="window-dot" />
                  <span className="ml-2 text-[11px] text-muted-foreground">sales_2026.csv</span>
                </div>
                <div className="space-y-1.5 p-4">
                  <div>
                    <span className="text-primary">?</span> Which region had the highest revenue?
                  </div>
                  <div className="text-muted-foreground">
                    <span className="text-sky">SELECT</span> region, <span className="text-sky">SUM</span>(revenue){" "}
                    <span className="text-sky">AS</span> total <span className="text-sky">FROM</span> data{" "}
                    <span className="text-sky">GROUP BY</span> region <span className="text-sky">ORDER BY</span> total{" "}
                    <span className="text-sky">DESC LIMIT</span> 1
                  </div>
                  <div className="text-teal">✓ sql safe · ✓ ran · ✓ numbers traceable</div>
                </div>
              </div>
            </BentoCard>

            <BentoCard className="md:col-span-2" icon={Gauge} title="Explainable data quality" text="A score you can take apart: completeness, validity and uniqueness.">
              <QualityRing />
            </BentoCard>

            <BentoCard className="md:col-span-2" icon={LineChart} title="Forecasting" text="Observed history and the forecast, side by side, with uncertainty.">
              <Sparkline />
            </BentoCard>

            <BentoCard className="md:col-span-2" icon={Bot} title="Multi-agent analysis" text="A supervisor plans; specialists query, analyze and report.">
              <ol className="space-y-1.5 font-mono text-[11.5px]">
                {[
                  ["supervisor", "plan ready", "0.8s"],
                  ["sql_analyst", "query ran", "1.2s"],
                  ["forecasting", "12 periods", "0.4s"],
                  ["reporting", "answer", "2.1s"],
                ].map(([agent, detail, t]) => (
                  <li key={agent} className="flex items-center gap-2 rounded-md border border-border bg-background/50 px-2.5 py-1.5">
                    <span className="h-1.5 w-1.5 rounded-full bg-teal" />
                    <span className="text-foreground/90">{agent}</span>
                    <span className="truncate text-muted-foreground">{detail}</span>
                    <span className="ml-auto text-muted-foreground">{t}</span>
                  </li>
                ))}
              </ol>
            </BentoCard>

            <BentoCard className="md:col-span-2" icon={FileSearch} title="Document Q&A" text="Answers drawn only from your files, every claim cited.">
              <div className="rounded-lg border border-border bg-background/50 p-3 text-[13px] leading-relaxed">
                Q3 revenue was $5.2M, up 12% over Q2
                <Cite n={1} />. Churn held at 3%
                <Cite n={2} />.
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  <span className="chip text-[10.5px]">1 · q3-report.pdf, p.2</span>
                  <span className="chip text-[10.5px]">2 · board-notes.docx</span>
                </div>
              </div>
            </BentoCard>

            <BentoCard className="md:col-span-3" icon={Bell} title="Alerts & reports" text="Threshold and anomaly rules on your metrics, and PDF reports ready to share.">
              <div className="space-y-1.5">
                {[
                  ["revenue < 40,000", "Triggered", "badge-warning"],
                  ["anomaly · orders", "Resolved", "badge-success"],
                  ["churn_rate > 5%", "Watching", "badge-neutral"],
                ].map(([rule, state, cls]) => (
                  <div key={rule} className="flex items-center justify-between rounded-md border border-border bg-background/50 px-3 py-2 font-mono text-xs">
                    <span className="text-foreground/85">{rule}</span>
                    <span className={cls}>{state}</span>
                  </div>
                ))}
              </div>
            </BentoCard>

            <BentoCard className="md:col-span-3" icon={Workflow} title="Automation, with a human in the loop" text="Trigger n8n workflows; anything that leaves the platform waits for approval.">
              <div className="space-y-1.5 font-mono text-xs">
                {[
                  ["dataset.imported", "re-profile", "auto"],
                  ["alert.triggered", "notify #finance", "needs approval"],
                ].map(([event, action, mode]) => (
                  <div key={event} className="flex items-center gap-2 rounded-md border border-border bg-background/50 px-3 py-2">
                    <span className="text-primary">{event}</span>
                    <ArrowRight className="h-3 w-3 text-muted-foreground" />
                    <span className="text-foreground/85">{action}</span>
                    <span className="ml-auto text-muted-foreground">{mode}</span>
                  </div>
                ))}
              </div>
            </BentoCard>
          </div>
        </section>

        {/* How it works */}
        <section id="how-it-works" className="relative scroll-mt-20 border-y border-border/60 bg-card/30">
          <div aria-hidden className="bg-grid mask-fade-b pointer-events-none absolute inset-0 opacity-60" />
          <div className="relative mx-auto max-w-6xl px-6 py-24">
            <SectionHeading
              eyebrow="How it works"
              title={
                <>
                  How NEXUS AI turns a file into <em className="accent-word">a decision.</em>
                </>
              }
            />
            <div className="mt-12 grid gap-4 md:grid-cols-3">
              {[
                { n: "01", icon: Upload, title: "Upload", text: "Drop in CSV, Excel, PDF or DOCX. Schemas are inferred, data is profiled and documents are indexed." },
                { n: "02", icon: Sparkles, title: "Ask", text: "Question your data or your documents in plain English, or hand a broader question to the agent team." },
                { n: "03", icon: ShieldCheck, title: "Act, with evidence", text: "Every answer shows its SQL, sources and automatic checks, so you can trust it before you share it." },
              ].map(({ n, icon: Icon, title, text }) => (
                <div key={n} className="card relative p-6">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs text-muted-foreground">{n}</span>
                    <Icon className="h-4 w-4 text-primary" />
                  </div>
                  <h3 className="mt-8 text-lg font-semibold">{title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-muted-foreground">{text}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Trust */}
        <section id="trust" className="mx-auto max-w-6xl scroll-mt-20 px-6 py-24">
          <div className="grid gap-12 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] lg:items-start">
            <SectionHeading
              align="left"
              eyebrow="Trust"
              title={
                <>
                  Honest answers, <em className="accent-word">by design.</em>
                </>
              }
              text="AI is only useful if you can check it. These guarantees are enforced in code and covered by tests, not left to a prompt."
            />
            <div className="grid gap-3 sm:grid-cols-2">
              {PRINCIPLES.map(({ icon: Icon, title, text }) => (
                <div key={title} className="card p-5">
                  <span className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-border bg-background/60 text-teal">
                    <Icon className="h-4 w-4" />
                  </span>
                  <h3 className="mt-4 font-semibold">{title}</h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-muted-foreground">{text}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* CTA */}
        <section className="mx-auto max-w-6xl px-6 pb-24">
          <div className="card relative overflow-hidden px-8 py-16 text-center">
            <div aria-hidden className="glow-backdrop pointer-events-none absolute inset-0" />
            <div aria-hidden className="bg-dots mask-fade-b pointer-events-none absolute inset-0 opacity-50" />
            <div className="relative">
              <h2 className="text-3xl font-semibold sm:text-5xl">
                Put your data to work, <em className="accent-word">today.</em>
              </h2>
              <p className="mx-auto mt-4 max-w-xl text-muted-foreground">
                Create an organization, invite your team and upload your first dataset in minutes.
              </p>
              <div className="mt-8 flex justify-center">
                <Link href="/register" className="btn-primary btn-lg">
                  Create your workspace <ArrowRight className="h-4 w-4" />
                </Link>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-border/60">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-3 px-6 py-8 text-sm text-muted-foreground sm:flex-row">
          <Logo />
          <span className="font-mono text-xs uppercase tracking-[0.14em]">Enterprise BI &amp; AI operations</span>
        </div>
      </footer>
    </div>
  );
}

function SectionHeading({
  eyebrow,
  title,
  text,
  align = "center",
}: {
  eyebrow: string;
  title: ReactNode;
  text?: string;
  align?: "center" | "left";
}) {
  return (
    <div className={align === "center" ? "mx-auto max-w-2xl text-center" : "max-w-xl"}>
      <div className="eyebrow">{eyebrow}</div>
      <h2 className="mt-4 text-3xl font-semibold leading-tight sm:text-[2.6rem]">{title}</h2>
      {text && <p className="mt-4 leading-relaxed text-muted-foreground">{text}</p>}
    </div>
  );
}

function BentoCard({
  icon: Icon,
  title,
  text,
  children,
  className = "",
}: {
  icon: typeof Sparkles;
  title: string;
  text: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={`card card-hover flex flex-col gap-5 p-6 ${className}`}>
      <div>
        <span className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-primary/25 bg-primary/10 text-primary">
          <Icon className="h-4 w-4" />
        </span>
        <h3 className="mt-4 font-semibold">{title}</h3>
        <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{text}</p>
      </div>
      <div className="mt-auto">{children}</div>
    </div>
  );
}

function Cite({ n }: { n: number }) {
  return (
    <span className="mx-0.5 inline-flex h-4 min-w-4 -translate-y-1 items-center justify-center rounded bg-primary/15 px-1 font-mono text-[10px] font-semibold text-primary">
      {n}
    </span>
  );
}

/** Illustrative product console in the hero (labelled as an example). */
function HeroConsole() {
  return (
    <div className="relative mx-auto mt-16 max-w-4xl">
      <div aria-hidden className="absolute -inset-x-10 -inset-y-6 rounded-[2rem] bg-primary/10 blur-3xl" />
      <div className="window relative">
        <div className="window-bar">
          <span className="window-dot" />
          <span className="window-dot" />
          <span className="window-dot" />
          <span className="ml-3 text-[11px] text-muted-foreground">nexus · agent run</span>
          <span className="ml-auto flex items-center gap-2 text-[11px] text-muted-foreground">
            <span className="status-dot" /> example
          </span>
        </div>
        <div className="grid gap-0 md:grid-cols-[1.15fr_0.85fr]">
          <div className="space-y-2 border-b border-border p-5 md:border-b-0 md:border-r">
            <div className="text-foreground">
              <span className="text-primary">❯</span> ask <span className="text-teal">&quot;Which region drove Q3 revenue, and what&apos;s next quarter?&quot;</span>
            </div>
            {[
              ["supervisor", "plan → sql_analyst, forecasting, reporting", "0.8s"],
              ["sql_analyst", "SELECT region, SUM(revenue) … GROUP BY region", "1.2s"],
              ["forecasting", "next 3 months from 24 observed", "0.4s"],
              ["reporting", "facts · predictions · assumptions", "2.1s"],
            ].map(([agent, detail, t]) => (
              <div key={agent} className="flex gap-3 text-muted-foreground">
                <span className="text-teal">✓</span>
                <span className="w-24 shrink-0 text-foreground/90">{agent}</span>
                <span className="min-w-0 flex-1 truncate">{detail}</span>
                <span>{t}</span>
              </div>
            ))}
            <div className="pt-2 text-teal">✓ 3 of 3 numbers traceable · sql read-only · 4 agents ok</div>
          </div>
          <div className="space-y-3 p-5 font-sans text-sm">
            <div className="eyebrow-plain">Answer</div>
            <p className="leading-relaxed text-foreground/90">
              <span className="font-medium text-foreground">East</span> drove Q3 with{" "}
              <span className="font-mono text-foreground">$2.41M</span>, 46% of revenue. The forecast puts Q4 at about{" "}
              <span className="font-mono text-foreground">$2.6M</span>, a prediction, not a fact.
            </p>
            <div className="flex flex-wrap gap-1.5">
              <span className="badge-success">Facts</span>
              <span className="badge-primary">Predictions</span>
              <span className="badge-neutral">Assumptions</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function QualityRing() {
  const score = 92;
  const r = 34;
  const c = 2 * Math.PI * r;
  return (
    <div className="flex items-center gap-5">
      <svg viewBox="0 0 80 80" className="h-20 w-20 shrink-0 -rotate-90" aria-hidden>
        <defs>
          <linearGradient id="ring" x1="0" x2="1">
            <stop offset="0%" stopColor="rgb(var(--primary))" />
            <stop offset="100%" stopColor="rgb(var(--teal))" />
          </linearGradient>
        </defs>
        <circle cx="40" cy="40" r={r} fill="none" stroke="rgb(var(--foreground) / 0.08)" strokeWidth="7" />
        <circle cx="40" cy="40" r={r} fill="none" stroke="url(#ring)" strokeWidth="7" strokeLinecap="round" strokeDasharray={`${(c * score) / 100} ${c}`} />
      </svg>
      <div className="flex-1 space-y-2 font-mono text-[11px]">
        <div className="text-2xl font-semibold text-foreground">
          {score}
          <span className="text-sm text-muted-foreground">/100</span>
        </div>
        {[
          ["completeness", 96],
          ["validity", 90],
          ["uniqueness", 89],
        ].map(([k, v]) => (
          <div key={k}>
            <div className="flex justify-between text-muted-foreground">
              <span>{k}</span>
              <span>{v}</span>
            </div>
            <div className="mt-0.5 h-1 rounded-full bg-foreground/10">
              <div className="h-1 rounded-full bg-primary/80" style={{ width: `${v}%` }} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function Sparkline() {
  const history = [22, 26, 24, 30, 29, 34, 33, 38, 36, 42];
  const forecast = [42, 44, 47, 49];
  const all = [...history, ...forecast.slice(1)];
  const max = Math.max(...all) + 4;
  const min = Math.min(...all) - 4;
  const x = (i: number) => (i / (all.length - 1)) * 200;
  const y = (v: number) => 70 - ((v - min) / (max - min)) * 64;
  const line = (vals: number[], offset: number) => vals.map((v, i) => `${i === 0 ? "M" : "L"}${x(i + offset)},${y(v)}`).join(" ");
  const f0 = history.length - 1;
  const band =
    forecast.map((v, i) => `${i === 0 ? "M" : "L"}${x(i + f0)},${y(v + i * 1.6)}`).join(" ") +
    " " +
    [...forecast].reverse().map((v, i) => `L${x(f0 + forecast.length - 1 - i)},${y(v - (forecast.length - 1 - i) * 1.6)}`).join(" ") +
    " Z";
  return (
    <svg viewBox="0 0 200 74" className="h-24 w-full" aria-hidden>
      <path d={band} fill="rgb(var(--teal) / 0.15)" />
      <path d={line(history, 0)} fill="none" stroke="rgb(var(--primary))" strokeWidth="2" strokeLinejoin="round" />
      <path d={line(forecast, f0)} fill="none" stroke="rgb(var(--teal))" strokeWidth="2" strokeDasharray="4 4" />
      <line x1={x(f0)} x2={x(f0)} y1="4" y2="72" stroke="rgb(var(--foreground) / 0.15)" strokeDasharray="2 3" />
    </svg>
  );
}
