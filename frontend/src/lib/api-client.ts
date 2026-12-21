import axios, { type InternalAxiosRequestConfig } from "axios";

import { useAuthStore } from "@/lib/auth-store";

export const apiClient = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1",
  timeout: 15_000,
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

async function refreshAccessToken(): Promise<string | null> {
  const refreshToken = useAuthStore.getState().refreshToken;
  if (!refreshToken) return null;
  try {
    const { data } = await axios.post<{ access_token: string; refresh_token: string }>(
      `${apiClient.defaults.baseURL}/auth/refresh`,
      { refresh_token: refreshToken },
      { timeout: 15_000 },
    );
    useAuthStore.getState().setTokens(data.access_token, data.refresh_token);
    return data.access_token;
  } catch {
    return null;
  }
}

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const config = error.config as RetriableConfig | undefined;
    const url = config?.url ?? "";
    if (error.response?.status === 401 && config && !config._retried && !NO_REFRESH.some((p) => url.includes(p))) {
      refreshing ??= refreshAccessToken().finally(() => {
        refreshing = null;
      });
      const token = await refreshing;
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

/** Ends this session on the server too, then clears it locally. */
export async function signOut() {
  const refreshToken = useAuthStore.getState().refreshToken;
  useAuthStore.getState().logout();
  if (refreshToken) {
    try {
      await axios.post(`${apiClient.defaults.baseURL}/auth/logout`, { refresh_token: refreshToken }, { timeout: 5_000 });
    } catch {
      // Already signed out locally; the token expires on its own.
    }
  }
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
