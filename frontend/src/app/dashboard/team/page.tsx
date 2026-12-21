"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { refreshCurrentUser, ROLE_DESCRIPTIONS, roleAtLeast, ROLES, useActiveMembership } from "@/lib/roles";
import type {
  InvitationCreatedOut,
  InvitationOut,
  MemberOut,
  OrganizationOut,
  OrgRole,
} from "@/types/organizations";

export default function TeamPage() {
  const organizationId = useAuthStore((s) => s.activeOrganizationId);
  const currentUser = useAuthStore((s) => s.user);
  const membership = useActiveMembership();
  const myRole = membership?.role;
  const canManage = roleAtLeast(myRole, "admin");
  const queryClient = useQueryClient();

  const orgQuery = useQuery({
    queryKey: ["organization", organizationId],
    queryFn: async () => (await apiClient.get<OrganizationOut>(`/organizations/${organizationId}`)).data,
    enabled: !!organizationId,
  });
  const membersQuery = useQuery({
    queryKey: ["members", organizationId],
    queryFn: async () => (await apiClient.get<MemberOut[]>(`/organizations/${organizationId}/members`)).data,
    enabled: !!organizationId,
  });
  const invitationsQuery = useQuery({
    queryKey: ["invitations", organizationId],
    queryFn: async () =>
      (await apiClient.get<InvitationOut[]>(`/organizations/${organizationId}/invitations`)).data,
    enabled: !!organizationId && canManage,
  });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["members", organizationId] });
    queryClient.invalidateQueries({ queryKey: ["invitations", organizationId] });
    queryClient.invalidateQueries({ queryKey: ["organization", organizationId] });
  };

  // Roles the current user may hand out: admins up to admin, owners anything.
  const grantable = ROLES.filter((r) => (myRole === "owner" ? true : canManage && r !== "owner"));
  const canManageMember = (m: MemberOut) => myRole === "owner" || (myRole === "admin" && m.role !== "owner");

  const roleMutation = useMutation({
    mutationFn: async ({ userId, role }: { userId: string; role: OrgRole }) =>
      (await apiClient.patch<MemberOut>(`/organizations/${organizationId}/members/${userId}`, { role })).data,
    onSuccess: (m) => {
      toast.success(`${m.email} is now ${m.role}`);
      invalidate();
      if (m.user_id === currentUser?.id) void refreshCurrentUser();
    },
    onError: (e) => {
      toast.error(extractErrorMessage(e));
      invalidate(); // snap the select back to the real value
    },
  });

  const removeMutation = useMutation({
    mutationFn: async (userId: string) => apiClient.delete(`/organizations/${organizationId}/members/${userId}`),
    onSuccess: async (_data, userId) => {
      if (userId === currentUser?.id) {
        toast.success("You left the organization");
        await refreshCurrentUser();
        queryClient.clear();
      } else {
        toast.success("Member removed");
        invalidate();
      }
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  const revokeMutation = useMutation({
    mutationFn: async (id: string) => apiClient.delete(`/organizations/${organizationId}/invitations/${id}`),
    onSuccess: () => {
      toast.success("Invitation revoked");
      invalidate();
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  return (
    <div className="flex max-w-4xl flex-col gap-8">
      <div>
        <h1 className="mb-1 text-2xl font-semibold">Team</h1>
        <p className="text-sm text-foreground/60">
          People in <span className="text-foreground/80">{orgQuery.data?.name ?? "this organization"}</span> and what
          they can do.
        </p>
      </div>

      {canManage && orgQuery.data && <RenameOrg organizationId={organizationId!} currentName={orgQuery.data.name} />}

      <section>
        <h2 className="mb-3 text-sm font-medium text-foreground/70">
          Members {membersQuery.data && `(${membersQuery.data.length})`}
        </h2>
        {membersQuery.isLoading && <p className="text-sm text-foreground/60">Loading…</p>}
        {membersQuery.error && <p className="text-sm text-red-400">{extractErrorMessage(membersQuery.error)}</p>}
        <ul className="flex flex-col gap-2" data-testid="member-list">
          {membersQuery.data?.map((m) => {
            const isMe = m.user_id === currentUser?.id;
            const editable = canManageMember(m);
            return (
              <li
                key={m.user_id}
                data-testid="member-row"
                data-email={m.email}
                className="flex items-center justify-between gap-4 rounded-md border border-white/10 px-4 py-3 text-sm"
              >
                <div className="min-w-0">
                  <div className="truncate">
                    {m.full_name} {isMe && <span className="text-foreground/50">(you)</span>}
                  </div>
                  <div className="truncate text-xs text-foreground/50">{m.email}</div>
                </div>
                <div className="flex items-center gap-3">
                  {editable ? (
                    <select
                      aria-label={`Role for ${m.email}`}
                      data-testid="member-role-select"
                      className="input py-1"
                      value={m.role}
                      disabled={roleMutation.isPending}
                      onChange={(e) => roleMutation.mutate({ userId: m.user_id, role: e.target.value as OrgRole })}
                    >
                      {ROLES.filter((r) => grantable.includes(r) || r === m.role).map((r) => (
                        <option key={r} value={r}>
                          {r}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <span data-testid="member-role" className="rounded bg-white/10 px-2 py-1 text-xs">
                      {m.role}
                    </span>
                  )}
                  {(isMe || editable) && (
                    <button
                      data-testid={isMe ? "leave-org-button" : "remove-member-button"}
                      className="text-xs text-red-300 underline disabled:opacity-50"
                      disabled={removeMutation.isPending}
                      onClick={() => {
                        if (isMe || window.confirm(`Remove ${m.email} from the organization?`)) {
                          removeMutation.mutate(m.user_id);
                        }
                      }}
                    >
                      {isMe ? "Leave" : "Remove"}
                    </button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      </section>

      {canManage && (
        <>
          <InviteForm organizationId={organizationId!} grantable={grantable} onInvited={invalidate} />

          <section>
            <h2 className="mb-3 text-sm font-medium text-foreground/70">Invitations</h2>
            {invitationsQuery.data?.length === 0 && (
              <p className="text-sm text-foreground/60">No invitations yet.</p>
            )}
            <ul className="flex flex-col gap-2" data-testid="invitation-list">
              {invitationsQuery.data?.map((inv) => (
                <li
                  key={inv.id}
                  data-testid="invitation-row"
                  className="flex items-center justify-between rounded-md border border-white/10 px-4 py-2 text-sm"
                >
                  <span>
                    {inv.email} <span className="text-foreground/50">as {inv.role}</span>
                  </span>
                  <span className="flex items-center gap-3">
                    <span data-testid="invitation-status" className="text-xs text-foreground/60">
                      {inv.status}
                      {inv.status === "pending" && ` · expires ${new Date(inv.expires_at).toLocaleDateString()}`}
                    </span>
                    {inv.status === "pending" && (
                      <button
                        data-testid="revoke-invitation-button"
                        className="text-xs text-red-300 underline"
                        onClick={() => revokeMutation.mutate(inv.id)}
                      >
                        Revoke
                      </button>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}

      <section className="text-xs text-foreground/50">
        <h2 className="mb-2 font-medium text-foreground/70">Roles</h2>
        <ul className="grid grid-cols-2 gap-1">
          {ROLES.map((r) => (
            <li key={r}>
              <span className="text-foreground/80">{r}</span> — {ROLE_DESCRIPTIONS[r]}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function RenameOrg({ organizationId, currentName }: { organizationId: string; currentName: string }) {
  const [name, setName] = useState(currentName);
  const queryClient = useQueryClient();
  useEffect(() => setName(currentName), [currentName]);

  const mutation = useMutation({
    mutationFn: async () => (await apiClient.patch<OrganizationOut>(`/organizations/${organizationId}`, { name })).data,
    onSuccess: async () => {
      toast.success("Organization renamed");
      queryClient.invalidateQueries({ queryKey: ["organization", organizationId] });
      await refreshCurrentUser(); // sidebar shows the org name from /auth/me
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  return (
    <form
      className="flex items-end gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        mutation.mutate();
      }}
    >
      <label className="flex flex-1 flex-col gap-1 text-sm">
        <span>Organization name</span>
        <input className="input" data-testid="org-name-input" value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <button
        type="submit"
        data-testid="rename-org-button"
        disabled={!name.trim() || name === currentName || mutation.isPending}
        className="rounded-md bg-white/90 px-4 py-2 text-sm font-medium text-background disabled:opacity-50"
      >
        Save
      </button>
    </form>
  );
}

function InviteForm({
  organizationId,
  grantable,
  onInvited,
}: {
  organizationId: string;
  grantable: OrgRole[];
  onInvited: () => void;
}) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<OrgRole>("viewer");
  const [link, setLink] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: async () =>
      (
        await apiClient.post<InvitationCreatedOut>(`/organizations/${organizationId}/invitations`, { email, role })
      ).data,
    onSuccess: (inv) => {
      setLink(`${window.location.origin}/invite/${inv.token}`);
      setEmail("");
      onInvited();
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  });

  return (
    <section className="rounded-lg border border-white/10 p-4">
      <h2 className="mb-3 text-sm font-medium text-foreground/70">Invite someone</h2>
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          setLink(null);
          mutation.mutate();
        }}
      >
        <label className="flex flex-1 flex-col gap-1 text-sm">
          <span>Email</span>
          <input
            className="input"
            type="email"
            data-testid="invite-email-input"
            placeholder="colleague@company.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          <span>Role</span>
          <select
            className="input"
            data-testid="invite-role-select"
            value={role}
            onChange={(e) => setRole(e.target.value as OrgRole)}
          >
            {grantable.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
        </label>
        <button
          type="submit"
          data-testid="invite-button"
          disabled={!email || mutation.isPending}
          className="rounded-md bg-white/90 px-4 py-2 text-sm font-medium text-background disabled:opacity-50"
        >
          {mutation.isPending ? "Creating…" : "Create invite link"}
        </button>
      </form>

      {link && (
        <div className="mt-4 flex flex-col gap-2 rounded-md bg-white/5 p-3 text-sm" data-testid="invite-link-panel">
          <p className="text-foreground/70">
            Send this link to them yourself — NEXUS AI does not send email. It is shown only once, works only for
            that email address, and expires in 7 days.
          </p>
          <div className="flex gap-2">
            <input readOnly className="input flex-1 font-mono text-xs" data-testid="invite-link" value={link} />
            <button
              type="button"
              className="rounded-md border border-white/20 px-3 text-xs"
              onClick={async () => {
                await navigator.clipboard.writeText(link);
                toast.success("Link copied");
              }}
            >
              Copy
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
