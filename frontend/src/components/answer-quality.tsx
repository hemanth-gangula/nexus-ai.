"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import type { QualityCheck } from "@/types/ai_observability";

const CHECK_LABELS: Record<string, string> = {
  sql_passed_safety_validation: "SQL passed safety validation",
  sql_executed: "Query ran",
  result_not_empty: "Query returned data",
  numbers_traceable: "Numbers trace back to the data",
  agents_succeeded: "All agents succeeded",
  separates_facts_from_predictions: "Facts kept separate from predictions",
  cites_sources: "Answer cites its sources",
  citations_valid: "Citations point at real excerpts",
};

/** The automatic quality checks for one AI answer, plus thumbs up/down.
 * Pass/fail is shown with a symbol and a word, never color alone. */
export function AnswerQuality({
  organizationId,
  interactionId,
  checks,
  compact = false,
}: {
  organizationId: string;
  interactionId: string | null;
  checks: QualityCheck[];
  /** One summary line that expands to the checks (for chat threads). */
  compact?: boolean;
}) {
  const [rating, setRating] = useState<1 | -1 | null>(null);
  const [comment, setComment] = useState("");
  const [commentSent, setCommentSent] = useState(false);

  const feedback = useMutation({
    mutationFn: async (body: { rating: 1 | -1; comment?: string }) =>
      apiClient.post(`/ai-observability/interactions/${interactionId}/feedback`, body, {
        params: { organization_id: organizationId },
      }),
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const applicable = checks.filter((c) => c.passed !== null);
  const failed = applicable.filter((c) => !c.passed);

  const summary =
    failed.length === 0
      ? `Automatic checks: all ${applicable.length} passed`
      : `Automatic checks: ${failed.length} of ${applicable.length} need a look`;
  const Wrapper = compact ? "details" : "div";

  return (
    <div
      className={
        compact
          ? "flex flex-col gap-2 text-xs"
          : "flex flex-col gap-3 rounded-lg border border-border bg-card shadow-card p-3 text-xs"
      }
      data-testid="answer-quality"
    >
      {checks.length > 0 && (
        <Wrapper open={compact ? failed.length > 0 : undefined}>
          {compact ? (
            <summary
              className={`cursor-pointer ${failed.length ? "text-warning" : "text-muted-foreground hover:text-foreground"}`}
              data-testid="quality-summary"
            >
              {failed.length === 0 ? "✓ " : "! "}
              {summary}
            </summary>
          ) : (
            <div className="mb-1 font-medium text-foreground/75" data-testid="quality-summary">
              {summary}
            </div>
          )}
          <ul className={`flex flex-col gap-1 ${compact ? "mt-1.5 pl-3" : ""}`}>
            {checks.map((c) => (
              <li key={c.name} data-testid="quality-check" data-passed={String(c.passed)} className="flex gap-2">
                <span aria-hidden className={c.passed === false ? "text-warning" : "text-muted-foreground"}>
                  {c.passed === null ? "–" : c.passed ? "✓" : "!"}
                </span>
                <span>
                  <span className="text-foreground/80">
                    {CHECK_LABELS[c.name] ?? c.name}
                    {c.passed === false && " — needs a look"}
                    {c.passed === null && " — not applicable"}
                  </span>
                  <span className="text-muted-foreground"> · {c.detail}</span>
                </span>
              </li>
            ))}
          </ul>
        </Wrapper>
      )}

      {interactionId && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-muted-foreground">Was this answer helpful?</span>
          {([1, -1] as const).map((value) => (
            <button
              key={value}
              type="button"
              data-testid={value === 1 ? "feedback-helpful" : "feedback-not-helpful"}
              aria-pressed={rating === value}
              disabled={feedback.isPending}
              onClick={() => {
                setRating(value);
                setCommentSent(false);
                feedback.mutate({ rating: value });
              }}
              className={`rounded-md border px-2 py-1 ${
                rating === value ? "border-primary/50 bg-primary/10" : "border-border hover:bg-accent"
              }`}
            >
              {value === 1 ? "👍 Yes" : "👎 No"}
            </button>
          ))}
          {rating !== null && feedback.isSuccess && (
            <span className="text-muted-foreground" data-testid="feedback-thanks">
              Thanks — recorded.
            </span>
          )}
          {rating === -1 && !commentSent && (
            <form
              className="flex w-full gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                feedback.mutate({ rating: -1, comment }, { onSuccess: () => setCommentSent(true) });
              }}
            >
              <input
                className="input flex-1 py-1 text-xs"
                placeholder="What was wrong? (optional)"
                data-testid="feedback-comment"
                value={comment}
                onChange={(e) => setComment(e.target.value)}
              />
              <button type="submit" className="rounded-md border border-border px-2" disabled={!comment.trim()}>
                Send
              </button>
            </form>
          )}
        </div>
      )}
    </div>
  );
}
