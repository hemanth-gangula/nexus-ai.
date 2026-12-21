import { apiClient } from "@/lib/api-client";
import { useAuthStore } from "@/lib/auth-store";
import type { UserOut } from "@/types/auth";
import type { OrgRole } from "@/types/organizations";

// Mirrors backend/app/security/rbac.py. The UI uses this only to hide or
// disable controls; the backend is what actually enforces every rule.
const ROLE_RANK: Record<OrgRole, number> = { viewer: 0, analyst: 1, admin: 2, owner: 3 };

export const ROLES: OrgRole[] = ["viewer", "analyst", "admin", "owner"];

export const ROLE_DESCRIPTIONS: Record<OrgRole, string> = {
  viewer: "View data and ask questions",
  analyst: "Upload and change data, reports, alerts",
  admin: "Manage people, approve automation, audit log",
  owner: "Everything, including owners",
};

export function roleAtLeast(role: OrgRole | undefined | null, minimum: OrgRole): boolean {
  return !!role && ROLE_RANK[role] >= ROLE_RANK[minimum];
}

/** The signed-in user's membership in the currently selected organization. */
export function useActiveMembership() {
  const user = useAuthStore((s) => s.user);
  const activeOrganizationId = useAuthStore((s) => s.activeOrganizationId);
  return user?.memberships.find((m) => m.organization_id === activeOrganizationId) ?? null;
}

/** Re-fetches /auth/me so memberships and roles changed by someone else
 * (or by accepting an invitation) show up without signing out. */
export async function refreshCurrentUser(): Promise<UserOut | null> {
  try {
    const { data } = await apiClient.get<UserOut>("/auth/me");
    useAuthStore.getState().setUser(data);
    return data;
  } catch {
    return null;
  }
}
