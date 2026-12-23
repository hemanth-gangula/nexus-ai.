"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowUp,
  CheckCircle2,
  Code2,
  Eye,
  MessageSquarePlus,
  Sparkles,
  Trash2,
  TriangleAlert,
  Wand2,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { AnswerQuality } from "@/components/answer-quality";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { timeAgo } from "@/lib/overview";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type {
  ChatApplyResponse,
  ChatConversation,
  ChatMessage,
  ChatSendResponse,
  ChatSuggestion,
} from "@/types/chat";

// An LLM round trip can include a model fallback, so allow for it.
const AI_TIMEOUT_MS = 90_000;

export default function DatasetChatPage() {
  const { id: datasetId } = useParams<{ id: string }>();
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const canApply = roleAtLeast(useActiveMembership()?.role, "analyst");
  const queryClient = useQueryClient();
  const params = { organization_id: organizationId };

  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [pendingText, setPendingText] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const conversations = useQuery({
    queryKey: ["chat-conversations", organizationId, datasetId],
    queryFn: async () =>
      (await apiClient.get<ChatConversation[]>(`/chat/datasets/${datasetId}/conversations`, { params })).data,
    enabled: !!organizationId,
  });

  const suggestions = useQuery({
    queryKey: ["chat-suggestions", organizationId, datasetId],
    queryFn: async () =>
      (await apiClient.get<ChatSuggestion[]>(`/chat/datasets/${datasetId}/suggestions`, { params })).data,
    enabled: !!organizationId,
    staleTime: 60_000,
  });

  const openConversation = useMutation({
    mutationFn: async (id: string) =>
      (await apiClient.get<ChatMessage[]>(`/chat/conversations/${id}/messages`, { params })).data,
    onSuccess: (data, id) => {
      setConversationId(id);
      setMessages(data);
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const send = useMutation({
    mutationFn: async (text: string) =>
      (
        await apiClient.post<ChatSendResponse>(
          `/chat/datasets/${datasetId}/messages`,
          { message: text, conversation_id: conversationId },
          { params, timeout: AI_TIMEOUT_MS }
        )
      ).data,
    onMutate: (text) => setPendingText(text),
    onSuccess: (data) => {
      setConversationId(data.conversation.id);
      setMessages((prev) => [...prev, ...data.messages]);
      queryClient.invalidateQueries({ queryKey: ["chat-conversations", organizationId, datasetId] });
    },
    onError: (e, text) => {
      toast.error(extractErrorMessage(e));
      setDraft(text);
    },
    onSettled: () => {
      setPendingText(null);
      inputRef.current?.focus();
    },
  });

  const deleteConversation = useMutation({
    mutationFn: async (id: string) => apiClient.delete(`/chat/conversations/${id}`, { params }),
    onSuccess: (_, id) => {
      if (id === conversationId) startNew();
      queryClient.invalidateQueries({ queryKey: ["chat-conversations", organizationId, datasetId] });
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  function startNew() {
    setConversationId(null);
    setMessages([]);
    setDraft("");
    inputRef.current?.focus();
  }

  function submit(text: string) {
    const value = text.trim();
    if (!value || send.isPending) return;
    setDraft("");
    send.mutate(value);
  }

  function replaceMessage(updated: ChatMessage) {
    setMessages((prev) => prev.map((m) => (m.id === updated.id ? updated : m)));
  }

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, pendingText]);

  const empty = messages.length === 0 && !pendingText;

  return (
    <div className="grid gap-5 lg:grid-cols-[220px_minmax(0,1fr)]">
      <aside className="hidden lg:block">
        <button type="button" onClick={startNew} className="btn-secondary btn-sm mb-3 w-full" data-testid="chat-new">
          <MessageSquarePlus className="h-4 w-4" /> New chat
        </button>
        <div className="eyebrow-plain mb-2 text-foreground/60">Your chats</div>
        <ul className="flex flex-col gap-0.5" data-testid="chat-conversation-list">
          {conversations.data?.length === 0 && <li className="text-xs text-muted-foreground">No chats yet.</li>}
          {conversations.data?.map((c) => (
            <li key={c.id} className="group flex items-center">
              <button
                type="button"
                onClick={() => openConversation.mutate(c.id)}
                className={`min-w-0 flex-1 rounded-md px-2 py-1.5 text-left text-sm transition-colors ${
                  c.id === conversationId ? "bg-muted text-foreground" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                }`}
              >
                <span className="block truncate">{c.title}</span>
                <span className="block text-[11px] text-muted-foreground">{timeAgo(c.updated_at)}</span>
              </button>
              <button
                type="button"
                aria-label={`Delete chat ${c.title}`}
                onClick={() => deleteConversation.mutate(c.id)}
                className="ml-1 rounded p-1 text-muted-foreground opacity-0 transition-opacity hover:text-danger focus:opacity-100 group-hover:opacity-100"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <section className="card flex h-[calc(100dvh-15rem)] min-h-[520px] flex-col overflow-hidden">
        <header className="flex items-center justify-between gap-3 border-b border-border px-5 py-3">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-primary/25 bg-primary/10 text-primary">
              <Sparkles className="h-4 w-4" />
            </span>
            <div>
              <div className="text-sm font-medium">Ask AI</div>
              <div className="text-xs text-muted-foreground">
                Questions are answered read-only. Changes are shown first and saved as a new dataset only when you apply them.
              </div>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2 lg:hidden">
            {(conversations.data?.length ?? 0) > 0 && (
              <select
                aria-label="Open a chat"
                className="input h-8 max-w-[9rem] py-0 text-xs"
                value={conversationId ?? ""}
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
              <button type="button" onClick={startNew} className="btn-secondary btn-sm" aria-label="New chat">
                <MessageSquarePlus className="h-4 w-4" />
              </button>
            )}
          </div>
        </header>

        <div className="flex-1 overflow-y-auto px-5 py-5" data-testid="chat-thread" aria-live="polite">
          {empty ? (
            <EmptyState suggestions={suggestions.data} loading={suggestions.isLoading} onPick={submit} />
          ) : (
            <div className="flex flex-col gap-5">
              {messages.map((m) =>
                m.role === "user" ? (
                  <UserBubble key={m.id} text={m.content} />
                ) : (
                  <AssistantMessage
                    key={m.id}
                    message={m}
                    organizationId={organizationId}
                    datasetId={datasetId}
                    canApply={canApply}
                    onUpdate={replaceMessage}
                  />
                )
              )}
              {pendingText && (
                <>
                  <UserBubble text={pendingText} />
                  <Thinking />
                </>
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
              data-testid="ai-question-input"
              aria-label="Message"
              placeholder="Ask a question or describe a change, like “remove duplicate rows”"
              className="max-h-40 min-h-[40px] flex-1 resize-none bg-transparent px-2 py-2 text-sm outline-none placeholder:text-muted-foreground"
            />
            <button
              type="submit"
              data-testid="ai-ask-button"
              disabled={!draft.trim() || send.isPending}
              aria-label="Send"
              className="btn-primary h-10 w-10 shrink-0 p-0"
            >
              <ArrowUp className="h-4 w-4" />
            </button>
          </div>
          <p className="mt-1.5 px-1 text-[11px] text-muted-foreground">Enter to send · Shift+Enter for a new line</p>
        </form>
      </section>
    </div>
  );
}

function EmptyState({
  suggestions,
  loading,
  onPick,
}: {
  suggestions?: ChatSuggestion[];
  loading: boolean;
  onPick: (text: string) => void;
}) {
  return (
    <div className="mx-auto flex max-w-xl flex-col items-center py-8 text-center">
      <span className="mb-4 inline-flex h-12 w-12 items-center justify-center rounded-2xl border border-primary/25 bg-primary/10 text-primary">
        <Sparkles className="h-6 w-6" />
      </span>
      <h2 className="text-lg font-semibold">What do you want to know about this data?</h2>
      <p className="mt-1 text-sm text-muted-foreground">
        Ask about totals, trends and top performers, or ask me to clean it up. I&apos;ll show you every change before
        anything is saved.
      </p>
      <div className="mt-6 flex flex-wrap justify-center gap-2" data-testid="chat-suggestions">
        {loading &&
          [0, 1, 2, 3].map((i) => <span key={i} className="h-8 w-40 animate-pulse rounded-full bg-muted/50" />)}
        {suggestions?.map((s) => (
          <button
            key={s.text}
            type="button"
            onClick={() => onPick(s.text)}
            data-testid="chat-suggestion"
            className="inline-flex items-center gap-1.5 rounded-full border border-border px-3 py-1.5 text-sm text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground"
          >
            {s.kind === "change" ? <Wand2 className="h-3.5 w-3.5" /> : <Sparkles className="h-3.5 w-3.5" />}
            {s.text}
            {s.hint && <span className="text-xs text-muted-foreground/80">· {s.hint}</span>}
          </button>
        ))}
      </div>
    </div>
  );
}

function UserBubble({ text }: { text: string }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[80%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-primary/15 px-4 py-2.5 text-sm">{text}</div>
    </div>
  );
}

function Thinking() {
  return (
    <div className="flex items-center gap-2 text-sm text-muted-foreground" role="status" data-testid="chat-thinking">
      <span className="flex gap-1">
        {[0, 1, 2].map((i) => (
          <span key={i} className="h-1.5 w-1.5 animate-bounce rounded-full bg-primary/70" style={{ animationDelay: `${i * 120}ms` }} />
        ))}
      </span>
      Working on it…
    </div>
  );
}

function AssistantMessage({
  message,
  organizationId,
  datasetId,
  canApply,
  onUpdate,
}: {
  message: ChatMessage;
  organizationId: string | null;
  datasetId: string;
  canApply: boolean;
  onUpdate: (m: ChatMessage) => void;
}) {
  if (message.kind === "change") {
    return <ChangeCard message={message} organizationId={organizationId} canApply={canApply} onUpdate={onUpdate} />;
  }
  if (message.kind === "error") {
    return (
      <div className="flex max-w-[88%] gap-2.5 rounded-xl border border-warning/30 bg-warning/5 px-4 py-3 text-sm" data-testid="chat-error">
        <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
        <div>
          <p>{message.content}</p>
          {message.data.sql && (
            <details className="mt-1.5 text-xs text-muted-foreground">
              <summary className="cursor-pointer">What I tried</summary>
              <pre className="mt-1.5 overflow-x-auto rounded-md bg-muted/60 p-2.5">{message.data.sql}</pre>
              {message.data.reason && <p className="mt-1">{message.data.reason}</p>}
            </details>
          )}
        </div>
      </div>
    );
  }
  if (message.kind === "reply") {
    return <div className="max-w-[88%] whitespace-pre-wrap text-sm leading-relaxed">{message.content}</div>;
  }
  return <AnswerMessage message={message} organizationId={organizationId} />;
}

function AnswerMessage({ message, organizationId }: { message: ChatMessage; organizationId: string | null }) {
  const { columns = [], rows = [], row_count = 0, sql, checks = [] } = message.data;
  return (
    <div className="flex max-w-[92%] flex-col gap-3" data-testid="ai-result">
      {message.content && <p className="whitespace-pre-wrap text-sm leading-relaxed">{message.content}</p>}
      {columns.length > 0 && rows.length > 0 && (
        <ResultTable columns={columns} rows={rows} total={row_count} />
      )}
      {rows.length === 0 && <p className="text-xs text-muted-foreground">The query returned no rows.</p>}
      {sql && (
        <details className="text-xs text-muted-foreground">
          <summary className="inline-flex cursor-pointer items-center gap-1.5 hover:text-foreground">
            <Code2 className="h-3.5 w-3.5" /> How I got this
          </summary>
          <pre className="mt-2 overflow-x-auto rounded-md bg-muted/60 p-3">{sql}</pre>
        </details>
      )}
      {organizationId && checks.length > 0 && (
        <AnswerQuality organizationId={organizationId} interactionId={message.interaction_id} checks={checks} compact />
      )}
    </div>
  );
}

function ResultTable({
  columns,
  rows,
  total,
  max = 10,
}: {
  columns: string[];
  rows: Record<string, unknown>[];
  total: number;
  max?: number;
}) {
  const [expanded, setExpanded] = useState(false);
  const shown = expanded ? rows : rows.slice(0, max);
  return (
    <div className="overflow-hidden rounded-lg border border-border">
      <div className="max-h-[420px] overflow-auto">
        <table className="data-table">
          <thead>
            <tr>
              {columns.map((c) => (
                <th key={c} className="px-3 py-2">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((row, i) => (
              <tr key={i} className="border-b border-border/60">
                {columns.map((c) => (
                  <td key={c} className="px-3 py-2">
                    {formatCell(row[c])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {(rows.length > max || total > rows.length) && (
        <div className="flex items-center justify-between border-t border-border px-3 py-1.5 text-xs text-muted-foreground">
          <span>
            {total.toLocaleString()} row{total === 1 ? "" : "s"}
            {total > rows.length ? ` · first ${rows.length} kept` : ""}
          </span>
          {rows.length > max && (
            <button type="button" className="link" onClick={() => setExpanded((v) => !v)}>
              {expanded ? "Show fewer" : `Show all ${rows.length}`}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function formatCell(value: unknown) {
  if (value === null || value === undefined || value === "") return <span className="text-muted-foreground">empty</span>;
  if (typeof value === "number") return Number.isInteger(value) ? value.toLocaleString() : value.toLocaleString(undefined, { maximumFractionDigits: 2 });
  return String(value);
}

function ChangeCard({
  message,
  organizationId,
  canApply,
  onUpdate,
}: {
  message: ChatMessage;
  organizationId: string | null;
  canApply: boolean;
  onUpdate: (m: ChatMessage) => void;
}) {
  const queryClient = useQueryClient();
  const d = message.data;
  const before = d.row_count_before ?? 0;
  const after = d.row_count_after ?? 0;
  const delta = after - before;
  const params = { organization_id: organizationId };

  const apply = useMutation({
    mutationFn: async () =>
      (await apiClient.post<ChatApplyResponse>(`/chat/messages/${message.id}/apply`, null, { params })).data,
    onSuccess: (data) => {
      onUpdate(data.message);
      toast.success(`Saved as “${data.dataset.name}”`);
      queryClient.invalidateQueries({ queryKey: ["datasets", organizationId] });
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });
  const cancel = useMutation({
    mutationFn: async () => (await apiClient.post<ChatMessage>(`/chat/messages/${message.id}/cancel`, null, { params })).data,
    onSuccess: onUpdate,
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  return (
    <div className="max-w-[92%] rounded-xl border border-border bg-card/60 p-4" data-testid="chat-change" data-status={message.status}>
      <div className="flex flex-wrap items-center gap-2">
        <Eye className="h-4 w-4 text-primary" />
        <span className="text-sm font-medium">{message.content}</span>
        <span className="ml-auto rounded-full bg-warning/10 px-2 py-0.5 text-[11px] text-warning">Changes data</span>
      </div>

      <div className="mt-3 grid grid-cols-3 gap-2">
        <Stat label="Rows now" value={before.toLocaleString()} />
        <Stat label="After" value={after.toLocaleString()} />
        <Stat
          label={delta < 0 ? "Removed" : delta > 0 ? "Added" : "Row change"}
          value={delta === 0 ? "0" : Math.abs(delta).toLocaleString()}
          tone={delta < 0 ? "danger" : undefined}
        />
      </div>

      {d.step_summaries && d.step_summaries.length > 0 && (
        <ul className="mt-3 list-inside list-disc text-xs text-muted-foreground">
          {d.step_summaries.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ul>
      )}

      {d.preview_columns && d.preview_rows && d.preview_rows.length > 0 && (
        <details className="mt-3 text-xs">
          <summary className="cursor-pointer text-muted-foreground hover:text-foreground">
            Preview the first {d.preview_rows.length} rows after the change
          </summary>
          <div className="mt-2">
            <ResultTable columns={d.preview_columns} rows={d.preview_rows} total={after} />
          </div>
        </details>
      )}

      <div className="mt-4">
        {message.status === "proposed" && (
          <div className="flex flex-wrap items-center gap-2">
            {canApply ? (
              <button
                type="button"
                className="btn-primary btn-sm"
                data-testid="chat-apply"
                disabled={apply.isPending || cancel.isPending}
                onClick={() => apply.mutate()}
              >
                <CheckCircle2 className="h-4 w-4" /> {apply.isPending ? "Saving…" : "Apply change"}
              </button>
            ) : (
              <span className="text-xs text-muted-foreground">Ask an analyst or admin to apply this change.</span>
            )}
            <button
              type="button"
              className="btn-secondary btn-sm"
              data-testid="chat-cancel"
              disabled={apply.isPending || cancel.isPending}
              onClick={() => cancel.mutate()}
            >
              Cancel
            </button>
            <span className="text-xs text-muted-foreground">Saved as a new dataset. The original stays as it is.</span>
          </div>
        )}
        {message.status === "applied" && (
          <div className="flex flex-wrap items-center gap-2 text-sm" data-testid="chat-applied">
            <CheckCircle2 className="h-4 w-4 text-success" />
            <span>
              Saved as <strong className="font-medium">{d.result_dataset_name}</strong>. The original is unchanged.
            </span>
            {d.result_dataset_id && (
              <Link href={`/dashboard/datasets/${d.result_dataset_id}/ai`} className="link text-sm">
                Open it
              </Link>
            )}
          </div>
        )}
        {message.status === "cancelled" && (
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <XCircle className="h-4 w-4" /> Cancelled. Nothing was changed.
          </div>
        )}
      </div>
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: "danger" }) {
  return (
    <div className="rounded-lg bg-muted/40 px-3 py-2">
      <div className="text-[11px] text-muted-foreground">{label}</div>
      <div className={`text-lg font-semibold tabular-nums ${tone === "danger" ? "text-danger" : ""}`}>{value}</div>
    </div>
  );
}
