"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, KeyRound, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { timeAgo } from "@/lib/overview";
import { roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { ApiKey, ApiKeyCreated, ApiKeyRole } from "@/types/api-keys";
import type { OrgRole } from "@/types/organizations";

const KEY_ROLES: { value: ApiKeyRole; label: string; hint: string }[] = [
  { value: "viewer", label: "Viewer", hint: "read data and ask questions" },
  { value: "analyst", label: "Analyst", hint: "also upload, clean and report back to automation" },
  { value: "admin", label: "Admin", hint: "also send approved workflow runs" },
];
const EXPIRY = [
  { value: "", label: "Never expires" },
  { value: "30", label: "30 days" },
  { value: "90", label: "90 days" },
  { value: "365", label: "1 year" },
];

function keyStatus(k: ApiKey): { label: string; tone: string } {
  if (k.revoked_at) return { label: "Revoked", tone: "text-muted-foreground" };
  if (k.expires_at && new Date(k.expires_at).getTime() <= Date.now()) return { label: "Expired", tone: "text-warning" };
  return { label: "Active", tone: "text-success" };
}

export default function ApiKeysPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const membership = useActiveMembership();
  const allowed = roleAtLeast(membership?.role, "admin");
  const queryClient = useQueryClient();
  const [created, setCreated] = useState<ApiKeyCreated | null>(null);

  const keys = useQuery({
    queryKey: ["api-keys", organizationId],
    queryFn: async () => (await apiClient.get<ApiKey[]>(`/organizations/${organizationId}/api-keys`)).data,
    enabled: !!organizationId && allowed,
  });

  const revoke = useMutation({
    mutationFn: async (id: string) => (await apiClient.delete<ApiKey>(`/organizations/${organizationId}/api-keys/${id}`)).data,
    onSuccess: (k) => {
      toast.success(`Revoked “${k.name}”`);
      if (created?.id === k.id) setCreated(null);
      queryClient.invalidateQueries({ queryKey: ["api-keys", organizationId] });
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  if (!allowed) {
    return <p className="text-sm text-muted-foreground">API keys are managed by admins and owners.</p>;
  }

  const active = keys.data?.filter((k) => keyStatus(k).label === "Active") ?? [];
  const inactive = keys.data?.filter((k) => keyStatus(k).label !== "Active") ?? [];

  return (
    <div className="flex max-w-4xl flex-col gap-8">
      <div>
        <div className="eyebrow mb-3">Organization</div>
        <h1 className="text-[1.75rem] font-semibold leading-tight sm:text-3xl">API keys</h1>
        <p className="mt-2 max-w-3xl text-[15px] leading-relaxed text-muted-foreground">
          Let n8n and your own scripts call NEXUS AI. A key works only in this organization, acts for the admin who
          created it, and never has more access than that person has now. Keys can’t manage people or other keys.
        </p>
      </div>

      <CreateKeyForm
        organizationId={organizationId!}
        myRole={membership!.role}
        onCreated={(k) => {
          setCreated(k);
          queryClient.invalidateQueries({ queryKey: ["api-keys", organizationId] });
        }}
      />

      {created && <NewKeyPanel created={created} organizationId={organizationId!} onDone={() => setCreated(null)} />}

      <section>
        <h2 className="eyebrow-plain mb-3 text-foreground/70">Active keys {keys.data && `(${active.length})`}</h2>
        {keys.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
        {keys.error && <p className="text-sm text-danger">{extractErrorMessage(keys.error)}</p>}
        {keys.data && active.length === 0 && (
          <p className="text-sm text-muted-foreground">No active keys. Create one above to connect n8n.</p>
        )}
        <ul className="flex flex-col gap-2" data-testid="api-key-list">
          {active.map((k) => (
            <KeyRow key={k.id} apiKey={k} onRevoke={() => revoke.mutate(k.id)} revoking={revoke.isPending} />
          ))}
        </ul>
      </section>

      {inactive.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-muted-foreground hover:text-foreground">
            Revoked and expired keys ({inactive.length})
          </summary>
          <ul className="mt-3 flex flex-col gap-2">
            {inactive.map((k) => (
              <KeyRow key={k.id} apiKey={k} />
            ))}
          </ul>
        </details>
      )}

      <section className="rounded-lg border border-border bg-card p-4 text-sm shadow-card">
        <h2 className="mb-2 font-semibold">Using a key</h2>
        <p className="text-muted-foreground">
          Send it as a bearer token: <code className="font-mono text-xs text-foreground/80">Authorization: Bearer nxk_…</code>
        </p>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-muted-foreground">
          <li>
            In n8n, add a <span className="text-foreground/80">Header Auth</span> credential with name{" "}
            <code className="font-mono text-xs">Authorization</code> and value{" "}
            <code className="font-mono text-xs">Bearer &lt;your key&gt;</code>, and pick it on each HTTP Request node.
          </li>
          <li>
            An analyst key can also report back to{" "}
            <code className="font-mono text-xs">/api/v1/automation/webhooks/{organizationId}</code> instead of an HMAC
            signature.
          </li>
          <li>Every action taken with a key appears in the audit log under its creator, with the key’s prefix.</li>
        </ul>
      </section>
    </div>
  );
}

function CreateKeyForm({
  organizationId,
  myRole,
  onCreated,
}: {
  organizationId: string;
  myRole: OrgRole;
  onCreated: (k: ApiKeyCreated) => void;
}) {
  const [name, setName] = useState("");
  const [role, setRole] = useState<ApiKeyRole>("analyst");
  const [expiry, setExpiry] = useState("");
  const roles = KEY_ROLES.filter((r) => roleAtLeast(myRole, r.value));

  const create = useMutation({
    mutationFn: async () =>
      (
        await apiClient.post<ApiKeyCreated>(`/organizations/${organizationId}/api-keys`, {
          name: name.trim(),
          role,
          expires_in_days: expiry ? Number(expiry) : null,
        })
      ).data,
    onSuccess: (k) => {
      setName("");
      onCreated(k);
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  return (
    <form
      className="card flex flex-col gap-4 p-5"
      onSubmit={(e) => {
        e.preventDefault();
        if (name.trim()) create.mutate();
      }}
    >
      <h2 className="font-semibold">Create a key</h2>
      <div className="grid gap-3 sm:grid-cols-[1fr_auto_auto]">
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Name
          <input
            className="input"
            data-testid="api-key-name"
            placeholder="n8n production"
            maxLength={100}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Access
          <select
            className="input"
            data-testid="api-key-role"
            value={role}
            onChange={(e) => setRole(e.target.value as ApiKeyRole)}
          >
            {roles.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-xs text-muted-foreground">
          Expires
          <select className="input" data-testid="api-key-expiry" value={expiry} onChange={(e) => setExpiry(e.target.value)}>
            {EXPIRY.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="text-xs text-muted-foreground">
        {KEY_ROLES.find((r) => r.value === role)?.label}: {KEY_ROLES.find((r) => r.value === role)?.hint}.
      </p>
      <div>
        <button type="submit" className="btn-primary" data-testid="api-key-create" disabled={!name.trim() || create.isPending}>
          <KeyRound className="h-4 w-4" />
          {create.isPending ? "Creating…" : "Create key"}
        </button>
      </div>
    </form>
  );
}

function NewKeyPanel({
  created,
  organizationId,
  onDone,
}: {
  created: ApiKeyCreated;
  organizationId: string;
  onDone: () => void;
}) {
  const [copied, setCopied] = useState(false);
  return (
    <section
      className="flex flex-col gap-3 rounded-lg border border-warning/40 bg-warning/5 p-5 text-sm"
      data-testid="api-key-secret-panel"
    >
      <div className="flex items-start gap-2">
        <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0 text-warning" />
        <p>
          Copy “{created.name}” now. <span className="text-muted-foreground">This is the only time it’s shown; NEXUS AI
          keeps just a fingerprint of it.</span>
        </p>
      </div>
      <div className="flex items-center gap-2">
        <code
          className="min-w-0 flex-1 truncate rounded-md border border-border bg-background px-3 py-2 font-mono text-xs"
          data-testid="api-key-secret"
        >
          {created.secret}
        </code>
        <button
          type="button"
          className="btn-secondary btn-sm"
          data-testid="api-key-copy"
          onClick={async () => {
            await navigator.clipboard.writeText(created.secret);
            setCopied(true);
            toast.success("Key copied");
          }}
        >
          {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <p className="text-xs text-muted-foreground">
        Organization ID for your n8n variables: <code className="font-mono text-foreground/80">{organizationId}</code>
      </p>
      <div>
        <button type="button" className="text-xs text-muted-foreground underline hover:text-foreground" onClick={onDone}>
          I’ve saved it
        </button>
      </div>
    </section>
  );
}

function KeyRow({ apiKey: k, onRevoke, revoking }: { apiKey: ApiKey; onRevoke?: () => void; revoking?: boolean }) {
  const status = keyStatus(k);
  return (
    <li
      data-testid="api-key-row"
      data-prefix={k.prefix}
      className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card px-4 py-3 text-sm shadow-card"
    >
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <span className="truncate font-medium">{k.name}</span>
          <span className="rounded bg-primary/10 px-1.5 py-0.5 text-[11px]">{k.role}</span>
          <span className={`text-[11px] ${status.tone}`}>{status.label}</span>
        </div>
        <div className="mt-0.5 text-xs text-muted-foreground">
          <code className="font-mono">{k.prefix}…</code> · created {timeAgo(k.created_at)} ·{" "}
          {k.last_used_at ? `last used ${timeAgo(k.last_used_at)}` : "never used"}
          {k.expires_at && !k.revoked_at && ` · expires ${new Date(k.expires_at).toLocaleDateString()}`}
        </div>
      </div>
      {onRevoke && (
        <button
          type="button"
          data-testid="api-key-revoke"
          className="text-xs text-danger underline disabled:opacity-50"
          disabled={revoking}
          onClick={() => {
            if (window.confirm(`Revoke “${k.name}”? Anything using it stops working right away.`)) onRevoke();
          }}
        >
          Revoke
        </button>
      )}
    </li>
  );
}
