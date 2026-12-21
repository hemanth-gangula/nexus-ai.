"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { useAuthStore } from "@/lib/auth-store";
import { refreshCurrentUser, roleAtLeast, useActiveMembership } from "@/lib/roles";
import type { OrgRole } from "@/types/organizations";

const NAV_ITEMS: { href: string; label: string; minRole?: OrgRole }[] = [
  { href: "/dashboard", label: "Overview" },
  { href: "/dashboard/datasets", label: "Datasets" },
  { href: "/dashboard/documents", label: "Documents" },
  { href: "/dashboard/agents", label: "AI Agents" },
  { href: "/dashboard/automation", label: "Automation" },
  { href: "/dashboard/team", label: "Team" },
  { href: "/dashboard/audit", label: "Audit log", minRole: "admin" },
  { href: "/dashboard/ai-observability", label: "AI observability", minRole: "admin" },
  { href: "/dashboard/account", label: "Account" },
];

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const queryClient = useQueryClient();
  const hasHydrated = useAuthStore((s) => s.hasHydrated);
  const accessToken = useAuthStore((s) => s.accessToken);
  const user = useAuthStore((s) => s.user);
  const activeOrganizationId = useAuthStore((s) => s.activeOrganizationId);
  const setActiveOrganization = useAuthStore((s) => s.setActiveOrganization);
  const logout = useAuthStore((s) => s.logout);
  const membership = useActiveMembership();

  useEffect(() => {
    if (hasHydrated && !accessToken) {
      router.replace("/login");
    }
  }, [hasHydrated, accessToken, router]);

  // The persisted user (and so the role) can be stale: an admin may have
  // changed it, or removed this user, since the last sign-in.
  useEffect(() => {
    if (hasHydrated && accessToken) {
      void refreshCurrentUser();
    }
  }, [hasHydrated, accessToken]);

  if (!hasHydrated) {
    return <div className="flex min-h-screen items-center justify-center text-sm text-foreground/60">Loading…</div>;
  }

  if (!accessToken) {
    return null; // redirect effect above will navigate away
  }

  const memberships = user?.memberships ?? [];

  return (
    <div className="flex min-h-screen">
      <aside className="flex w-60 flex-col border-r border-white/10 p-4">
        <div className="mb-4 px-2 text-lg font-semibold">NEXUS AI</div>

        <div className="mb-6 px-2">
          {memberships.length > 1 ? (
            <select
              aria-label="Organization"
              data-testid="org-switcher"
              className="input w-full"
              value={activeOrganizationId ?? ""}
              onChange={(e) => {
                setActiveOrganization(e.target.value);
                // Everything cached belongs to the previous organization.
                queryClient.clear();
              }}
            >
              {memberships.map((m) => (
                <option key={m.organization_id} value={m.organization_id}>
                  {m.organization_name}
                </option>
              ))}
            </select>
          ) : (
            <div className="truncate text-sm" data-testid="org-name">
              {membership?.organization_name}
            </div>
          )}
          {membership && (
            <div className="mt-1 text-xs text-foreground/50">
              Your role: <span data-testid="current-role" className="text-foreground/80">{membership.role}</span>
            </div>
          )}
        </div>

        <nav className="flex flex-1 flex-col gap-1">
          {NAV_ITEMS.filter((item) => !item.minRole || roleAtLeast(membership?.role, item.minRole)).map((item) => (
            <Link
              key={item.href}
              href={item.href}
              data-testid={`nav-${item.href.split("/").pop()}`}
              className={`rounded-md px-3 py-2 text-sm ${
                pathname === item.href ? "bg-white/10" : "text-foreground/70 hover:bg-white/5"
              }`}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <div className="border-t border-white/10 pt-4 text-xs text-foreground/60">
          <div data-testid="current-user-email">{user?.email}</div>
          <button onClick={logout} data-testid="logout" className="mt-2 underline">
            Sign out
          </button>
        </div>
      </aside>
      <main className="flex-1 p-8">
        {user && memberships.length === 0 ? (
          <div className="max-w-lg text-sm text-foreground/70" data-testid="no-organization">
            You are not a member of any organization anymore. Ask an admin for a new invitation link.
          </div>
        ) : (
          children
        )}
      </main>
    </div>
  );
}
