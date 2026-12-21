"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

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
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-4 px-6">
      {preview.isLoading && <p className="text-sm text-foreground/60">Checking your invitation…</p>}
      {preview.error && (
        <p className="text-sm text-red-400" data-testid="invite-error">
          {extractErrorMessage(preview.error)}
        </p>
      )}

      {inv && (
        <>
          <h1 className="text-2xl font-semibold">Join {inv.organization_name}</h1>
          <p className="text-sm text-foreground/60" data-testid="invite-summary">
            You have been invited as <span className="text-foreground/90">{inv.role}</span> ({inv.email}).
          </p>

          {inv.status !== "pending" ? (
            <p className="text-sm text-red-400" data-testid="invite-error">
              This invitation has been {inv.status}. Ask an admin for a new link.
            </p>
          ) : !hasHydrated ? null : accessToken && signedInAsInvitee ? (
            <button
              data-testid="accept-invite-button"
              disabled={accepting}
              onClick={accept}
              className="rounded-md bg-white/90 px-4 py-2 font-medium text-background disabled:opacity-50"
            >
              {accepting ? "Joining…" : `Join ${inv.organization_name}`}
            </button>
          ) : accessToken && user ? (
            <p className="text-sm text-foreground/70">
              You are signed in as {user.email}, but this invitation is for {inv.email}. Sign out and sign in with
              that account to accept it.
            </p>
          ) : (
            <div className="flex flex-col gap-2 text-sm">
              <Link
                href={`/register?invite=${encodeURIComponent(token)}&email=${encodeURIComponent(inv.email)}`}
                data-testid="invite-register-link"
                className="rounded-md bg-white/90 px-4 py-2 text-center font-medium text-background"
              >
                Create an account to join
              </Link>
              <p className="text-foreground/60">
                Already have an account with {inv.email}?{" "}
                <Link href={`/login?next=${encodeURIComponent(`/invite/${token}`)}`} className="underline">
                  Sign in
                </Link>{" "}
                and open this link again.
              </p>
            </div>
          )}
        </>
      )}
    </main>
  );
}
