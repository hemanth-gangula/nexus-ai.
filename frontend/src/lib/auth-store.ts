import { create } from "zustand";
import { persist } from "zustand/middleware";

interface Membership {
  organization_id: string;
  organization_name: string;
  role: "owner" | "admin" | "analyst" | "viewer";
}

interface User {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  memberships: Membership[];
}

interface AuthState {
  accessToken: string | null;
  refreshToken: string | null;
  user: User | null;
  activeOrganizationId: string | null;
  hasHydrated: boolean;
  setTokens: (accessToken: string, refreshToken: string) => void;
  setUser: (user: User) => void;
  setActiveOrganization: (organizationId: string) => void;
  logout: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      accessToken: null,
      refreshToken: null,
      user: null,
      activeOrganizationId: null,
      hasHydrated: false,
      setTokens: (accessToken, refreshToken) => set({ accessToken, refreshToken }),
      setUser: (user) =>
        set((state) => ({
          user,
          // Keep the selected org only while the user is still a member of it
          // (they may have been removed, or just left).
          activeOrganizationId: user.memberships.some((m) => m.organization_id === state.activeOrganizationId)
            ? state.activeOrganizationId
            : (user.memberships[0]?.organization_id ?? null),
        })),
      setActiveOrganization: (organizationId) => set({ activeOrganizationId: organizationId }),
      logout: () => set({ accessToken: null, refreshToken: null, user: null, activeOrganizationId: null }),
    }),
    { name: "nexus-ai-auth" }
  )
);

// Marks hydration-from-localStorage complete so consumers (e.g. the
// dashboard auth guard) can wait for it instead of redirecting based on a
// still-empty pre-hydration state.
useAuthStore.persist.onFinishHydration(() => {
  useAuthStore.setState({ hasHydrated: true });
});
if (useAuthStore.persist.hasHydrated()) {
  useAuthStore.setState({ hasHydrated: true });
}
