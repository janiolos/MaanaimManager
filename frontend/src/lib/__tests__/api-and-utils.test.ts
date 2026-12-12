import axios, { AxiosError, type AxiosResponse, type InternalAxiosRequestConfig } from "axios";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "@/lib/api";
import { escapeHtml } from "@/lib/utils";
import { useAuthStore } from "@/stores/auth-store";

describe("escapeHtml", () => {
  it("escapes HTML special characters to prevent DOM XSS", () => {
    expect(escapeHtml(`<script>alert("xss")</script>`)).toBe(
      "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;",
    );
    expect(escapeHtml("A & B 'C'")).toBe("A &amp; B &#39;C&#39;");
    expect(escapeHtml(null)).toBe("");
  });
});

describe("useAuthStore", () => {
  beforeEach(() => {
    useAuthStore.getState().logout();
    window.localStorage.clear();
  });

  it("grants implicit :read scope when user has :write and does not persist accessToken", () => {
    useAuthStore.getState().login("secret-token-in-memory", {
      id: 1,
      username: "tesoureiro",
      first_name: "Ana",
      last_name: "Silva",
      email: "ana@example.com",
      is_superuser: false,
      is_staff: false,
      groups: [],
      scopes: ["finance:write"],
    });

    expect(useAuthStore.getState().hasScope("finance:write")).toBe(true);
    expect(useAuthStore.getState().hasScope("finance:read")).toBe(true);
    expect(useAuthStore.getState().hasScope("pos:read")).toBe(false);

    const persisted = window.localStorage.getItem("maanaim-auth") ?? "";
    expect(persisted).not.toContain("secret-token-in-memory");
  });
});

describe("api concurrent 401 refresh", () => {
  const originalAdapter = api.defaults.adapter;

  beforeEach(() => {
    useAuthStore.getState().login("expired-token", {
      id: 2,
      username: "op",
      first_name: "Op",
      last_name: "",
      email: "",
      is_superuser: false,
      is_staff: false,
      groups: [],
      scopes: ["pos:read"],
    });
  });

  afterEach(() => {
    api.defaults.adapter = originalAdapter;
    vi.restoreAllMocks();
  });

  it("deduplicates concurrent 401 refreshes and retries all parallel requests", async () => {
    const refreshSpy = vi.spyOn(axios, "post").mockImplementation(async () => {
      await new Promise((resolve) => setTimeout(resolve, 25));
      return {
        data: { access_token: "fresh-token" },
        status: 200,
        statusText: "OK",
        headers: {},
        config: {} as InternalAxiosRequestConfig,
      } as AxiosResponse;
    });

    api.defaults.adapter = async (config) => {
      const auth = String(config.headers?.Authorization ?? "");
      if (auth === "Bearer expired-token") {
        throw new AxiosError("Unauthorized", "ERR_BAD_REQUEST", config, null, {
          status: 401,
          statusText: "Unauthorized",
          headers: {},
          config,
          data: { detail: "Token expirado" },
        });
      }
      return {
        data: { ok: true, url: config.url, auth },
        status: 200,
        statusText: "OK",
        headers: {},
        config,
      };
    };

    const [r1, r2, r3] = await Promise.all([
      api.get("/pos/dashboard"),
      api.get("/pos/locais"),
      api.get("/pos/vendas"),
    ]);

    expect(refreshSpy).toHaveBeenCalledTimes(1);
    expect(r1.data).toEqual({ ok: true, url: "/pos/dashboard", auth: "Bearer fresh-token" });
    expect(r2.data).toEqual({ ok: true, url: "/pos/locais", auth: "Bearer fresh-token" });
    expect(r3.data).toEqual({ ok: true, url: "/pos/vendas", auth: "Bearer fresh-token" });
  });
});
