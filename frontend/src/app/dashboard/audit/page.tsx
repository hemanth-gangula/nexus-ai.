"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { AuditLogPageOut } from "@/types/organizations";

const PAGE_SIZE = 25;
const FILTERS = [
  { value: "", label: "All activity" },
  { value: "auth", label: "Sign-ins & passwords" },
  { value: "member", label: "Members" },
  { value: "invitation", label: "Invitations" },
  { value: "organization", label: "Organization" },
  { value: "dataset", label: "Datasets" },
  { value: "document", label: "Documents" },
  { value: "report", label: "Reports" },
  { value: "alert_rule", label: "Alert rules" },
  { value: "workflow", label: "Automation" },
  { value: "api_key", label: "API keys" },
];

function describe(details: Record<string, unknown>): string {
  return Object.entries(details)
    .map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
    .join(" · ");
}

export default function AuditLogPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const membership = useActiveMembership();
  const [action, setAction] = useState("");
  const [offset, setOffset] = useState(0);
  const allowed = roleAtLeast(membership?.role, "admin");

  const query = useQuery({
    queryKey: ["audit-logs", organizationId, action, offset],
    queryFn: async () =>
      (
        await apiClient.get<AuditLogPageOut>(`/organizations/${organizationId}/audit-logs`, {
          params: { action: action || undefined, limit: PAGE_SIZE, offset },
        })
      ).data,
    enabled: !!organizationId && allowed,
  });

  if (!allowed) {
    return <p className="text-sm text-muted-foreground">The audit log is available to admins and owners.</p>;
  }

  const total = query.data?.total ?? 0;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-end justify-between gap-4">
        <div>
          <div className="eyebrow mb-3">Organization</div>
          <h1 className="text-[1.75rem] font-semibold leading-tight sm:text-3xl">Audit log</h1>
          <p className="mt-2 max-w-3xl text-[15px] leading-relaxed text-muted-foreground">Who did what in this organization, newest first.</p>
        </div>
        <select
          aria-label="Filter activity"
          data-testid="audit-filter"
          className="input"
          value={action}
          onChange={(e) => {
            setAction(e.target.value);
            setOffset(0);
          }}
        >
          {FILTERS.map((f) => (
            <option key={f.value} value={f.value}>
              {f.label}
            </option>
          ))}
        </select>
      </div>

      {query.error && <p className="text-sm text-danger">{extractErrorMessage(query.error)}</p>}
      {query.data?.items.length === 0 && <p className="text-sm text-muted-foreground">No activity recorded yet.</p>}

      {!!query.data?.items.length && (
        <div className="card overflow-x-auto">
          <table className="data-table" data-testid="audit-table">
            <thead>
              <tr>
                <th className="px-3 py-2">When</th>
                <th className="px-3 py-2">Who</th>
                <th className="px-3 py-2">Action</th>
                <th className="px-3 py-2">Details</th>
                <th className="px-3 py-2">IP</th>
              </tr>
            </thead>
            <tbody>
              {query.data.items.map((e) => (
                <tr key={e.id} data-testid="audit-row" className="border-b border-border/60 align-top">
                  <td className="whitespace-nowrap px-3 py-2 text-foreground/75">
                    {new Date(e.created_at).toLocaleString()}
                  </td>
                  <td className="px-3 py-2">{e.actor_email ?? "—"}</td>
                  <td className="whitespace-nowrap px-3 py-2 font-mono text-xs" data-testid="audit-action">
                    {e.action}
                  </td>
                  <td className="px-3 py-2 text-xs text-foreground/75">{describe(e.details)}</td>
                  <td className="px-3 py-2 text-xs text-muted-foreground">{e.ip_address ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {total > PAGE_SIZE && (
        <div className="flex items-center gap-3 text-sm">
          <button
            className="btn-secondary btn-sm"
            disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
          >
            Newer
          </button>
          <span className="text-muted-foreground">
            {offset + 1}–{Math.min(offset + PAGE_SIZE, total)} of {total}
          </span>
          <button
            className="btn-secondary btn-sm"
            disabled={offset + PAGE_SIZE >= total}
            onClick={() => setOffset(offset + PAGE_SIZE)}
          >
            Older
          </button>
        </div>
      )}
    </div>
  );
}
