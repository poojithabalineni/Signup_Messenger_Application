import axios, { AxiosError } from "axios";
import type { BackendErrorResponse } from "../types/auth";

const rawBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? "").trim().replace(/\/+$/, "");

export const API_BASE_URL = rawBaseUrl
  ? rawBaseUrl.endsWith("/api")
    ? rawBaseUrl
    : `${rawBaseUrl}/api`
  : "/api";

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    "Content-Type": "application/json",
  },
  timeout: 15000,
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("lan_access_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  // Let the browser set multipart/form-data with the proper boundary for FormData uploads.
  if (config.data instanceof FormData && config.headers) {
    delete config.headers["Content-Type"];
    if (!config.timeout || config.timeout < 300000) {
      config.timeout = 300000;
    }
  }
  return config;
});

let refreshPromise: Promise<string | null> | null = null;

api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const original = error.config as (typeof error.config & { _retry?: boolean }) | undefined;
    if (
      error.response?.status === 401
      && original
      && !original._retry
      && !original.url?.includes("/auth/login")
      && !original.url?.includes("/auth/refresh")
    ) {
      original._retry = true;
      const refreshToken = localStorage.getItem("lan_refresh_token");
      if (refreshToken) {
        if (!refreshPromise) {
          refreshPromise = axios
            .post(`${API_BASE_URL}/auth/refresh`, { refresh_token: refreshToken })
            .then(({ data }) => {
              localStorage.setItem("lan_access_token", data.access_token);
              if (data.refresh_token) localStorage.setItem("lan_refresh_token", data.refresh_token);
              return data.access_token as string;
            })
            .catch(() => {
              ["lan_access_token", "lan_refresh_token", "lan_user"].forEach((k) => localStorage.removeItem(k));
              return null;
            })
            .finally(() => {
              refreshPromise = null;
            });
        }
        const nextToken = await refreshPromise;
        if (nextToken && original.headers) {
          original.headers.Authorization = `Bearer ${nextToken}`;
          return api(original);
        }
      }
    }
    return Promise.reject(error);
  }
);

/**
 * Extracts a safe, user-readable error message from an Axios error
 * without exposing internal stack traces or database details.
 */
export function extractApiErrorMessage(
  error: unknown,
  fallback = "Something went wrong. Please try again."
): string {
  if (!axios.isAxiosError(error)) {
    return fallback;
  }

  const axiosError = error as AxiosError<BackendErrorResponse>;

  if (!axiosError.response) {
    if (axiosError.code === "ECONNABORTED") {
      return "The request timed out. Please check your connection and try again.";
    }
    return "Unable to reach the server. Please verify the backend is running and try again.";
  }

  const { status, data } = axiosError.response;
  const detail = data?.detail;

  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }

  if (detail && !Array.isArray(detail) && typeof detail === "object") {
    if (detail.code === "DUPLICATE_ACCOUNT") {
      return "An account with this email address or username already exists.";
    }
    if (detail.message) {
      return detail.message;
    }
  }

  if (Array.isArray(detail) && detail.length > 0) {
    const messages = detail
      .map((item) => {
        if (!item?.msg) return null;
        return item.msg.replace(/^Value error,\s*/i, "");
      })
      .filter((msg): msg is string => Boolean(msg));

    if (messages.length > 0) {
      return messages.join(". ");
    }
  }

  if (status >= 500) {
    return "The server encountered an unexpected error. Please try again shortly.";
  }

  return fallback;
}

export default api;
