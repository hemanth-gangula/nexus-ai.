"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { AuthShell } from "@/components/auth-shell";
import { apiClient, extractErrorMessage } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import { refreshCurrentUser } from "@/lib/roles";
import type { InvitationPreviewOut } from "@/types/organizations";

export default function InvitePage() {
  const { token } = useParams<{ token: string }>();
  const router = useRouter();
  const hasHydrated = useAuthStore((s) => s.hasHydrated);
  const accessToken = useAuthStore((s) => s.accessToken);
  const user = useAuthStore((s) => s.user);
  const setActiveOrganization = useAuthStore((s) => s.setActiveOrganization);
  const [accepting, setAccepting] = useState(false);

  const preview = useQuery({
    queryKey: ["invitation", token],
    queryFn: async () => (await apiClient.get<InvitationPreviewOut>(`/invitations/${token}`)).data,
    retry: false,
  });

  async function accept() {
    setAccepting(true);
    try {
      const { data } = await apiClient.post<{ organization_id: string }>("/invitations/accept", { token });
      await refreshCurrentUser();
      setActiveOrganization(data.organization_id);
      toast.success(`You joined ${preview.data?.organization_name}`);
      router.push("/dashboard");
    } catch (error) {
      toast.error(extractErrorMessage(error));
      setAccepting(false);
    }
  }

  const inv = preview.data;
  const signedInAsInvitee = !!user && !!inv && user.email.toLowerCase() === inv.email;

  return (
    <AuthShell
      title={inv ? `Join ${inv.organization_name}` : "Your invitation"}
      subtitle={
        inv ? (
          <span data-testid="invite-summary">
            You have been invited as <span className="font-medium text-foreground">{inv.role}</span> ({inv.email}).
          </span>
        ) : undefined
      }
    >
      {preview.isLoading && <p className="text-sm text-muted-foreground">Checking your invitation…</p>}
      {preview.error && (
        <p className="rounded-md border border-danger/20 bg-danger/10 p-3 text-sm text-danger" data-testid="invite-error">
          {extractErrorMessage(preview.error)}
        </p>
      )}

      {inv &&
        (inv.status !== "pending" ? (
          <p className="rounded-md border border-danger/20 bg-danger/10 p-3 text-sm text-danger" data-testid="invite-error">
            This invitation has been {inv.status}. Ask an admin for a new link.
          </p>
        ) : !hasHydrated ? null : accessToken && signedInAsInvitee ? (
          <button data-testid="accept-invite-button" disabled={accepting} onClick={accept} className="btn-primary h-10 w-full">
            {accepting ? "Joining…" : `Join ${inv.organization_name}`}
          </button>
        ) : accessToken && user ? (
          <p className="rounded-md border border-warning/25 bg-warning/10 p-3 text-sm text-foreground">
            You are signed in as {user.email}, but this invitation is for {inv.email}. Sign out and sign in with that
            account to accept it.
          </p>
        ) : (
          <div className="flex flex-col gap-4 text-sm">
            <Link
              href={`/register?invite=${encodeURIComponent(token)}&email=${encodeURIComponent(inv.email)}`}
              data-testid="invite-register-link"
              className="btn-primary h-10 w-full"
            >
              Create an account to join
            </Link>
            <p className="text-center text-muted-foreground">
              Already have an account with {inv.email}?{" "}
              <Link href={`/login?next=${encodeURIComponent(`/invite/${token}`)}`} className="link">
                Sign in
              </Link>{" "}
              and open this link again.
            </p>
          </div>
        ))}
    </AuthShell>
  );
}
