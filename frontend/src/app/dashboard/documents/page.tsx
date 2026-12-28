"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { Check, FileText, FlaskConical, MessageSquareText, UploadCloud } from "lucide-react";
import Link from "next/link";
import { useDropzone } from "react-dropzone";
import { toast } from "sonner";

import { AnswerQuality } from "@/components/answer-quality";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { AskDocumentsResponseOut, DocumentOut, SearchResponseOut } from "@/types/rag";

export default function DocumentsPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const membership = useActiveMembership();
  const queryClient = useQueryClient();
  const [query, setQuery] = useState("");
  const [question, setQuestion] = useState("");
  // Documents to ask; empty means all of them.
  const [askIn, setAskIn] = useState<string[]>([]);

  const documentsQuery = useQuery({
    queryKey: ["rag-documents", organizationId],
    queryFn: async () => {
      const { data } = await apiClient.get<DocumentOut[]>("/rag/documents", {
        params: { organization_id: organizationId },
      });
      return data;
    },
    enabled: !!organizationId,
  });

  const uploadMutation = useMutation({
    mutationFn: async (file: File) => {
      const formData = new FormData();
      formData.append("file", file);
      const { data } = await apiClient.post<DocumentOut>("/rag/documents/upload", formData, {
        params: { organization_id: organizationId },
        headers: { "Content-Type": "multipart/form-data" },
      });
      return data;
    },
    onSuccess: (data) => {
      if (data.status === "ready") {
        toast.success(`Indexed ${data.filename} (${data.chunk_count} chunks)`);
      } else {
        toast.error(data.error_message || "Document could not be processed");
      }
      queryClient.invalidateQueries({ queryKey: ["rag-documents", organizationId] });
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const searchMutation = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<SearchResponseOut>(
        "/rag/search",
        { query, top_k: 5 },
        { params: { organization_id: organizationId } }
      );
      return data;
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const askMutation = useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<AskDocumentsResponseOut>(
        "/rag/ask",
        // Each chosen document gets at least one excerpt, so allow two per document.
        askIn.length > 0
          ? { question, document_ids: askIn, top_k: Math.min(10, Math.max(5, askIn.length * 2)) }
          : { question, top_k: 5 },
        // Like the other AI calls: a first answer after a restart loads the
        // search models, and comparing documents makes longer answers.
        { params: { organization_id: organizationId }, timeout: 100_000 }
      );
      return data;
    },
    onError: (error) => toast.error(extractErrorMessage(error)),
  });

  const onDrop = useCallback(
    (acceptedFiles: File[]) => {
      const file = acceptedFiles[0];
      if (file) uploadMutation.mutate(file);
    },
    [uploadMutation]
  );

  const { getRootProps, getInputProps, isDragActive } = useDropzone({ onDrop, multiple: false });

  if (!organizationId) {
    return <p className="text-sm text-muted-foreground">No active organization selected.</p>;
  }

  const readyDocuments = (documentsQuery.data ?? []).filter((d) => d.status === "ready");
  // A chosen document that was deleted no longer counts.
  const chosen = askIn.filter((id) => readyDocuments.some((d) => d.id === id));
  const toggleDocument = (id: string) =>
    setAskIn((current) => (current.includes(id) ? current.filter((x) => x !== id) : current.length >= 10 ? current : [...current, id]));

  return (
    <div className="flex flex-col gap-6">
      <div>
        <div className="eyebrow mb-3">Workspace</div>
        <h1 className="text-[1.75rem] font-semibold leading-tight sm:text-3xl">Document <em className="accent-word">library</em></h1>
        <p className="mt-2 max-w-3xl text-[15px] leading-relaxed text-muted-foreground">
          Upload PDF, DOCX, TXT, or CSV files, then ask questions. Answers come only from your documents and
          cite the excerpts they use.
        </p>
        <Link
          href="/dashboard/documents/evaluation"
          className="mt-3 inline-flex items-center gap-1.5 text-sm text-primary hover:underline"
          data-testid="search-quality-link"
        >
          <FlaskConical className="h-4 w-4" /> Search quality
        </Link>
      </div>

      {roleAtLeast(membership?.role, "analyst") ? (
        <div
          {...getRootProps()}
          data-testid="document-dropzone"
          className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition-colors ${
            isDragActive ? "border-primary/60 bg-primary/5" : "border-border bg-card hover:border-primary/40 hover:bg-primary/[0.03]"
          }`}
        >
          <input {...getInputProps()} data-testid="document-file-input" />
          <span className="mb-3 inline-flex h-11 w-11 items-center justify-center rounded-full bg-primary/10 text-primary">
            {uploadMutation.isPending ? (
              <span className="h-5 w-5 animate-spin rounded-full border-2 border-primary/30 border-t-primary" />
            ) : (
              <UploadCloud className="h-5 w-5" />
            )}
          </span>
          {uploadMutation.isPending ? (
            <span className="text-sm font-medium">Indexing…</span>
          ) : (
            <>
              <span className="text-sm">
                <span className="font-medium text-primary">Click to upload</span> or drag and drop
              </span>
              <span className="mt-1 text-xs text-muted-foreground">PDF, DOCX, TXT or CSV</span>
            </>
          )}
        </div>
      ) : (
        <p className="rounded-lg border border-border bg-card shadow-card p-4 text-sm text-muted-foreground" data-testid="upload-not-permitted">
          Your role (viewer) can browse and analyze documents, but uploading needs the analyst role or higher.
        </p>
      )}

      <div>
        <h2 className="eyebrow-plain mb-3 text-foreground/70">Documents</h2>
        {documentsQuery.data?.length === 0 && (
          <p className="text-sm text-muted-foreground" data-testid="documents-empty-state">
            No documents yet.
          </p>
        )}
        <ul className="flex flex-col gap-2" data-testid="document-list">
          {documentsQuery.data?.map((doc) => (
            <li
              key={doc.id}
              data-testid="document-row"
              className="flex items-center justify-between rounded-lg border border-border bg-card shadow-card px-4 py-3 text-sm"
            >
              <span>{doc.filename}</span>
              <span className="text-xs text-muted-foreground">
                {doc.status === "ready" ? `${doc.chunk_count} chunks` : doc.status}
              </span>
            </li>
          ))}
        </ul>
      </div>

      <div>
        <h2 className="eyebrow-plain mb-3 text-foreground/70">Ask your documents</h2>
        {readyDocuments.length > 1 && (
          <fieldset className="mb-3" data-testid="ask-scope">
            <legend className="mb-2 text-xs text-muted-foreground">
              Ask in{" "}
              {chosen.length === 0
                ? "all documents: each one relevant to the question is used"
                : chosen.length === 1
                ? "1 document"
                : `${chosen.length} documents: each one is used`}
            </legend>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                data-testid="ask-scope-all"
                aria-pressed={chosen.length === 0}
                onClick={() => setAskIn([])}
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs transition-colors ${
                  chosen.length === 0 ? "border-primary/50 bg-primary/10 text-foreground" : "border-border text-muted-foreground hover:bg-muted/50"
                }`}
              >
                {chosen.length === 0 && <Check className="h-3 w-3" aria-hidden />}
                All documents
              </button>
              {readyDocuments.map((doc) => {
                const on = chosen.includes(doc.id);
                return (
                  <button
                    key={doc.id}
                    type="button"
                    data-testid="ask-scope-document"
                    aria-pressed={on}
                    onClick={() => toggleDocument(doc.id)}
                    className={`inline-flex max-w-[16rem] items-center gap-1.5 rounded-full border px-3 py-1 text-xs transition-colors ${
                      on ? "border-primary/50 bg-primary/10 text-foreground" : "border-border text-muted-foreground hover:bg-muted/50"
                    }`}
                  >
                    {on ? <Check className="h-3 w-3 shrink-0" aria-hidden /> : <FileText className="h-3 w-3 shrink-0" aria-hidden />}
                    <span className="truncate">{doc.filename}</span>
                  </button>
                );
              })}
            </div>
          </fieldset>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            askMutation.mutate();
          }}
          className="card-pad flex gap-3"
        >
          <input
            className="input flex-1"
            data-testid="document-ask-input"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="e.g. What was total revenue in Q3?"
            maxLength={2000}
          />
          <button
            type="submit"
            data-testid="document-ask-button"
            disabled={!question.trim() || askMutation.isPending}
            className="btn-primary"
          >
            {askMutation.isPending ? "Reading…" : "Ask"}
          </button>
        </form>

        {askMutation.data && organizationId && (
          <AskResult result={askMutation.data} organizationId={organizationId} />
        )}
      </div>

      <div>
        <h2 className="eyebrow-plain mb-3 text-foreground/70">Search excerpts</h2>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            searchMutation.mutate();
          }}
          className="card-pad flex gap-3"
        >
          <input
            className="input flex-1"
            data-testid="document-search-input"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask about your documents…"
          />
          <button
            type="submit"
            data-testid="document-search-button"
            disabled={!query || searchMutation.isPending}
            className="btn-primary"
          >
            {searchMutation.isPending ? "Searching…" : "Search"}
          </button>
        </form>

        {searchMutation.data && (
          <ul className="mt-4 flex flex-col gap-3" data-testid="search-results">
            {searchMutation.data.results.length === 0 && (
              <p className="text-sm text-muted-foreground">No relevant excerpts found.</p>
            )}
            {searchMutation.data.results.map((r, i) => (
              <li key={i} className="rounded-lg border border-border bg-card shadow-card p-3 text-sm">
                <div className="mb-1 text-xs text-muted-foreground">
                  {r.document_name}
                  {r.page_number ? `, page ${r.page_number}` : ""}
                </div>
                <p>{r.text}</p>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

/** Splits an answer into text and [n] citation markers. */
function splitCitations(answer: string): (string | number)[] {
  return answer.split(/\[(\d+)\]/).map((part, i) => (i % 2 === 1 ? Number(part) : part));
}

/** Renders **bold** spans from the model's markdown; everything else stays plain text. */
function renderBold(text: string) {
  return text.split(/\*\*(.+?)\*\*/).map((part, i) => (i % 2 === 1 ? <strong key={i}>{part}</strong> : part));
}

function AskResult({ result, organizationId }: { result: AskDocumentsResponseOut; organizationId: string }) {
  const [highlighted, setHighlighted] = useState<number | null>(null);

  if (result.blocked) {
    return (
      <div data-testid="document-ask-blocked" className="mt-4 rounded-lg border border-warning/30 bg-warning/10 p-4 text-sm">
        Answering needs the AI service, which isn&apos;t configured on this deployment (no Groq API key set). You can
        still search excerpts below.
      </div>
    );
  }

  if (result.no_excerpts) {
    return (
      <div data-testid="document-ask-no-excerpts" className="mt-4 rounded-lg border border-border bg-card p-4 text-sm text-muted-foreground shadow-card">
        There are no indexed documents to answer from yet. Upload a document first, then ask again.
      </div>
    );
  }

  const cited = new Set(result.cited_excerpts);
  const showExcerpt = (n: number) => {
    setHighlighted(n);
    document.getElementById(`excerpt-${n}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  };

  return (
    <div className="mt-4 flex flex-col gap-3" data-testid="document-ask-result">
      <div className="rounded-lg border border-border bg-card p-4 shadow-card">
        <div className="mb-2 flex items-center gap-2 text-xs font-medium text-muted-foreground">
          <MessageSquareText className="h-3.5 w-3.5" aria-hidden />
          Answer
        </div>
        <p className="whitespace-pre-wrap text-sm leading-relaxed" data-testid="document-ask-answer">
          {splitCitations(result.answer ?? "").map((part, i) =>
            typeof part === "string" ? (
              <span key={i}>{renderBold(part)}</span>
            ) : part >= 1 && part <= result.excerpts.length ? (
              <button
                key={i}
                type="button"
                onClick={() => showExcerpt(part)}
                data-testid="citation-marker"
                title={`${result.excerpts[part - 1].document_name}${result.excerpts[part - 1].page_number ? `, page ${result.excerpts[part - 1].page_number}` : ""}`}
                aria-label={`Show source ${part}: ${result.excerpts[part - 1].document_name}`}
                className="mx-0.5 inline-flex h-4 min-w-4 -translate-y-1 items-center justify-center rounded bg-primary/10 px-1 align-baseline text-[10px] font-semibold text-primary hover:bg-primary/20"
              >
                {part}
              </button>
            ) : (
              <span
                key={i}
                title="This citation points at no retrieved excerpt"
                className="mx-0.5 rounded bg-warning/15 px-1 text-[10px] font-semibold text-foreground"
              >
                [{part}?]
              </span>
            )
          )}
        </p>
      </div>

      {result.documents.length > 1 && (
        <div className="rounded-lg border border-border bg-card p-3 text-sm shadow-card" data-testid="document-ask-documents">
          <div className="mb-2 text-xs font-medium text-muted-foreground">
            Drew on {result.documents.filter((d) => d.cited.length > 0).length} of {result.documents.length} documents
          </div>
          <ul className="flex flex-col gap-1.5">
            {result.documents.map((d) => (
              <li key={d.document_id} className="flex flex-wrap items-center gap-2" data-testid="document-ask-document">
                <FileText className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
                <span className="font-medium">{d.document_name}</span>
                <span className="text-xs text-muted-foreground" data-testid="document-ask-document-cited">
                  {d.cited.length > 0
                    ? `cited as ${d.cited.map((n) => `[${n}]`).join(" ")}`
                    : `not cited (excerpt${d.excerpts.length > 1 ? "s" : ""} ${d.excerpts.join(", ")})`}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div>
        <h3 className="mb-2 text-xs font-medium text-muted-foreground">
          Sources ({result.cited_excerpts.length} of {result.excerpts.length} retrieved excerpts cited)
        </h3>
        <ol className="flex flex-col gap-2" data-testid="document-ask-sources">
          {result.excerpts.map((e, idx) => {
            const n = idx + 1;
            return (
              <li
                key={n}
                id={`excerpt-${n}`}
                data-testid="document-ask-source"
                data-cited={String(cited.has(n))}
                className={`rounded-lg border bg-card p-3 text-sm shadow-card transition-colors ${
                  highlighted === n ? "border-primary/60 ring-2 ring-primary/20" : "border-border"
                } ${cited.has(n) ? "" : "opacity-70"}`}
              >
                <div className="mb-1 flex items-center gap-2 text-xs text-muted-foreground">
                  <span className="inline-flex h-4 min-w-4 items-center justify-center rounded bg-muted px-1 font-semibold text-foreground/80">
                    {n}
                  </span>
                  <span>
                    {e.document_name}
                    {e.page_number ? `, page ${e.page_number}` : ""}
                  </span>
                  <span className="ml-auto">{cited.has(n) ? "Cited" : "Not cited"}</span>
                </div>
                <p className="line-clamp-4 text-foreground/90">{e.text}</p>
              </li>
            );
          })}
        </ol>
      </div>

      <AnswerQuality
        key={result.interaction_id ?? "none"}
        organizationId={organizationId}
        interactionId={result.interaction_id}
        checks={result.checks}
      />
    </div>
  );
}
