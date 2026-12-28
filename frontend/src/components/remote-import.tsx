"use client";

import { useState } from "react";
import { ChevronDown, Database, Eye, Globe, Loader2 } from "lucide-react";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { describeProblems } from "@/lib/import-problems";
import type { ImportResultOut, RemotePreviewOut } from "@/types/dataset";

type Source = "postgres" | "api";

// Connecting and running the query can take a while; the server stops a query at 60 s.
const TIMEOUT_MS = 120_000;

const EMPTY_DB = { url: "", host: "", port: "5432", database: "", username: "", password: "" };
const EMPTY_API = { url: "", headerName: "", headerValue: "", recordsPath: "" };

export function RemoteImport({
  organizationId,
  onImported,
}: {
  organizationId: string;
  onImported: (result: ImportResultOut) => void;
}) {
  const [open, setOpen] = useState(false);
  const [source, setSource] = useState<Source>("postgres");
  const [useFields, setUseFields] = useState(false);
  const [db, setDb] = useState(EMPTY_DB);
  const [query, setQuery] = useState("");
  const [api, setApi] = useState(EMPTY_API);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState<null | "preview" | "import">(null);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<RemotePreviewOut | null>(null);

  function body() {
    const dataset_name = name.trim() || null;
    if (source === "postgres") {
      const connection = useFields
        ? {
            host: db.host.trim(),
            port: Number(db.port) || 5432,
            database: db.database.trim(),
            username: db.username.trim(),
            password: db.password || null,
          }
        : { connection_url: db.url.trim() };
      return { organization_id: organizationId, connection, query, dataset_name };
    }
    return {
      organization_id: organizationId,
      url: api.url.trim(),
      header_name: api.headerName.trim() || null,
      header_value: api.headerValue || null,
      records_path: api.recordsPath.trim() || null,
      dataset_name,
    };
  }

  const path = source === "postgres" ? "/ingestion/import/database" : "/ingestion/import/api";

  async function runPreview() {
    setBusy("preview");
    setError(null);
    setPreview(null);
    try {
      const { data } = await apiClient.post<RemotePreviewOut>(`${path}/preview`, body(), { timeout: TIMEOUT_MS });
      setPreview(data);
    } catch (e) {
      setError(extractErrorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  async function runImport() {
    setBusy("import");
    setError(null);
    try {
      const { data } = await apiClient.post<ImportResultOut>(path, body(), { timeout: TIMEOUT_MS });
      if (data.dataset) {
        const flagged = describeProblems(data.import_record);
        const message = `Imported ${data.dataset.row_count.toLocaleString()} rows into ${data.dataset.name}`;
        if (flagged) {
          toast.warning(`${message}. Flagged: ${flagged}.`, {
            description: "Download the problems report under Recent imports.",
          });
        } else {
          toast.success(message);
        }
        // Secrets are only needed for one request: don't keep them in the form.
        setDb((d) => ({ ...d, password: "" }));
        setApi((a) => ({ ...a, headerValue: "" }));
        setPreview(null);
        setName("");
      } else {
        setError(data.import_record.message || "Import failed");
      }
      onImported(data);
    } catch (e) {
      setError(extractErrorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  function pick(next: Source) {
    setSource(next);
    setPreview(null);
    setError(null);
  }

  const ready =
    source === "postgres"
      ? query.trim() !== "" && (useFields ? db.host.trim() && db.database.trim() && db.username.trim() : db.url.trim())
      : api.url.trim() !== "";

  return (
    <section className="card" data-testid="remote-import">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        data-testid="remote-import-toggle"
        className="flex w-full items-center justify-between gap-3 px-5 py-4 text-left"
      >
        <span>
          <span className="block text-sm font-medium">Import from a database or web API</span>
          <span className="block text-xs text-muted-foreground">
            Run a read-only PostgreSQL query, or bring in JSON or CSV from an address.
          </span>
        </span>
        <ChevronDown className={`h-4 w-4 shrink-0 text-muted-foreground transition-transform ${open ? "rotate-180" : ""}`} />
      </button>

      {open && (
        <div className="flex flex-col gap-4 border-t border-border px-5 py-4">
          <div className="flex gap-2" role="radiogroup" aria-label="Import from">
            {(
              [
                { key: "postgres", label: "PostgreSQL", icon: Database },
                { key: "api", label: "Web API", icon: Globe },
              ] as const
            ).map(({ key, label, icon: Icon }) => (
              <button
                key={key}
                type="button"
                role="radio"
                aria-checked={source === key}
                data-testid={`remote-source-${key}`}
                onClick={() => pick(key)}
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs transition-colors ${
                  source === key
                    ? "border-primary/50 bg-primary/15 text-foreground"
                    : "border-border text-muted-foreground hover:text-foreground"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {label}
              </button>
            ))}
          </div>

          {source === "postgres" ? (
            <div className="flex flex-col gap-3">
              {useFields ? (
                <div className="grid gap-3 sm:grid-cols-6">
                  <Field label="Host" className="sm:col-span-4">
                    <input className="input" data-testid="pg-host" placeholder="db.example.com" value={db.host}
                      onChange={(e) => setDb({ ...db, host: e.target.value })} />
                  </Field>
                  <Field label="Port" className="sm:col-span-2">
                    <input className="input" data-testid="pg-port" inputMode="numeric" value={db.port}
                      onChange={(e) => setDb({ ...db, port: e.target.value })} />
                  </Field>
                  <Field label="Database" className="sm:col-span-2">
                    <input className="input" data-testid="pg-database" value={db.database}
                      onChange={(e) => setDb({ ...db, database: e.target.value })} />
                  </Field>
                  <Field label="User" className="sm:col-span-2">
                    <input className="input" data-testid="pg-username" autoComplete="off" value={db.username}
                      onChange={(e) => setDb({ ...db, username: e.target.value })} />
                  </Field>
                  <Field label="Password" className="sm:col-span-2">
                    <input className="input" data-testid="pg-password" type="password" autoComplete="new-password"
                      value={db.password} onChange={(e) => setDb({ ...db, password: e.target.value })} />
                  </Field>
                </div>
              ) : (
                <Field label="Connection string">
                  <input
                    className="input font-mono text-xs"
                    data-testid="pg-connection-url"
                    type="password"
                    autoComplete="off"
                    placeholder="postgresql://user:password@host:5432/database"
                    value={db.url}
                    onChange={(e) => setDb({ ...db, url: e.target.value })}
                  />
                </Field>
              )}
              <button
                type="button"
                className="self-start text-xs text-primary hover:underline"
                data-testid="pg-use-fields"
                onClick={() => setUseFields((u) => !u)}
              >
                {useFields ? "Paste a connection string instead" : "Fill in host, user and password instead"}
              </button>
              <Field label="SQL query">
                <textarea
                  className="input min-h-[96px] font-mono text-xs"
                  data-testid="pg-query"
                  placeholder="SELECT region, order_date, revenue FROM orders WHERE order_date >= '2026-01-01'"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
              </Field>
              <p className="text-xs text-muted-foreground">
                Runs once, as one SELECT in a read-only transaction, for up to 60 seconds. The connection details are
                used for this import only and never saved. A database user that can only read is safest.
              </p>
            </div>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Address" className="sm:col-span-2">
                <input className="input font-mono text-xs" data-testid="api-url" placeholder="https://api.example.com/v1/orders"
                  value={api.url} onChange={(e) => setApi({ ...api, url: e.target.value })} />
              </Field>
              <Field label="Header (optional)">
                <input className="input" data-testid="api-header-name" placeholder="Authorization" value={api.headerName}
                  onChange={(e) => setApi({ ...api, headerName: e.target.value })} />
              </Field>
              <Field label="Header value">
                <input className="input" data-testid="api-header-value" type="password" autoComplete="new-password"
                  placeholder="Bearer your-key" value={api.headerValue}
                  onChange={(e) => setApi({ ...api, headerValue: e.target.value })} />
              </Field>
              <Field label="Records are under (optional)" className="sm:col-span-2">
                <input className="input font-mono text-xs" data-testid="api-records-path" placeholder="data.items"
                  value={api.recordsPath} onChange={(e) => setApi({ ...api, recordsPath: e.target.value })} />
              </Field>
              <p className="text-xs text-muted-foreground sm:col-span-2">
                One GET request. JSON or CSV answers; nested fields become columns like customer.name. Leave
                &ldquo;Records are under&rdquo; empty to find the list automatically. The header is used for this
                import only and never saved.
              </p>
            </div>
          )}

          <div className="flex flex-wrap items-end gap-3">
            <Field label="Dataset name (optional)" className="min-w-[220px] flex-1">
              <input className="input" data-testid="remote-dataset-name" value={name} onChange={(e) => setName(e.target.value)} />
            </Field>
            <button type="button" className="btn-secondary" data-testid="remote-preview-button"
              disabled={!ready || busy !== null} onClick={runPreview}>
              {busy === "preview" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Eye className="h-4 w-4" />}
              Preview
            </button>
            <button type="button" className="btn-primary" data-testid="remote-import-button"
              disabled={!ready || busy !== null} onClick={runImport}>
              {busy === "import" && <Loader2 className="h-4 w-4 animate-spin" />}
              Import
            </button>
          </div>

          {error && (
            <p role="alert" className="rounded-lg border border-danger/30 bg-danger/10 px-3 py-2 text-sm text-danger"
              data-testid="remote-error">
              {error}
            </p>
          )}

          {preview && <PreviewTable preview={preview} />}
        </div>
      )}
    </section>
  );
}

function Field({ label, className = "", children }: { label: string; className?: string; children: React.ReactNode }) {
  return (
    <label className={`flex flex-col gap-1.5 ${className}`}>
      <span className="label">{label}</span>
      {children}
    </label>
  );
}

function PreviewTable({ preview }: { preview: RemotePreviewOut }) {
  const shown = preview.rows.length;
  const summary =
    preview.total_rows === null
      ? `First ${shown} rows from ${preview.source}`
      : `${preview.total_rows.toLocaleString()} rows from ${preview.source}${
          preview.total_rows > shown ? `, first ${shown} shown` : ""
        }`;
  return (
    <div className="flex flex-col gap-2" data-testid="remote-preview">
      <p className="text-xs text-muted-foreground" data-testid="remote-preview-summary">
        {summary} · {preview.columns.length} columns. Nothing is saved until you import.
      </p>
      <div className="overflow-x-auto rounded-lg border border-border">
        <table className="data-table text-xs">
          <thead>
            <tr>
              {preview.columns.map((c) => (
                <th key={c}>{c}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {preview.rows.map((row, i) => (
              <tr key={i}>
                {preview.columns.map((c) => (
                  <td key={c} className="whitespace-nowrap">
                    {row[c] === null || row[c] === undefined ? "" : String(row[c])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
