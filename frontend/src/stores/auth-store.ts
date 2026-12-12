import { create } from "zustand";
import { persist } from "zustand/middleware";

export interface Group {
  id: number;
  name: string;
}

export interface User {
  id: number;
  username: string;
  first_name: string;
  last_name: string;
  email: string;
  is_superuser: boolean;
  is_staff: boolean;
  groups: Group[];
  scopes: string[];
}

interface AuthState {
  user: User | null;
  accessToken: string | null;
  setAccessToken: (token: string) => void;
  setUser: (user: User) => void;
  hasScope: (scope: string) => boolean;
  login: (token: string, user: User) => void;
  logout: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      user: null,
      accessToken: null,
      setAccessToken: (token) => set({ accessToken: token }),
      setUser: (user) => set({ user }),
      hasScope: (scope) => {
        const u = get().user;
        if (!u) return false;
        if (u.is_superuser) return true;
        if (u.scopes.includes(scope)) return true;
        if (scope.endsWith(":read")) {
          const writeScope = `${scope.slice(0, -5)}:write`;
          return u.scopes.includes(writeScope);
        }
        return false;
      },
      login: (token, user) => set({ accessToken: token, user }),
      logout: () => set({ user: null, accessToken: null }),
    }),
    {
      // Persiste apenas perfil do usuário; accessToken permanece apenas em memória
      // e é renovado automaticamente via cookie HttpOnly no reload.
      name: "maanaim-auth",
      partialize: (s) => ({ user: s.user }),
    },
  ),
);
