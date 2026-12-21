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
    return <p className="text-sm text-foreground/60">The audit log is available to admins and owners.</p>;
  }

  const total = query.data?.total ?? 0;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-end justify-between gap-4">
        <div>
          <h1 className="mb-1 text-2xl font-semibold">Audit log</h1>
          <p className="text-sm text-foreground/60">Who did what in this organization, newest first.</p>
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

      {query.error && <p className="text-sm text-red-400">{extractErrorMessage(query.error)}</p>}
      {query.data?.items.length === 0 && <p className="text-sm text-foreground/60">No activity recorded yet.</p>}

      {!!query.data?.items.length && (
        <div className="overflow-x-auto rounded-lg border border-white/10">
          <table className="w-full text-sm" data-testid="audit-table">
            <thead>
              <tr className="border-b border-white/10 text-left text-foreground/60">
                <th className="px-3 py-2">When</th>
                <th className="px-3 py-2">Who</th>
                <th className="px-3 py-2">Action</th>
                <th className="px-3 py-2">Details</th>
                <th className="px-3 py-2">IP</th>
              </tr>
            </thead>
            <tbody>
              {query.data.items.map((e) => (
                <tr key={e.id} data-testid="audit-row" className="border-b border-white/5 align-top">
                  <td className="whitespace-nowrap px-3 py-2 text-foreground/70">
                    {new Date(e.created_at).toLocaleString()}
                  </td>
                  <td className="px-3 py-2">{e.actor_email ?? "—"}</td>
                  <td className="whitespace-nowrap px-3 py-2 font-mono text-xs" data-testid="audit-action">
                    {e.action}
                  </td>
                  <td className="px-3 py-2 text-xs text-foreground/70">{describe(e.details)}</td>
                  <td className="px-3 py-2 text-xs text-foreground/50">{e.ip_address ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {total > PAGE_SIZE && (
        <div className="flex items-center gap-3 text-sm">
          <button
            className="rounded-md border border-white/20 px-3 py-1 disabled:opacity-40"
            disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
          >
            Newer
          </button>
          <span className="text-foreground/60">
            {offset + 1}–{Math.min(offset + PAGE_SIZE, total)} of {total}
          </span>
          <button
            className="rounded-md border border-white/20 px-3 py-1 disabled:opacity-40"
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
