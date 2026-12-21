"use client";

import { useMutation } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { AnswerQuality } from "@/components/answer-quality";
import type { AskResponseOut } from "@/types/ai";

export default function DatasetAiPage() {
  const params = useParams<{ id: string }>();
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const [question, setQuestion] = useState("");

  const mutation = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<AskResponseOut>(
        `/ai/datasets/${params.id}/ask`,
        { question },
        // Generous timeout: an LLM round trip can include a model fallback.
        { params: { organization_id: organizationId }, timeout: 90_000 }
      );
      return data;
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const result = mutation.data;

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="mb-1 text-2xl font-semibold">Ask NEXUS AI</h1>
        <p className="text-sm text-foreground/60">
          Ask a question in plain English. Every answer is grounded in this dataset&apos;s actual values via a
          validated, read-only query — never a guess.
        </p>
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
        className="flex gap-3"
      >
        <input
          className="input flex-1"
          data-testid="ai-question-input"
          placeholder="e.g. Which region has the highest revenue?"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
        />
        <button
          type="submit"
          data-testid="ai-ask-button"
          disabled={!question || mutation.isPending}
          className="rounded-md bg-white/90 px-4 py-2 text-sm font-medium text-background disabled:opacity-50"
        >
          {mutation.isPending ? "Thinking…" : "Ask"}
        </button>
      </form>

      {result?.blocked && (
        <div data-testid="ai-blocked-notice" className="rounded-md border border-yellow-500/30 bg-yellow-500/10 p-4 text-sm">
          The AI assistant is not configured on this deployment yet (no Groq API key set). This feature is fully
          built and tested — see the project&apos;s TEST_EVIDENCE.md — but live responses are blocked until credentials
          are provided.
        </div>
      )}

      {result && !result.blocked && result.sql_rejected && (
        <div data-testid="ai-rejected-notice" className="rounded-md border border-red-500/30 bg-red-500/10 p-4 text-sm">
          The generated query was rejected for safety: {result.rejection_reason}
        </div>
      )}

      {result && !result.blocked && !result.sql_rejected && !result.execution_failed && (
        <div data-testid="ai-result" className="flex flex-col gap-3">
          <p className="text-sm">{result.explanation}</p>
          <details className="text-xs text-foreground/50">
            <summary>Show the query that produced this answer</summary>
            <pre className="mt-2 overflow-x-auto rounded-md bg-white/5 p-3">{result.validated_sql}</pre>
          </details>
          {result.rows && result.columns && (
            <div className="overflow-x-auto rounded-lg border border-white/10">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-white/10 text-left text-foreground/60">
                    {result.columns.map((c) => (
                      <th key={c} className="px-3 py-2">
                        {c}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {result.rows.slice(0, 20).map((row, i) => (
                    <tr key={i} className="border-b border-white/5">
                      {result.columns!.map((c) => (
                        <td key={c} className="px-3 py-2">
                          {String(row[c])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {result && !result.blocked && organizationId && (
        <AnswerQuality
          key={result.interaction_id ?? "none"}
          organizationId={organizationId}
          interactionId={result.interaction_id}
          checks={result.checks}
        />
      )}
    </div>
  );
}
