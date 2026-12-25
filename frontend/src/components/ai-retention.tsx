"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";

type Retention = {
  retention_days: number | null;
  choices: number[];
  last_run_at: string | null;
  pending_interactions: number;
};

type PurgeResult = {
  interactions: number;
  llm_calls: number;
  conversations: number;
  agent_conversations: number;
  workflow_runs: number;
};

const label = (days: number) =>
  days === 365 ? "1 year" : days === 180 ? "6 months" : `${days} days`;

/** How long AI questions, answers and chats are kept. Admin-only page. */
export function AiRetention({ organizationId }: { organizationId: string }) {
  const queryClient = useQueryClient();
  const url = `/organizations/${organizationId}/ai-retention`;
  const query = useQuery({
    queryKey: ["ai-retention", organizationId],
    queryFn: async () => (await apiClient.get<Retention>(url)).data,
  });
  const [draft, setDraft] = useState<string | null>(null);
  const current = query.data?.retention_days ?? null;
  const selected = draft ?? (current === null ? "keep" : String(current));

  const save = useMutation({
    mutationFn: async () =>
      (
        await apiClient.put<Retention>(url, {
          retention_days: selected === "keep" ? null : Number(selected),
        })
      ).data,
    onSuccess: (data) => {
      queryClient.setQueryData(["ai-retention", organizationId], data);
      setDraft(null);
      toast.success(
        data.retention_days === null
          ? "AI history is kept until deleted"
          : `AI history older than ${label(data.retention_days)} will be removed`,
      );
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const purge = useMutation({
    mutationFn: async () => (await apiClient.post<PurgeResult>(`${url}/purge`)).data,
    onSuccess: (r) => {
      toast.success(
        `Removed text from ${r.interactions} AI question(s) and deleted ${r.conversations + r.agent_conversations} chat(s)`,
      );
      queryClient.invalidateQueries({ queryKey: ["ai-retention", organizationId] });
      queryClient.invalidateQueries({ queryKey: ["ai-interactions"] });
      queryClient.invalidateQueries({ queryKey: ["ai-interaction"] });
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const d = query.data;
  return (
    <section className="card card-pad flex flex-col gap-4" data-testid="ai-retention">
      <div>
        <h2 className="text-sm font-semibold">Data retention</h2>
        <p className="mt-1 max-w-3xl text-sm text-muted-foreground">
          How long questions, answers and dataset chats are kept. After that the
          text is removed; the counts, speed and quality numbers on this page
          stay. Applied every hour.
        </p>
      </div>
      {query.error && <p className="text-sm text-danger">{extractErrorMessage(query.error)}</p>}
      {d && (
        <>
          <form
            className="flex flex-wrap items-end gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              save.mutate();
            }}
          >
            <label className="flex flex-col gap-1 text-sm">
              <span>Keep AI history for</span>
              <select
                className="input"
                data-testid="retention-select"
                value={selected}
                onChange={(e) => setDraft(e.target.value)}
              >
                <option value="keep">Until deleted</option>
                {d.choices.map((c) => (
                  <option key={c} value={String(c)}>
                    {label(c)}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="submit"
              className="btn-primary"
              data-testid="retention-save"
              disabled={save.isPending || selected === (current === null ? "keep" : String(current))}
            >
              Save
            </button>
            {current !== null && (
              <button
                type="button"
                className="btn-secondary"
                data-testid="retention-purge"
                disabled={purge.isPending || draft !== null}
                onClick={() => {
                  if (
                    window.confirm(
                      `Remove AI questions, answers and chats older than ${label(current)} now? This can't be undone.`,
                    )
                  )
                    purge.mutate();
                }}
              >
                {purge.isPending ? "Removing…" : "Apply now"}
              </button>
            )}
          </form>
          <p className="text-xs text-muted-foreground" data-testid="retention-status">
            {current === null
              ? "Nothing is removed automatically."
              : d.pending_interactions > 0
                ? `${d.pending_interactions} AI question(s) are older than ${label(current)} and will be cleared on the next run.`
                : `Nothing older than ${label(current)} is waiting.`}
            {d.last_run_at && ` Last applied ${new Date(d.last_run_at).toLocaleString()}.`}
          </p>
        </>
      )}
    </section>
  );
}
