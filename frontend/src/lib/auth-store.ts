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
  // Kept in memory only, never in localStorage. The refresh token is an
  // HttpOnly cookie the page can't read; on load the session is restored
  // by exchanging that cookie for a new access token (restoreSession).
  accessToken: string | null;
  // A refresh token saved by the previous version of the app, in
  // localStorage. Sent once to move the session onto the cookie, then dropped.
  legacyRefreshToken: string | null;
  user: User | null;
  activeOrganizationId: string | null;
  // True once the stored state is loaded and the session restore (if any)
  // has finished: until then, whether the user is signed in isn't known.
  hasHydrated: boolean;
  setAccessToken: (accessToken: string) => void;
  setUser: (user: User) => void;
  setActiveOrganization: (organizationId: string) => void;
  logout: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      accessToken: null,
      legacyRefreshToken: null,
      user: null,
      activeOrganizationId: null,
      hasHydrated: false,
      setAccessToken: (accessToken) => set({ accessToken }),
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
      logout: () => set({ accessToken: null, legacyRefreshToken: null, user: null, activeOrganizationId: null }),
    }),
    {
      name: "nexus-ai-auth",
      version: 1,
      // No tokens in localStorage, apart from a not-yet-moved legacy one.
      partialize: (s) => ({
        user: s.user,
        activeOrganizationId: s.activeOrganizationId,
        legacyRefreshToken: s.legacyRefreshToken,
      }),
      migrate: (persisted, version) => {
        const old = (persisted ?? {}) as Record<string, unknown>;
        return {
          user: (old.user as User | null) ?? null,
          activeOrganizationId: (old.activeOrganizationId as string | null) ?? null,
          // Version 0 stored both tokens; only the refresh token is worth moving.
          legacyRefreshToken: ((version === 0 ? old.refreshToken : old.legacyRefreshToken) as string | null) ?? null,
        };
      },
    }
  )
);

async function finishHydration() {
  const { user, legacyRefreshToken, accessToken } = useAuthStore.getState();
  // Only someone who signed in before can have a session cookie; skip the
  // request for everyone else (the cookie itself is invisible to the page).
  if (!accessToken && (user || legacyRefreshToken)) {
    const { restoreSession } = await import("@/lib/api-client");
    await restoreSession();
  }
  useAuthStore.setState({ hasHydrated: true });
}

useAuthStore.persist.onFinishHydration(() => {
  void finishHydration();
});
if (useAuthStore.persist.hasHydrated()) {
  void finishHydration();
}
