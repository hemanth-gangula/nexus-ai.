"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { useDropzone } from "react-dropzone";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { DocumentOut, SearchResponseOut } from "@/types/rag";

export default function DocumentsPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const membership = useActiveMembership();
  const queryClient = useQueryClient();
  const [query, setQuery] = useState("");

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

  const onDrop = useCallback(
    (acceptedFiles: File[]) => {
      const file = acceptedFiles[0];
      if (file) uploadMutation.mutate(file);
    },
    [uploadMutation]
  );

  const { getRootProps, getInputProps, isDragActive } = useDropzone({ onDrop, multiple: false });

  if (!organizationId) {
    return <p className="text-sm text-foreground/60">No active organization selected.</p>;
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="mb-1 text-2xl font-semibold">Document Library</h1>
        <p className="text-sm text-foreground/60">
          Upload PDF, DOCX, TXT, or CSV files. Search retrieves grounded excerpts with citations — never an
          ungrounded answer.
        </p>
      </div>

      {roleAtLeast(membership?.role, "analyst") ? (
        <div
          {...getRootProps()}
          data-testid="document-dropzone"
          className={`flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed p-10 text-center text-sm transition-colors ${
            isDragActive ? "border-white/60 bg-white/5" : "border-white/20"
          }`}
        >
          <input {...getInputProps()} data-testid="document-file-input" />
          {uploadMutation.isPending ? "Indexing…" : "Drag and drop a document here, or click to browse"}
        </div>
      ) : (
        <p className="rounded-md border border-white/10 p-4 text-sm text-foreground/60" data-testid="upload-not-permitted">
          Your role (viewer) can browse and analyze documents, but uploading needs the analyst role or higher.
        </p>
      )}

      <div>
        <h2 className="mb-2 text-sm font-medium text-foreground/70">Documents</h2>
        {documentsQuery.data?.length === 0 && (
          <p className="text-sm text-foreground/60" data-testid="documents-empty-state">
            No documents yet.
          </p>
        )}
        <ul className="flex flex-col gap-2" data-testid="document-list">
          {documentsQuery.data?.map((doc) => (
            <li
              key={doc.id}
              data-testid="document-row"
              className="flex items-center justify-between rounded-md border border-white/10 px-4 py-3 text-sm"
            >
              <span>{doc.filename}</span>
              <span className="text-xs text-foreground/50">
                {doc.status === "ready" ? `${doc.chunk_count} chunks` : doc.status}
              </span>
            </li>
          ))}
        </ul>
      </div>

      <div>
        <h2 className="mb-2 text-sm font-medium text-foreground/70">Search</h2>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            searchMutation.mutate();
          }}
          className="flex gap-3"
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
            className="rounded-md bg-white/90 px-4 py-2 text-sm font-medium text-background disabled:opacity-50"
          >
            {searchMutation.isPending ? "Searching…" : "Search"}
          </button>
        </form>

        {searchMutation.data && (
          <ul className="mt-4 flex flex-col gap-3" data-testid="search-results">
            {searchMutation.data.results.length === 0 && (
              <p className="text-sm text-foreground/60">No relevant excerpts found.</p>
            )}
            {searchMutation.data.results.map((r, i) => (
              <li key={i} className="rounded-md border border-white/10 p-3 text-sm">
                <div className="mb-1 text-xs text-foreground/50">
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
