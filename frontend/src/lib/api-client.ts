import axios, { type InternalAxiosRequestConfig } from "axios";

import { useAuthStore } from "@/lib/auth-store";

export const apiClient = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1",
  timeout: 15_000,
  // Lets sign-in responses set the HttpOnly refresh cookie. The cookie's
  // path limits it to /auth requests, so other calls don't carry it.
  withCredentials: true,
});

apiClient.interceptors.request.use((config) => {
  const token = useAuthStore.getState().accessToken;
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

type RetriableConfig = InternalAxiosRequestConfig & { _retried?: boolean };

// Requests whose 401 means "wrong credentials", not "session expired".
const NO_REFRESH = ["/auth/login", "/auth/register", "/auth/refresh", "/auth/logout", "/auth/change-password"];

// One refresh at a time: concurrent 401s wait for the same exchange, since
// each refresh token works only once (the server rotates it).
let refreshing: Promise<string | null> | null = null;

async function exchangeRefreshCookie(): Promise<string | null> {
  const legacy = useAuthStore.getState().legacyRefreshToken;
  try {
    // The browser sends the HttpOnly cookie; the page never sees it. A token
    // saved by the previous version goes in the body once, to move onto the cookie.
    const { data } = await axios.post<{ access_token: string }>(
      `${apiClient.defaults.baseURL}/auth/refresh`,
      legacy ? { refresh_token: legacy } : {},
      { timeout: 15_000, withCredentials: true },
    );
    useAuthStore.setState({ accessToken: data.access_token, legacyRefreshToken: null });
    return data.access_token;
  } catch (error) {
    // Only a real answer from the server ends the session. If the server
    // couldn't be reached, the cookie may still be good for the next load.
    if (axios.isAxiosError(error) && error.response) {
      useAuthStore.setState({ legacyRefreshToken: null });
      sessionRejected = true;
    }
    return null;
  }
}

let sessionRejected = false;

function refreshAccessToken(): Promise<string | null> {
  refreshing ??= exchangeRefreshCookie().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

/** On page load: gets an access token from the session cookie, or signs out locally. */
export async function restoreSession(): Promise<void> {
  sessionRejected = false;
  const token = await refreshAccessToken();
  if (!token && sessionRejected) useAuthStore.getState().logout();
}

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const config = error.config as RetriableConfig | undefined;
    const url = config?.url ?? "";
    if (error.response?.status === 401 && config && !config._retried && !NO_REFRESH.some((p) => url.includes(p))) {
      const token = await refreshAccessToken();
      if (token) {
        config._retried = true;
        config.headers.Authorization = `Bearer ${token}`;
        return apiClient(config);
      }
      useAuthStore.getState().logout();
    }
    return Promise.reject(error);
  }
);

/** Ends this session on the server (which also removes the cookie) and clears it locally. */
export async function signOut() {
  // keepalive: the request completes even if the tab closes right after the click.
  const request = fetch(`${apiClient.defaults.baseURL}/auth/logout`, {
    method: "POST",
    credentials: "include",
    keepalive: true,
  }).catch(() => undefined); // already signed out locally; the token expires on its own
  useAuthStore.getState().logout();
  await request;
}

export function extractErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail[0]?.msg) return detail[0].msg;
    if (error.response?.status === 503) return "This feature needs backend configuration that hasn't been completed yet.";
    if (error.code === "ECONNABORTED" || error.message === "Network Error") {
      return "Could not reach the server. Is the backend running?";
    }
  }
  return "Something went wrong. Please try again.";
}
