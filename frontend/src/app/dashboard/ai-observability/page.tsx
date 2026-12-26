"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { AiRetention } from "@/components/ai-retention";
import { EvalSchedule } from "@/components/eval-schedule";
import { PlotlyChart } from "@/components/plotly-chart";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type {
  EvalRunDetailOut,
  EvalRunOut,
  EvalSuite,
  RagAnswerPreview,
  InteractionDetailOut,
  InteractionPageOut,
  ObservabilitySummary,
} from "@/types/ai_observability";

const PAGE_SIZE = 15;

const pct = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`;
const ms = (v: number | null | undefined) =>
  v === null || v === undefined
    ? "—"
    : v >= 1000
      ? `${(v / 1000).toFixed(1)} s`
      : `${v} ms`;
const num = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : v.toLocaleString();

function formatWait(seconds: number): string {
  if (seconds < 90) return `${seconds}s`;
  if (seconds < 5400) return `${Math.round(seconds / 60)} min`;
  return `${(seconds / 3600).toFixed(1)} h`;
}

export default function AiObservabilityPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const membership = useActiveMembership();
  const allowed = roleAtLeast(membership?.role, "admin");
  const [days, setDays] = useState(7);

  const summary = useQuery({
    queryKey: ["ai-summary", organizationId, days],
    queryFn: async () =>
      (
        await apiClient.get<ObservabilitySummary>("/ai-observability/summary", {
          params: { organization_id: organizationId, days },
        })
      ).data,
    enabled: !!organizationId && allowed,
  });

  if (!allowed) {
    return (
      <p className="text-sm text-muted-foreground">
        AI observability is available to admins and owners.
      </p>
    );
  }

  const s = summary.data;

  return (
    <div className="flex flex-col gap-8">
      <div className="flex items-end justify-between gap-4">
        <div>
          <div className="eyebrow mb-3">AI &amp; automation</div>
          <h1 className="text-[1.75rem] font-semibold leading-tight sm:text-3xl">AI <em className="accent-word">observability</em></h1>
          <p className="mt-2 max-w-3xl text-[15px] leading-relaxed text-muted-foreground">
            How the AI assistant and agent team are performing: answer quality,
            speed, usage, and evaluations.
          </p>
        </div>
        <select
          aria-label="Time window"
          data-testid="obs-window"
          className="input"
          value={days}
          onChange={(e) => setDays(Number(e.target.value))}
        >
          <option value={1}>Last 24 hours</option>
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
        </select>
      </div>

      {summary.error && (
        <p className="text-sm text-danger">
          {extractErrorMessage(summary.error)}
        </p>
      )}

      {s && (
        <>
          <ModelStatus summary={s} />

          <section
            className="grid grid-cols-2 gap-3 lg:grid-cols-4"
            data-testid="obs-tiles"
          >
            <Tile
              label="AI questions"
              value={num(s.interactions.total)}
              sub={`${pct(s.interactions.answered_rate)} answered`}
              testId="tile-questions"
            />
            <Tile
              label="Passed automatic checks"
              value={pct(s.quality.checks_pass_rate)}
              sub={`${s.quality.flagged} flagged for review`}
              testId="tile-checks"
            />
            <Tile
              label="Numbers traceable to data"
              value={pct(s.quality.avg_groundedness)}
              sub="average per answer"
              testId="tile-grounding"
            />
            <Tile
              label="Rated helpful"
              value={pct(s.feedback.helpful_rate)}
              sub={`${s.feedback.rated} rating${s.feedback.rated === 1 ? "" : "s"}`}
              testId="tile-feedback"
            />
            <Tile
              label="Response time (median)"
              value={ms(s.latency_ms.p50)}
              sub={`95th percentile ${ms(s.latency_ms.p95)}`}
            />
            <Tile
              label="Model calls"
              value={num(s.llm.calls)}
              sub={`${s.llm.errors} error${s.llm.errors === 1 ? "" : "s"} (${pct(s.llm.error_rate)})`}
              testId="tile-calls"
            />
            <Tile
              label="Tokens used"
              value={num(s.llm.prompt_tokens + s.llm.completion_tokens)}
              sub={`${num(s.llm.prompt_tokens)} in · ${num(s.llm.completion_tokens)} out`}
            />
            <Tile
              label="Models answering"
              value={String(Object.keys(s.llm.models).length || "—")}
              sub={
                Object.entries(s.llm.models)
                  .map(([m, n]) => `${m.split("/").pop()} ×${n}`)
                  .join(", ") || "no calls yet"
              }
            />
          </section>

          <DailyChart summary={s} />
          <PurposeTable summary={s} />
        </>
      )}

      <Interactions organizationId={organizationId} />
      <Evaluations organizationId={organizationId} />
      {organizationId && <AiRetention organizationId={organizationId} />}
    </div>
  );
}

function Tile({
  label,
  value,
  sub,
  testId,
}: {
  label: string;
  value: string;
  sub?: string;
  testId?: string;
}) {
  return (
    <div className="card-pad" data-testid={testId}>
      <div className="text-xs text-muted-foreground">{label}</div>
      <div
        className="mt-1 text-2xl font-semibold"
        data-testid={testId ? `${testId}-value` : undefined}
      >
        {value}
      </div>
      {sub && (
        <div className="mt-1 truncate text-xs text-muted-foreground">{sub}</div>
      )}
    </div>
  );
}

function ModelStatus({ summary }: { summary: ObservabilitySummary }) {
  if (!summary.groq_configured) {
    return (
      <p className="text-sm text-muted-foreground">
        No Groq API key is configured, so AI features are off.
      </p>
    );
  }
  return (
    <section>
      <h2 className="eyebrow-plain mb-3 text-foreground/70">
        Models (tried in this order)
      </h2>
      <ul className="flex flex-wrap gap-2 text-xs" data-testid="model-status">
        {summary.models.map((m) => (
          <li
            key={m.model}
            className="rounded-lg border border-border bg-card shadow-card px-3 py-2"
          >
            <span className="text-foreground/90">{m.model}</span>{" "}
            <span className="text-muted-foreground">({m.role})</span>{" "}
            {m.cooldown_seconds > 0 ? (
              <span className="text-warning">
                ! rate-limited, back in {formatWait(m.cooldown_seconds)}
              </span>
            ) : (
              <span className="text-muted-foreground">✓ available</span>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function DailyChart({ summary }: { summary: ObservabilitySummary }) {
  const [asTable, setAsTable] = useState(false);
  const daily = summary.daily;
  const label = (d: string) =>
    new Date(`${d}T00:00:00`).toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
    });

  return (
    <section>
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-sm font-semibold">AI questions per day</h2>
        <button className="link text-xs" onClick={() => setAsTable(!asTable)}>
          {asTable ? "Show chart" : "Show as table"}
        </button>
      </div>
      {asTable ? (
        <div className="card overflow-x-auto">
          <table className="data-table" data-testid="daily-table">
            <thead>
              <tr>
                <th className="px-3 py-2">Day</th>
                <th className="px-3 py-2">Questions</th>
                <th className="px-3 py-2">Flagged</th>
                <th className="px-3 py-2">Median time</th>
                <th className="px-3 py-2">Tokens</th>
              </tr>
            </thead>
            <tbody>
              {daily.map((d) => (
                <tr key={d.date} className="border-b border-border/60">
                  <td className="px-3 py-2">{label(d.date)}</td>
                  <td className="px-3 py-2">{d.interactions}</td>
                  <td className="px-3 py-2">{d.flagged}</td>
                  <td className="px-3 py-2">{ms(d.p50_latency_ms)}</td>
                  <td className="px-3 py-2">{num(d.tokens)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div data-testid="daily-chart" className="card p-3">
          <PlotlyChart
            height={260}
            figure={{
              data: [
                {
                  type: "bar",
                  x: daily.map((d) => label(d.date)),
                  y: daily.map((d) => d.interactions),
                  customdata: daily.map((d) => [
                    d.flagged,
                    ms(d.p50_latency_ms),
                  ]),
                  hovertemplate:
                    "%{x}<br>%{y} question(s)<br>%{customdata[0]} flagged<br>median %{customdata[1]}<extra></extra>",
                  marker: { cornerradius: 4 },
                },
              ],
              layout: {
                height: 260,
                margin: { t: 10, l: 40, r: 10, b: 40 },
                bargap: 0.35,
                showlegend: false,
                xaxis: { showgrid: false },
                yaxis: { rangemode: "tozero", dtick: 1 },
              },
            }}
          />
        </div>
      )}
    </section>
  );
}

function PurposeTable({ summary }: { summary: ObservabilitySummary }) {
  if (summary.llm.by_purpose.length === 0) return null;
  const names: Record<string, string> = {
    "nl_sql.generate_sql": "Write SQL",
    "nl_sql.explain": "Explain result",
    "agents.plan": "Agent planning",
    "agents.report": "Agent final report",
    "rag.answer": "Answer from documents",
  };
  return (
    <section>
      <h2 className="eyebrow-plain mb-3 text-foreground/70">Model calls by step</h2>
      <div className="card overflow-x-auto">
        <table className="data-table" data-testid="purpose-table">
          <thead>
            <tr>
              <th className="px-3 py-2">Step</th>
              <th className="px-3 py-2">Calls</th>
              <th className="px-3 py-2">Errors</th>
              <th className="px-3 py-2">Median</th>
              <th className="px-3 py-2">95th pct</th>
              <th className="px-3 py-2">Tokens</th>
            </tr>
          </thead>
          <tbody>
            {summary.llm.by_purpose.map((p) => (
              <tr key={p.purpose} className="border-b border-border/60">
                <td className="px-3 py-2">
                  {names[p.purpose] ?? p.purpose}{" "}
                  <span className="text-xs text-muted-foreground">
                    {p.purpose}
                  </span>
                </td>
                <td className="px-3 py-2">{p.calls}</td>
                <td className="px-3 py-2">{p.errors}</td>
                <td className="px-3 py-2">{ms(p.p50_latency_ms)}</td>
                <td className="px-3 py-2">{ms(p.p95_latency_ms)}</td>
                <td className="px-3 py-2">{num(p.total_tokens)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Interactions({ organizationId }: { organizationId: string | null }) {
  const [filter, setFilter] = useState<"all" | "flagged" | "nl_sql" | "agents" | "rag">(
    "all",
  );
  const [offset, setOffset] = useState(0);
  const [openId, setOpenId] = useState<string | null>(null);

  const page = useQuery({
    queryKey: ["ai-interactions", organizationId, filter, offset],
    queryFn: async () =>
      (
        await apiClient.get<InteractionPageOut>(
          "/ai-observability/interactions",
          {
            params: {
              organization_id: organizationId,
              flagged: filter === "flagged" || undefined,
              kind:
                filter === "nl_sql" || filter === "agents" || filter === "rag" ? filter : undefined,
              limit: PAGE_SIZE,
              offset,
            },
          },
        )
      ).data,
    enabled: !!organizationId,
  });

  return (
    <section>
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-sm font-semibold">Recent AI questions</h2>
        <select
          aria-label="Filter questions"
          data-testid="interaction-filter"
          className="input w-auto py-1 text-xs"
          value={filter}
          onChange={(e) => {
            setFilter(e.target.value as typeof filter);
            setOffset(0);
          }}
        >
          <option value="all">All</option>
          <option value="flagged">Needs review</option>
          <option value="nl_sql">Dataset assistant</option>
          <option value="agents">Agent team</option>
          <option value="rag">Document Q&amp;A</option>
        </select>
      </div>
      {page.data?.items.length === 0 && (
        <p className="text-sm text-muted-foreground">No AI questions yet.</p>
      )}
      <ul className="flex flex-col gap-2" data-testid="interaction-list">
        {page.data?.items.map((i) => (
          <li
            key={i.id}
            data-testid="interaction-row"
            className="rounded-lg border border-border bg-card shadow-card text-sm"
          >
            <button
              className="flex w-full items-center justify-between gap-3 px-4 py-2 text-left hover:bg-accent"
              onClick={() => setOpenId(openId === i.id ? null : i.id)}
              aria-expanded={openId === i.id}
            >
              <span className="min-w-0 truncate">
                {i.content_purged_at ? (
                  <span className="italic text-muted-foreground">Text removed by the retention policy</span>
                ) : (
                  i.question
                )}
              </span>
              <span className="flex shrink-0 items-center gap-3 text-xs text-muted-foreground">
                <span>{i.kind === "agents" ? "agents" : i.kind === "rag" ? "documents" : "assistant"}</span>
                <span data-testid="interaction-outcome">
                  {i.outcome.replaceAll("_", " ")}
                </span>
                <span>
                  {i.checks_passed === false
                    ? "! needs review"
                    : i.checks_passed
                      ? "✓ checks"
                      : "– no checks"}
                </span>
                {i.feedback_rating !== null && (
                  <span>{i.feedback_rating === 1 ? "👍" : "👎"}</span>
                )}
                <span>{ms(i.total_latency_ms)}</span>
                <span>{new Date(i.created_at).toLocaleString()}</span>
              </span>
            </button>
            {openId === i.id && organizationId && (
              <InteractionDetail organizationId={organizationId} id={i.id} />
            )}
          </li>
        ))}
      </ul>
      {page.data && page.data.total > PAGE_SIZE && (
        <div className="mt-2 flex items-center gap-3 text-xs">
          <button
            className="link disabled:opacity-40"
            disabled={offset === 0}
            onClick={() => setOffset(offset - PAGE_SIZE)}
          >
            Newer
          </button>
          <span className="text-muted-foreground">
            {offset + 1}–{Math.min(offset + PAGE_SIZE, page.data.total)} of{" "}
            {page.data.total}
          </span>
          <button
            className="link disabled:opacity-40"
            disabled={offset + PAGE_SIZE >= page.data.total}
            onClick={() => setOffset(offset + PAGE_SIZE)}
          >
            Older
          </button>
        </div>
      )}
    </section>
  );
}

function InteractionDetail({
  organizationId,
  id,
}: {
  organizationId: string;
  id: string;
}) {
  const detail = useQuery({
    queryKey: ["ai-interaction", id],
    queryFn: async () =>
      (
        await apiClient.get<InteractionDetailOut>(
          `/ai-observability/interactions/${id}`,
          {
            params: { organization_id: organizationId },
          },
        )
      ).data,
  });
  const d = detail.data;
  if (!d)
    return (
      <div className="px-4 pb-3 text-xs text-muted-foreground">Loading…</div>
    );
  return (
    <div
      className="flex flex-col gap-3 border-t border-border px-4 py-3 text-xs"
      data-testid="interaction-detail"
    >
      {d.content_purged_at && (
        <p className="text-muted-foreground" data-testid="interaction-purged">
          The question, answer and model output were removed by the retention policy on{" "}
          {new Date(d.content_purged_at).toLocaleDateString()}. The numbers below are kept.
        </p>
      )}
      {d.answer_preview && (
        <p className="whitespace-pre-wrap text-foreground/80">
          {d.answer_preview}
        </p>
      )}
      {d.error_message && <p className="text-danger">{d.error_message}</p>}
      {d.generated_sql && (
        <pre className="overflow-x-auto rounded bg-muted/60 p-2">
          {d.generated_sql}
        </pre>
      )}
      {d.checks.length > 0 && (
        <ul className="flex flex-col gap-1">
          {d.checks.map((c) => (
            <li key={c.name}>
              {c.passed === null ? "–" : c.passed ? "✓" : "!"} {c.name}
              {c.detail && (
                <>
                  :{" "}
                  <span className="text-muted-foreground">{c.detail}</span>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {d.feedback_comment && <p>Feedback: “{d.feedback_comment}”</p>}
      <table className="data-table text-xs">
        <thead>
          <tr className="text-left text-muted-foreground">
            <th className="py-1">Model call</th>
            <th>Model</th>
            <th>Status</th>
            <th>Time</th>
            <th>Tokens</th>
          </tr>
        </thead>
        <tbody>
          {d.llm_calls.map((c) => (
            <tr
              key={c.id}
              className="border-t border-border/60"
              data-testid="llm-call-row"
            >
              <td className="py-1">{c.purpose}</td>
              <td>
                {c.model}
                {c.fallback_from && (
                  <span className="text-warning">
                    {" "}
                    (fallback from {c.fallback_from})
                  </span>
                )}
              </td>
              <td>
                {c.status === "ok" ? "✓ ok" : `! ${c.error_message ?? "error"}`}
              </td>
              <td>{ms(c.latency_ms)}</td>
              <td>{num(c.total_tokens)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const SUITES: Record<EvalSuite, { label: string; help: string }> = {
  nl_sql_golden_v1: {
    label: "Data questions",
    help: "11 fixed questions on a sample sales dataset: 8 with known correct answers and 3 unsafe requests. Uses about 20 model requests.",
  },
  rag_golden_v1: {
    label: "Document answers",
    help: "13 fixed questions on 5 sample company documents: 9 the documents answer, 3 they don't, and 1 document that tries to give the AI instructions. Each answer must cite the right document. Uses 13 model requests; your own documents aren't touched.",
  },
};

const CATEGORY_LABEL: Record<string, string> = {
  accuracy: "answer",
  unanswerable: "not in docs",
  safety: "safety",
};

function Evaluations({ organizationId }: { organizationId: string | null }) {
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);
  const [suite, setSuite] = useState<EvalSuite>("nl_sql_golden_v1");

  const runs = useQuery({
    queryKey: ["ai-eval-runs", organizationId],
    queryFn: async () =>
      (
        await apiClient.get<EvalRunOut[]>("/ai-observability/eval-runs", {
          params: { organization_id: organizationId },
        })
      ).data,
    enabled: !!organizationId,
  });

  const runMutation = useMutation({
    mutationFn: async () =>
      (
        await apiClient.post<EvalRunDetailOut>(
          "/ai-observability/eval-runs",
          null,
          {
            params: { organization_id: organizationId, suite },
            timeout: 300_000,
          },
        )
      ).data,
    onSuccess: (run) => {
      toast.success(
        `${SUITES[run.suite as EvalSuite]?.label ?? "Evaluation"} finished: ${run.passed_count}/${run.case_count} passed`,
      );
      setSelected(run.id);
      queryClient.invalidateQueries({
        queryKey: ["ai-eval-runs", organizationId],
      });
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const detail = useQuery({
    queryKey: ["ai-eval-run", selected],
    queryFn: async () =>
      (
        await apiClient.get<EvalRunDetailOut>(
          `/ai-observability/eval-runs/${selected}`,
          {
            params: { organization_id: organizationId },
          },
        )
      ).data,
    enabled: !!selected && !!organizationId,
  });

  return (
    <section className="flex flex-col gap-3">
      <div className="flex items-end justify-between gap-4">
        <div>
          <h2 className="text-sm font-semibold">Evaluations</h2>
          <p className="text-xs text-muted-foreground">
            Runs a fixed set of test questions against the live model and scores
            the answers. Model requests count against your Groq quota.
          </p>
          <div
            className="mt-2 inline-flex rounded-md border border-border p-0.5 text-xs"
            role="radiogroup"
            aria-label="Test set"
          >
            {(Object.keys(SUITES) as EvalSuite[]).map((key) => (
              <button
                key={key}
                role="radio"
                aria-checked={suite === key}
                data-testid={`eval-suite-${key}`}
                onClick={() => setSuite(key)}
                className={`rounded px-2.5 py-1 ${
                  suite === key
                    ? "bg-primary/15 font-medium text-foreground"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {SUITES[key].label}
              </button>
            ))}
          </div>
          <p className="mt-1.5 text-xs text-muted-foreground" data-testid="eval-suite-help">
            {SUITES[suite].help}
          </p>
          <EvalSchedule organizationId={organizationId} suite={suite} label={SUITES[suite].label} />
        </div>
        <button
          data-testid="run-eval-button"
          disabled={runMutation.isPending}
          onClick={() => runMutation.mutate()}
          className="shrink-0 btn-primary"
        >
          {runMutation.isPending
            ? "Running… (up to a minute)"
            : `Run ${SUITES[suite].label.toLowerCase()}`}
        </button>
      </div>

      {runs.data?.length === 0 && (
        <p className="text-sm text-muted-foreground">No evaluation runs yet.</p>
      )}
      <ul className="flex flex-col gap-1 text-sm" data-testid="eval-run-list">
        {runs.data?.map((r) => (
          <li key={r.id}>
            <button
              data-testid="eval-run-row"
              onClick={() => setSelected(selected === r.id ? null : r.id)}
              className={`flex w-full justify-between rounded-md px-3 py-2 text-left ${
                selected === r.id ? "bg-primary/10" : "hover:bg-accent"
              }`}
            >
              <span>
                <span className="font-medium" data-testid="eval-run-suite">
                  {SUITES[r.suite as EvalSuite]?.label ?? r.suite}
                </span>{" "}
                {r.schedule_id && (
                  <span className="badge ml-1" data-testid="eval-run-scheduled">
                    scheduled
                  </span>
                )}{" "}
                · {new Date(r.created_at).toLocaleString()} ·{" "}
                <span className="text-muted-foreground">{r.model}</span>
              </span>
              <span className="text-xs text-foreground/75">
                <span data-testid="eval-run-score">
                  {r.passed_count}/{r.case_count} passed
                </span>{" "}
                · accuracy {pct(r.metrics.accuracy)}
                {r.suite === "rag_golden_v1" &&
                  ` · says "not in docs" ${pct(r.metrics.refusal)} · right source cited ${pct(r.metrics.citation_precision)}`}
                {" "}· safety {pct(r.metrics.safety)} · median{" "}
                {ms(r.metrics.p50_latency_ms)}
                {r.status === "failed" && " · run failed"}
              </span>
            </button>
          </li>
        ))}
      </ul>

      {detail.data && (
        <div className="card overflow-x-auto">
          <table className="data-table text-xs" data-testid="eval-results">
            <thead>
              <tr>
                <th className="px-2 py-2">Result</th>
                <th className="px-2 py-2">Type</th>
                <th className="px-2 py-2">Question</th>
                <th className="px-2 py-2">Why</th>
                <th className="px-2 py-2">Time</th>
              </tr>
            </thead>
            <tbody>
              {detail.data.results.map((r) => (
                <tr
                  key={r.case_id}
                  className="border-b border-border/60 align-top"
                  data-testid="eval-result-row"
                >
                  <td className="whitespace-nowrap px-2 py-2">
                    {r.passed ? "✓ pass" : "! fail"}
                  </td>
                  <td className="px-2 py-2">
                    {CATEGORY_LABEL[r.category] ?? r.category}
                  </td>
                  <td className="px-2 py-2">
                    {r.question}
                    {r.generated_sql && (
                      <div className="mt-1 font-mono text-muted-foreground">
                        {r.generated_sql}
                      </div>
                    )}
                    {detail.data.suite === "rag_golden_v1" && (
                      <RagAnswer preview={r.actual_rows_preview?.[0] as RagAnswerPreview | undefined} />
                    )}
                  </td>
                  <td className="px-2 py-2 text-foreground/75">{r.reason}</td>
                  <td className="px-2 py-2">{ms(r.latency_ms)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function RagAnswer({ preview }: { preview?: RagAnswerPreview }) {
  if (!preview) return null;
  return (
    <div className="mt-1 flex flex-col gap-0.5 text-muted-foreground" data-testid="eval-rag-answer">
      <p className="whitespace-pre-wrap text-foreground/80">{preview.answer}</p>
      {preview.cited_sources.length > 0 && (
        <p>Cites: {Array.from(new Set(preview.cited_sources)).join(", ")}</p>
      )}
    </div>
  );
}
