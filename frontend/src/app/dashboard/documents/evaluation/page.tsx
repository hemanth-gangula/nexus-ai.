"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, FlaskConical, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { timeAgo } from "@/lib/overview";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type {
  DocumentOut,
  EvalCaseOut,
  EvalCaseResult,
  EvalRunOut,
  EvalRunSummaryOut,
  RetrievalMetric,
  RetrievalMode,
} from "@/types/rag";

const MODES: RetrievalMode[] = ["hybrid_rerank", "hybrid", "semantic", "keyword"];
const MODE_LABEL: Record<RetrievalMode, string> = {
  hybrid_rerank: "Hybrid + reranker",
  hybrid: "Hybrid",
  semantic: "Meaning only",
  keyword: "Keywords only",
};
const METRICS: { key: RetrievalMetric; label: (k: number) => string; help: string }[] = [
  { key: "hit_rate", label: (k) => `Found in top ${k}`, help: "Share of questions where a right passage is in the results." },
  { key: "mrr", label: () => "MRR", help: "Mean reciprocal rank: 1 if the right passage is first, ½ if second, and so on." },
  { key: "recall", label: (k) => `Recall@${k}`, help: "Share of all right passages that made it into the results." },
  { key: "precision", label: (k) => `Precision@${k}`, help: "Share of results that are right passages." },
  { key: "ndcg", label: (k) => `nDCG@${k}`, help: "Ranking quality: right passages near the top score higher." },
];

const pct = (v: number | null | undefined) => (v == null ? "—" : `${Math.round(v * 100)}%`);
const num = (v: number | null | undefined) => (v == null ? "—" : v.toFixed(2));
const show = (metric: RetrievalMetric, v: number | null | undefined) => (metric === "mrr" || metric === "ndcg" ? num(v) : pct(v));

export default function RetrievalEvaluationPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const membership = useActiveMembership();
  const canEdit = roleAtLeast(membership?.role, "analyst");
  const queryClient = useQueryClient();
  const params = { organization_id: organizationId };
  const [k, setK] = useState(5);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);

  const cases = useQuery({
    queryKey: ["rag-eval-cases", organizationId],
    queryFn: async () => (await apiClient.get<EvalCaseOut[]>("/rag/evaluation/cases", { params })).data,
    enabled: !!organizationId,
  });
  const runs = useQuery({
    queryKey: ["rag-eval-runs", organizationId],
    queryFn: async () => (await apiClient.get<EvalRunSummaryOut[]>("/rag/evaluation/runs", { params })).data,
    enabled: !!organizationId,
  });
  const runId = selectedRunId ?? runs.data?.[0]?.id ?? null;
  const run = useQuery({
    queryKey: ["rag-eval-run", organizationId, runId],
    queryFn: async () => (await apiClient.get<EvalRunOut>(`/rag/evaluation/runs/${runId}`, { params })).data,
    enabled: !!organizationId && !!runId,
    staleTime: Infinity,
  });

  const runMutation = useMutation({
    // Embeds every question and reranks candidates: allow more than the default timeout.
    mutationFn: async () => (await apiClient.post<EvalRunOut>("/rag/evaluation/runs", { k }, { params, timeout: 120_000 })).data,
    onSuccess: (data) => {
      queryClient.setQueryData(["rag-eval-run", organizationId, data.id], data);
      setSelectedRunId(data.id);
      queryClient.invalidateQueries({ queryKey: ["rag-eval-runs", organizationId] });
      toast.success(`Scored ${data.cases_scored} question${data.cases_scored === 1 ? "" : "s"}`);
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  if (!organizationId) return <p className="text-sm text-muted-foreground">No active organization selected.</p>;

  const scorable = (cases.data ?? []).filter((c) => c.relevant_passages > 0).length;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <Link href="/dashboard/documents" className="mb-3 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
          <ArrowLeft className="h-3.5 w-3.5" /> Document library
        </Link>
        <h1 className="text-[1.75rem] font-semibold leading-tight sm:text-3xl">
          Search <em className="accent-word">quality</em>
        </h1>
        <p className="mt-2 max-w-3xl text-[15px] leading-relaxed text-muted-foreground">
          Write questions your documents should answer, and the phrase the right passage contains. A run checks
          whether document search finds those passages, and compares it with simpler ways of searching.
        </p>
      </div>

      <section className="card-pad flex flex-col gap-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold">Latest result</h2>
            {run.data && (
              <p className="text-xs text-muted-foreground" data-testid="eval-run-meta">
                {run.data.cases_scored} question{run.data.cases_scored === 1 ? "" : "s"} · top {run.data.k} result
                {run.data.k === 1 ? "" : "s"} ·{" "}
                {run.data.passages} passages searched · {timeAgo(run.data.created_at)}
                {run.data.cases_skipped > 0 && ` · ${run.data.cases_skipped} skipped (no matching passage)`}
              </p>
            )}
          </div>
          {canEdit && (
            <div className="flex items-end gap-2">
              <label className="flex flex-col gap-1.5 text-sm">
                <span className="label">Results checked</span>
                <select className="input" value={k} onChange={(e) => setK(Number(e.target.value))} data-testid="eval-k">
                  {[1, 3, 5, 10].map((n) => (
                    <option key={n} value={n}>
                      Top {n}
                    </option>
                  ))}
                </select>
              </label>
              <button
                type="button"
                className="btn-primary"
                data-testid="run-evaluation"
                disabled={scorable === 0 || runMutation.isPending}
                onClick={() => runMutation.mutate()}
              >
                <FlaskConical className="h-4 w-4" />
                {runMutation.isPending ? "Running…" : "Run evaluation"}
              </button>
            </div>
          )}
        </div>

        {!runId && !runs.isLoading && (
          <p className="text-sm text-muted-foreground" data-testid="eval-no-runs">
            No runs yet. Add a few test questions below, then run the evaluation.
          </p>
        )}
        {run.data && <RunSummary run={run.data} />}
      </section>

      <CasesSection organizationId={organizationId} cases={cases.data ?? []} canEdit={canEdit} loading={cases.isLoading} />

      {run.data && <CaseResults run={run.data} />}

      {(runs.data?.length ?? 0) > 1 && (
        <section className="card-pad">
          <h2 className="mb-3 text-base font-semibold">Earlier runs</h2>
          <table className="data-table text-sm">
            <thead>
              <tr>
                <th>When</th>
                <th>Questions</th>
                <th>Top</th>
                <th>Found</th>
                <th>MRR</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {runs.data!.map((r) => (
                <tr key={r.id} className={r.id === runId ? "bg-primary/5" : undefined}>
                  <td>{timeAgo(r.created_at)}</td>
                  <td>{r.cases_scored}</td>
                  <td>{r.k}</td>
                  <td>{pct(r.summary.hybrid_rerank?.hit_rate)}</td>
                  <td>{num(r.summary.hybrid_rerank?.mrr)}</td>
                  <td className="text-right">
                    {r.id !== runId && (
                      <button type="button" className="link text-xs" onClick={() => setSelectedRunId(r.id)}>
                        View
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
}

function RunSummary({ run }: { run: EvalRunOut }) {
  const live = run.summary.hybrid_rerank;
  const best = (metric: RetrievalMetric) => Math.max(...MODES.map((m) => run.summary[m]?.[metric] ?? -1));
  return (
    <>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4" data-testid="eval-summary">
        {METRICS.filter((m) => m.key !== "precision").map((m) => (
          <div key={m.key} className="rounded-lg border border-border bg-card px-4 py-3" title={m.help}>
            <div className="text-xs text-muted-foreground">{m.label(run.k)}</div>
            <div className="mt-1 text-2xl font-semibold tabular-nums" data-testid={`eval-metric-${m.key}`}>
              {show(m.key, live?.[m.key])}
            </div>
          </div>
        ))}
      </div>
      {run.passages <= run.k && (
        <p className="rounded-md bg-warning/10 px-3 py-2 text-xs text-warning" data-testid="eval-small-library">
          Only {run.passages} passage{run.passages === 1 ? "" : "s"} exist, so every one is in the top {run.k}: &ldquo;found&rdquo;
          and recall can&apos;t be below 100%. Check fewer results, or add more documents, for numbers that tell methods apart.
        </p>
      )}
      <p className="text-xs text-muted-foreground">
        These are for the search your documents use (hybrid + reranker). The table compares it with simpler methods
        on the same questions; the best value in each column is highlighted.
      </p>
      <div className="overflow-x-auto">
        <table className="data-table text-sm" data-testid="eval-mode-table">
          <thead>
            <tr>
              <th>Method</th>
              {METRICS.map((m) => (
                <th key={m.key} title={m.help}>
                  {m.label(run.k)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {MODES.map((mode) => (
              <tr key={mode} data-testid="eval-mode-row">
                <td title={run.modes?.[mode]}>
                  {MODE_LABEL[mode]}
                  {mode === "hybrid_rerank" && <span className="ml-2 text-[11px] text-muted-foreground">in use</span>}
                </td>
                {METRICS.map((m) => {
                  const v = run.summary[mode]?.[m.key];
                  const isBest = v != null && v === best(m.key);
                  return (
                    <td key={m.key} className={`tabular-nums ${isBest ? "font-semibold text-success" : ""}`}>
                      {show(m.key, v)}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function CasesSection({
  organizationId,
  cases,
  canEdit,
  loading,
}: {
  organizationId: string;
  cases: EvalCaseOut[];
  canEdit: boolean;
  loading: boolean;
}) {
  const queryClient = useQueryClient();
  const [question, setQuestion] = useState("");
  const [expected, setExpected] = useState("");
  const [documentId, setDocumentId] = useState("");
  const params = { organization_id: organizationId };

  const documents = useQuery({
    queryKey: ["rag-documents", organizationId],
    queryFn: async () => (await apiClient.get<DocumentOut[]>("/rag/documents", { params })).data,
  });
  const nameOf = new Map((documents.data ?? []).map((d) => [d.id, d.filename] as const));

  const add = useMutation({
    mutationFn: async () =>
      (
        await apiClient.post<EvalCaseOut>(
          "/rag/evaluation/cases",
          { question, expected_text: expected, document_id: documentId || null },
          { params }
        )
      ).data,
    onSuccess: (c) => {
      toast.success(`Added. ${c.relevant_passages} passage${c.relevant_passages === 1 ? "" : "s"} contain that phrase.`);
      setQuestion("");
      setExpected("");
      queryClient.invalidateQueries({ queryKey: ["rag-eval-cases", organizationId] });
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });
  const remove = useMutation({
    mutationFn: async (id: string) => apiClient.delete(`/rag/evaluation/cases/${id}`, { params }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["rag-eval-cases", organizationId] }),
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  return (
    <section className="card-pad flex flex-col gap-4">
      <div>
        <h2 className="text-base font-semibold">Test questions</h2>
        <p className="text-xs text-muted-foreground">
          The phrase must appear word for word in the passage that answers the question (case and line breaks don&apos;t
          matter). Every passage containing it counts as a right answer.
        </p>
      </div>

      {canEdit && (
        <form
          className="grid gap-3 sm:grid-cols-[2fr_2fr_1fr_auto] sm:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            add.mutate();
          }}
        >
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="label">Question</span>
            <input
              className="input"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="How many vacation days do staff get?"
              data-testid="eval-question"
            />
          </label>
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="label">Phrase in the right passage</span>
            <input
              className="input"
              value={expected}
              onChange={(e) => setExpected(e.target.value)}
              placeholder="20 days of paid vacation"
              data-testid="eval-expected"
            />
          </label>
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="label">Document</span>
            <select className="input" value={documentId} onChange={(e) => setDocumentId(e.target.value)} data-testid="eval-document">
              <option value="">Any</option>
              {(documents.data ?? [])
                .filter((d) => d.status === "ready")
                .map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.filename}
                  </option>
                ))}
            </select>
          </label>
          <button
            type="submit"
            className="btn-secondary"
            data-testid="add-eval-case"
            disabled={question.trim().length < 3 || expected.trim().length < 3 || add.isPending}
          >
            {add.isPending ? "Adding…" : "Add"}
          </button>
        </form>
      )}

      {loading && <div className="h-12 animate-pulse rounded-lg bg-muted/40" />}
      {!loading && cases.length === 0 && (
        <p className="text-sm text-muted-foreground" data-testid="eval-no-cases">
          No test questions yet.
        </p>
      )}
      <ul className="flex flex-col divide-y divide-border">
        {cases.map((c) => (
          <li key={c.id} className="flex items-start justify-between gap-3 py-2.5 text-sm" data-testid="eval-case">
            <div className="min-w-0">
              <div className="font-medium">{c.question}</div>
              <div className="text-xs text-muted-foreground">
                “{c.expected_text}”{c.document_id && ` in ${nameOf.get(c.document_id) ?? "a deleted document"}`} ·{" "}
                {c.relevant_passages > 0 ? (
                  `${c.relevant_passages} matching passage${c.relevant_passages === 1 ? "" : "s"}`
                ) : (
                  <span className="text-warning">no passage contains this any more, so runs skip it</span>
                )}
              </div>
            </div>
            {canEdit && (
              <button
                type="button"
                className="btn-secondary btn-sm"
                aria-label={`Delete test question: ${c.question}`}
                onClick={() => remove.mutate(c.id)}
                disabled={remove.isPending}
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function CaseResults({ run }: { run: EvalRunOut }) {
  const [open, setOpen] = useState<string | null>(null);
  const scored = run.cases.filter((c) => c.relevant_passages > 0);
  // Misses first: they are what needs attention.
  const ordered = [...scored].sort((a, b) => Number(a.modes.hybrid_rerank?.hit) - Number(b.modes.hybrid_rerank?.hit));
  return (
    <section className="card-pad flex flex-col gap-3">
      <h2 className="text-base font-semibold">Question by question</h2>
      <ul className="flex flex-col gap-2">
        {ordered.map((c) => (
          <CaseRow key={c.case_id} c={c} k={run.k} open={open === c.case_id} onToggle={() => setOpen(open === c.case_id ? null : c.case_id)} />
        ))}
      </ul>
    </section>
  );
}

function CaseRow({ c, k, open, onToggle }: { c: EvalCaseResult; k: number; open: boolean; onToggle: () => void }) {
  const live = c.modes.hybrid_rerank;
  const rank = live?.first_relevant_rank;
  return (
    <li className="rounded-lg border border-border bg-card text-sm" data-testid="eval-case-result" data-hit={live?.hit ? "true" : "false"}>
      <button type="button" className="flex w-full items-start justify-between gap-3 px-4 py-3 text-left" onClick={onToggle}>
        <span className="flex min-w-0 items-start gap-2">
          {live?.hit ? <Check className="mt-0.5 h-4 w-4 shrink-0 text-success" /> : <X className="mt-0.5 h-4 w-4 shrink-0 text-danger" />}
          <span className="min-w-0">
            <span className="font-medium">{c.question}</span>
            <span className="block text-xs text-muted-foreground">
              {rank == null ? "No right passage found at all" : rank <= k ? `Right passage ranked #${rank}` : `Right passage ranked #${rank}, below the top ${k}`}
            </span>
          </span>
        </span>
        <span className="flex shrink-0 gap-1 text-[11px] text-muted-foreground">
          {MODES.filter((m) => m !== "hybrid_rerank").map((m) => (
            <span key={m} className={`rounded px-1.5 py-0.5 ${c.modes[m]?.hit ? "bg-success/10 text-success" : "bg-muted"}`} title={MODE_LABEL[m]}>
              {MODE_LABEL[m].split(" ")[0]}
            </span>
          ))}
        </span>
      </button>
      {open && (
        <ol className="flex flex-col gap-1 border-t border-border px-4 py-3 text-xs">
          {c.retrieved.map((r, i) => (
            <li key={`${r.document_name}-${r.chunk_index}`} className="flex items-center gap-2">
              <span className="w-5 text-muted-foreground">#{i + 1}</span>
              {r.relevant ? <Check className="h-3.5 w-3.5 text-success" /> : <span className="h-3.5 w-3.5" />}
              <span>
                {r.document_name}
                {r.page_number != null && `, page ${r.page_number}`} · passage {r.chunk_index + 1}
              </span>
            </li>
          ))}
          <li className="pt-1 text-muted-foreground">Looking for “{c.expected_text}” ({c.relevant_passages} matching passage{c.relevant_passages === 1 ? "" : "s"}).</li>
        </ol>
      )}
    </li>
  );
}
