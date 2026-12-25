"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUp, Bot, ChevronRight, MessageSquarePlus, Trash2, Workflow } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { AnswerQuality } from "@/components/answer-quality";
import { SimpleMarkdown } from "@/components/ui/simple-markdown";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { timeAgo } from "@/lib/overview";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { AgentAskResponseOut, AgentConversation, AgentConversationDetail } from "@/types/agents";
import type { WorkflowExecutionOut } from "@/types/automation";
import type { DatasetOut } from "@/types/dataset";

type Turn = {
  id: string;
  question: string;
  datasetName: string | null;
  result: AgentAskResponseOut;
};

// Only which chat is open is remembered in the tab, so coming back to the page reopens it.
const openChatKey = (organizationId: string) => `nexus-agents-open-chat:${organizationId}`;

const SUGGESTIONS = {
  dataset: [
    "How is revenue trending, and what should we expect next?",
    "Which region performs best, and why?",
    "Is the data clean enough to trust?",
  ],
  general: ["What do our documents say about refunds?", "Send the weekly report"],
};

const AGENT_LABEL: Record<string, string> = {
  supervisor: "Supervisor",
  data_engineer: "Data engineer",
  sql_analyst: "SQL analyst",
  business_analyst: "Business analyst",
  forecasting: "Forecasting",
  rag_research: "Document research",
  automation: "Automation",
  reporting: "Final answer",
};

function rememberOpenChat(organizationId: string | null, id: string | null) {
  if (!organizationId) return;
  try {
    if (id) window.sessionStorage.setItem(openChatKey(organizationId), id);
    else window.sessionStorage.removeItem(openChatKey(organizationId));
  } catch {
    /* storage blocked: the page just opens on a new chat */
  }
}

export default function AgentsPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const queryClient = useQueryClient();
  const params = { organization_id: organizationId };
  const [draft, setDraft] = useState("");
  const [datasetId, setDatasetId] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [pending, setPending] = useState<{ question: string; datasetName: string | null } | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    // Block body on purpose: newer browsers return a Promise from scrollIntoView,
    // and an effect must not return anything but a cleanup function.
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns.length, pending]);

  const datasetsQuery = useQuery({
    queryKey: ["datasets", organizationId],
    queryFn: async () => {
      const { data } = await apiClient.get<DatasetOut[]>("/ingestion/datasets", {
        params: { organization_id: organizationId },
      });
      return data;
    },
    enabled: !!organizationId,
  });
  const readyDatasets = datasetsQuery.data?.filter((d) => d.status === "ready") ?? [];
  const datasetName = readyDatasets.find((d) => d.id === datasetId)?.name ?? null;

  const conversations = useQuery({
    queryKey: ["agent-conversations", organizationId],
    queryFn: async () => (await apiClient.get<AgentConversation[]>("/agents/conversations", { params })).data,
    enabled: !!organizationId,
  });

  const openConversation = useMutation({
    mutationFn: async (id: string) =>
      (await apiClient.get<AgentConversationDetail>(`/agents/conversations/${id}`, { params })).data,
    onSuccess: (detail) => {
      setConversationId(detail.id);
      setTurns(detail.turns.map((t) => ({ id: t.id, question: t.question, datasetName: t.dataset_name, result: t.result })));
      const last = detail.turns[detail.turns.length - 1];
      setDatasetId(last?.dataset_id ?? "");
      rememberOpenChat(organizationId, detail.id);
    },
    onError: (e) => {
      rememberOpenChat(organizationId, null); // deleted elsewhere, or retention removed it
      toast.error(extractErrorMessage(e));
    },
  });

  // Reopen the chat that was open when the person left the page.
  const { mutate: reopen } = openConversation;
  useEffect(() => {
    if (!organizationId) return;
    setConversationId(null);
    setTurns([]);
    let saved: string | null = null;
    try {
      saved = window.sessionStorage.getItem(openChatKey(organizationId));
    } catch {
      saved = null;
    }
    if (saved) reopen(saved);
  }, [organizationId, reopen]);

  const send = useMutation({
    mutationFn: async (question: string) => {
      const { data } = await apiClient.post<AgentAskResponseOut>(
        "/agents/ask",
        conversationId
          ? { question, dataset_id: datasetId || null, conversation_id: conversationId }
          : { question, dataset_id: datasetId || null, save: true },
        { params, timeout: 180_000 }
      );
      return data;
    },
    onSuccess: (result, question) => {
      setTurns((prev) => [...prev, { id: result.interaction_id ?? `${Date.now()}`, question, datasetName, result }]);
      if (result.conversation_id) {
        setConversationId(result.conversation_id);
        rememberOpenChat(organizationId, result.conversation_id);
      }
      queryClient.invalidateQueries({ queryKey: ["agent-conversations", organizationId] });
    },
    onError: (error, question) => {
      toast.error(extractErrorMessage(error));
      setDraft(question); // give the question back so it can be sent again
    },
    onSettled: () => {
      setPending(null);
      inputRef.current?.focus();
    },
  });

  const deleteConversation = useMutation({
    mutationFn: async (id: string) => apiClient.delete(`/agents/conversations/${id}`, { params }),
    onSuccess: (_, id) => {
      if (id === conversationId) startNew();
      queryClient.invalidateQueries({ queryKey: ["agent-conversations", organizationId] });
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const submit = (text: string) => {
    const question = text.trim();
    if (!question || send.isPending) return;
    setDraft("");
    setPending({ question, datasetName });
    send.mutate(question);
  };

  function startNew() {
    setConversationId(null);
    setTurns([]);
    setDraft("");
    rememberOpenChat(organizationId, null);
    inputRef.current?.focus();
  }

  const empty = turns.length === 0 && !pending;
  const busy = send.isPending || openConversation.isPending;

  return (
    <div className="flex flex-col gap-5">
      <div>
        <div className="eyebrow mb-3">AI &amp; automation</div>
        <h1 className="text-[1.75rem] font-semibold leading-tight sm:text-3xl">
          AI <em className="accent-word">agents</em>
        </h1>
        <p className="mt-2 hidden max-w-3xl text-[15px] leading-relaxed text-muted-foreground sm:block">
          A supervisor picks which specialists work on each question (data engineer, SQL analyst, business analyst,
          forecasting, document research, automation) and answers with facts, predictions, assumptions and
          recommendations kept apart.
        </p>
      </div>

      <div className="grid gap-5 lg:grid-cols-[220px_minmax(0,1fr)]">
        <aside className="hidden lg:block">
          <button type="button" onClick={startNew} disabled={send.isPending} className="btn-secondary btn-sm mb-3 w-full" data-testid="agent-new-chat-side">
            <MessageSquarePlus className="h-4 w-4" /> New chat
          </button>
          <div className="eyebrow-plain mb-2 text-foreground/60">Your chats</div>
          <ul className="flex flex-col gap-0.5" data-testid="agent-conversation-list">
            {conversations.data?.length === 0 && <li className="text-xs text-muted-foreground">No chats yet.</li>}
            {conversations.data?.map((c) => (
              <li key={c.id} className="group flex items-center">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => openConversation.mutate(c.id)}
                  data-testid="agent-conversation"
                  className={`min-w-0 flex-1 rounded-md px-2 py-1.5 text-left text-sm transition-colors ${
                    c.id === conversationId ? "bg-muted text-foreground" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                  }`}
                >
                  <span className="block truncate">{c.title}</span>
                  <span className="block text-[11px] text-muted-foreground">
                    {timeAgo(c.updated_at)} · {c.turn_count} {c.turn_count === 1 ? "question" : "questions"}
                  </span>
                </button>
                <button
                  type="button"
                  aria-label={`Delete chat ${c.title}`}
                  data-testid="agent-conversation-delete"
                  onClick={() => deleteConversation.mutate(c.id)}
                  className="ml-1 rounded p-1 text-muted-foreground opacity-0 transition-opacity hover:text-danger focus:opacity-100 group-hover:opacity-100"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </li>
            ))}
          </ul>
        </aside>

        <section className="card flex h-[calc(100dvh-13rem)] min-h-[480px] flex-col overflow-hidden sm:h-[calc(100dvh-16rem)]">
          <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-3">
            <div className="flex items-center gap-2.5">
              <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-primary/25 bg-primary/10 text-primary">
                <Bot className="h-4 w-4" />
              </span>
              <div>
                <div className="text-sm font-medium">Agent team</div>
                <div className="text-xs text-muted-foreground">Follow-up questions understand the conversation.</div>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <select
                className="input h-8 max-w-[14rem] py-0 text-xs"
                aria-label="Dataset"
                data-testid="agent-dataset-select"
                value={datasetId}
                onChange={(e) => setDatasetId(e.target.value)}
              >
                <option value="">No dataset</option>
                {readyDatasets.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
              {(conversations.data?.length ?? 0) > 0 && (
                <select
                  aria-label="Open a chat"
                  className="input h-8 max-w-[9rem] py-0 text-xs lg:hidden"
                  value={conversationId ?? ""}
                  disabled={busy}
                  onChange={(e) => (e.target.value ? openConversation.mutate(e.target.value) : startNew())}
                >
                  <option value="">New chat</option>
                  {conversations.data?.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.title}
                    </option>
                  ))}
                </select>
              )}
              {!empty && (
                <button
                  type="button"
                  onClick={startNew}
                  disabled={send.isPending}
                  className="btn-secondary btn-sm lg:hidden"
                  data-testid="agent-new-chat"
                  aria-label="New chat"
                >
                  <MessageSquarePlus className="h-4 w-4" />
                </button>
              )}
            </div>
          </header>

          <div className="flex-1 overflow-y-auto px-5 py-5" data-testid="agent-thread" aria-live="polite">
            {openConversation.isPending && turns.length === 0 ? (
              <p className="text-sm text-muted-foreground">Opening chat…</p>
            ) : empty ? (
              <EmptyState hasDataset={!!datasetId} onPick={submit} />
            ) : (
              <div className="flex flex-col gap-6">
                {turns.map((t, i) => (
                  <div key={t.id} className="flex flex-col gap-3" data-testid="agent-turn">
                    <UserBubble text={t.question} datasetName={t.datasetName} />
                    {organizationId && (
                      <AgentReply turn={t} organizationId={organizationId} latest={i === turns.length - 1 && !pending} />
                    )}
                  </div>
                ))}
                {pending && (
                  <div className="flex flex-col gap-3">
                    <UserBubble text={pending.question} datasetName={pending.datasetName} />
                    <Thinking />
                  </div>
                )}
                <div ref={bottomRef} />
              </div>
            )}
          </div>

          <form
            className="border-t border-border p-3"
            onSubmit={(e) => {
              e.preventDefault();
              submit(draft);
            }}
          >
            <div className="flex items-end gap-2 rounded-xl border border-border bg-background/60 p-2 focus-within:border-primary/50">
              <textarea
                ref={inputRef}
                rows={1}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    submit(draft);
                  }
                }}
                maxLength={2000}
                data-testid="agent-question-input"
                aria-label="Message"
                placeholder={empty ? "e.g. Why did revenue decrease this month?" : "Ask a follow-up…"}
                className="max-h-40 min-h-[40px] flex-1 resize-none bg-transparent px-2 py-2 text-sm outline-none placeholder:text-muted-foreground"
              />
              <button
                type="submit"
                data-testid="agent-ask-button"
                disabled={!draft.trim() || busy}
                aria-label="Ask the team"
                className="btn-primary h-10 w-10 shrink-0 p-0"
              >
                <ArrowUp className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-1.5 px-1 text-[11px] text-muted-foreground">
              Enter to send · Shift+Enter for a new line · Chats are saved and only you can see them
            </p>
          </form>
        </section>
      </div>
    </div>
  );
}

function EmptyState({ hasDataset, onPick }: { hasDataset: boolean; onPick: (text: string) => void }) {
  const suggestions = [...(hasDataset ? SUGGESTIONS.dataset : []), ...SUGGESTIONS.general];
  return (
    <div className="mx-auto flex max-w-xl flex-col items-center py-8 text-center">
      <span className="mb-4 inline-flex h-12 w-12 items-center justify-center rounded-2xl border border-primary/25 bg-primary/10 text-primary">
        <Bot className="h-6 w-6" />
      </span>
      <h2 className="text-lg font-semibold">What should the team look into?</h2>
      <p className="mt-1 text-sm text-muted-foreground">
        {hasDataset
          ? "Ask about the selected dataset, your documents, or a workflow to run."
          : "Choose a dataset above for questions about your data, or ask about your documents."}
      </p>
      <div className="mt-6 flex flex-wrap justify-center gap-2" data-testid="agent-suggestions">
        {suggestions.map((text) => (
          <button
            key={text}
            type="button"
            onClick={() => onPick(text)}
            data-testid="agent-suggestion"
            className="rounded-full border border-border px-3 py-1.5 text-sm text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground"
          >
            {text}
          </button>
        ))}
      </div>
    </div>
  );
}

function UserBubble({ text, datasetName }: { text: string; datasetName: string | null }) {
  return (
    <div className="flex flex-col items-end gap-1">
      <div className="max-w-[80%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-primary/15 px-4 py-2.5 text-sm">{text}</div>
      {datasetName && <span className="text-[11px] text-muted-foreground">on {datasetName}</span>}
    </div>
  );
}

function Thinking() {
  return (
    <div className="flex items-center gap-2 text-sm text-muted-foreground" role="status" data-testid="agent-thinking">
      <span className="flex gap-1">
        {[0, 1, 2].map((i) => (
          <span key={i} className="h-1.5 w-1.5 animate-bounce rounded-full bg-primary/70" style={{ animationDelay: `${i * 120}ms` }} />
        ))}
      </span>
      The team is working on it… this can take up to a minute.
    </div>
  );
}

function AgentReply({ turn, organizationId, latest }: { turn: Turn; organizationId: string; latest: boolean }) {
  const { result } = turn;
  if (result.blocked) {
    return (
      <div data-testid="agent-blocked-notice" className="rounded-lg border border-warning/30 bg-warning/10 p-4 text-sm text-foreground">
        The agent system is not configured on this deployment yet (no Groq API key set).
      </div>
    );
  }
  const steps = result.execution_log.filter((e) => e.agent !== "supervisor" && e.agent !== "reporting");
  const totalMs = result.execution_log.reduce((sum, e) => sum + e.duration_ms, 0);

  return (
    <div className="flex max-w-[92%] gap-3">
      <span className="mt-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-primary/25 bg-primary/10 text-primary">
        <Bot className="h-3.5 w-3.5" />
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-3">
        {result.resolved_question && (
          <p className="text-xs text-muted-foreground" data-testid="agent-resolved-question">
            Understood as: “{result.resolved_question}”
          </p>
        )}

        {result.final_answer && (
          <div data-testid="agent-final-answer" className="rounded-2xl rounded-tl-md border border-border bg-card px-4 py-3 text-sm leading-relaxed shadow-card">
            <SimpleMarkdown text={result.final_answer} />
          </div>
        )}

        {result.automation_result && (
          <AutomationRequest
            key={String(result.automation_result.execution_id ?? result.interaction_id ?? "none")}
            organizationId={organizationId}
            result={result.automation_result}
          />
        )}

        <details className="group text-xs" open={latest}>
          <summary className="flex cursor-pointer list-none items-center gap-1 text-muted-foreground hover:text-foreground">
            <ChevronRight className="h-3.5 w-3.5 transition-transform group-open:rotate-90" />
            How the team worked: {steps.length ? steps.map((e) => AGENT_LABEL[e.agent] ?? e.agent).join(", ") : "no specialists needed"} ·{" "}
            {(totalMs / 1000).toFixed(1)} s
          </summary>
          <ul className="mt-2 flex flex-col gap-1" data-testid="agent-execution-log">
            {result.execution_log.map((entry, i) => (
              <li key={i} className="flex justify-between gap-3 rounded-md bg-muted/60 px-3 py-2">
                <span className="min-w-0">
                  <span
                    className={
                      entry.status === "ok" ? "text-success" : entry.status === "error" ? "text-danger" : "text-warning"
                    }
                  >
                    {entry.status}
                  </span>{" "}
                  {AGENT_LABEL[entry.agent] ?? entry.agent} — {entry.detail}
                </span>
                <span className="shrink-0 text-muted-foreground">{Math.round(entry.duration_ms)} ms</span>
              </li>
            ))}
          </ul>
        </details>

        <AnswerQuality
          key={result.interaction_id ?? "none"}
          organizationId={organizationId}
          interactionId={result.interaction_id}
          checks={result.checks}
          compact
        />
      </div>
    </div>
  );
}

/** What the automation agent asked for. It never runs a workflow itself: an admin approves it here or on the Automation page. */
function AutomationRequest({ organizationId, result }: { organizationId: string; result: Record<string, unknown> }) {
  const membership = useActiveMembership();
  const isAdmin = roleAtLeast(membership?.role, "admin");
  const queryClient = useQueryClient();
  const status = String(result.status ?? "");
  const title = typeof result.workflow_title === "string" ? result.workflow_title : null;

  const approve = useMutation({
    mutationFn: async () =>
      (
        await apiClient.post<WorkflowExecutionOut>(
          `/automation/executions/${result.execution_id}/approve`,
          {},
          { params: { organization_id: organizationId }, timeout: 100_000 }
        )
      ).data,
    onSuccess: (exec) => {
      queryClient.invalidateQueries({ queryKey: ["automation-history", organizationId] });
      if (exec.status === "success") toast.success(`Sent “${title}” to n8n`);
      else toast.error(exec.error_message || "The workflow could not be sent to n8n");
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });
  const sent = approve.data?.status === "success";

  return (
    <div
      data-testid="agent-automation-request"
      data-status={status}
      className="flex flex-col gap-3 rounded-lg border border-border bg-card p-4 text-sm shadow-card"
    >
      <div className="flex items-start gap-3">
        <Workflow className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
        <div className="min-w-0">
          <div className="font-medium">
            {status === "awaiting_approval" && (sent ? `“${title}” sent to n8n` : `Requested “${title}” — waiting for approval`)}
            {status === "not_allowed" && `Suggested “${title}”, not requested`}
            {status === "no_match" && "No workflow requested"}
          </div>
          <p className="mt-1 text-muted-foreground">
            {sent
              ? "Results from n8n appear on the Automation page."
              : status === "awaiting_approval"
                ? isAdmin
                  ? "Nothing has run yet. Approve it to send it to n8n."
                  : "Nothing has run yet. An admin can approve it on the Automation page."
                : String(result.message ?? "")}
          </p>
          {typeof result.reason === "string" && result.reason && !sent && (
            <p className="mt-1 text-xs text-muted-foreground">Why: {result.reason}</p>
          )}
        </div>
      </div>
      {status === "awaiting_approval" && (
        <div className="flex flex-wrap gap-2 pl-7">
          {isAdmin && !sent && (
            <button
              type="button"
              className="btn-primary btn-sm"
              data-testid="agent-approve-workflow"
              disabled={approve.isPending}
              onClick={() => approve.mutate()}
            >
              {approve.isPending ? "Sending…" : "Approve & run"}
            </button>
          )}
          <Link href="/dashboard/automation" className="btn-secondary btn-sm">
            Open Automation
          </Link>
        </div>
      )}
    </div>
  );
}
