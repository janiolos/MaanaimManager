import type { AxiosInstance, AxiosRequestConfig } from "axios";
import axios from "axios";

import { useAuthStore } from "@/stores/auth-store";
import { useEventoStore } from "@/stores/evento-store";

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";

export const api: AxiosInstance = axios.create({
  baseURL: BASE_URL,
  withCredentials: true,
  headers: { "Content-Type": "application/json" },
});

let refreshPromise: Promise<string> | null = null;

/** Renova o access token via cookie HttpOnly, deduplicando chamadas concorrentes. */
export async function refreshAccessToken(): Promise<string> {
  if (refreshPromise) return refreshPromise;
  refreshPromise = axios
    .post<{ access_token: string }>(`${BASE_URL}/auth/refresh`, null, {
      withCredentials: true,
    })
    .then((res) => {
      const token = res.data.access_token;
      useAuthStore.getState().setAccessToken(token);
      return token;
    })
    .finally(() => {
      refreshPromise = null;
    });
  return refreshPromise;
}

/** Baixa arquivo protegido da API via Bearer token e abre em nova aba. */
export async function openAuthenticatedFile(apiPath: string): Promise<void> {
  const res = await api.get<Blob>(apiPath, { responseType: "blob" });
  const objectUrl = URL.createObjectURL(res.data);
  const popup = window.open(objectUrl, "_blank", "noopener,noreferrer");
  if (!popup) {
    const link = document.createElement("a");
    link.href = objectUrl;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    document.body.appendChild(link);
    link.click();
    link.remove();
  }
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
}

// Request: anexa Authorization + X-Evento-Id
api.interceptors.request.use((config) => {
  const token = useAuthStore.getState().accessToken;
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  const eventoId = useEventoStore.getState().eventoId;
  if (eventoId !== null) {
    config.headers["X-Evento-Id"] = String(eventoId);
  }
  return config;
});

// Response: em 401 tenta refresh compartilhado uma vez (suporta múltiplas requests paralelas)
api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error.config as (AxiosRequestConfig & { _retried?: boolean }) | undefined;
    const url = original?.url ?? "";
    if (
      error.response?.status === 401 &&
      original &&
      !original._retried &&
      !url.includes("/auth/login") &&
      !url.includes("/auth/refresh")
    ) {
      original._retried = true;
      try {
        const newToken = await refreshAccessToken();
        original.headers = original.headers ?? {};
        (original.headers as Record<string, string>).Authorization = `Bearer ${newToken}`;
        return api(original);
      } catch (refreshError) {
        useAuthStore.getState().logout();
        return Promise.reject(refreshError);
      }
    }
    return Promise.reject(error);
  },
);
