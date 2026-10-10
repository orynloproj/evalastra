import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, clearSession, getAccessToken, getActiveTeamId, saveSession, setActiveTeamId } from "../services/api";
import type { Me, Membership } from "../types/api";

interface AuthState {
  me: Me | undefined;
  loading: boolean;
  team: Membership | undefined;
  teams: Membership[];
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  switchTeam: (teamId: string) => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [token, setToken] = useState(getAccessToken());
  const [teamId, setTeamId] = useState(getActiveTeamId());
  const meQuery = useQuery({
    queryKey: ["me", token],
    enabled: Boolean(token),
    queryFn: () => api<Me>("/api/v1/me"),
  });
  const teams = meQuery.data?.memberships ?? [];
  const team = teams.find((item) => item.team_id === teamId) ?? teams[0];

  const value = useMemo<AuthState>(
    () => ({
      me: meQuery.data,
      loading: Boolean(token) && meQuery.isLoading,
      team,
      teams,
      login: async (email, password) => {
        const body = await api<{ access_token: string; refresh_token: string }>("/api/v1/auth/login", {
          method: "POST",
          body: JSON.stringify({ email, password }),
        });
        saveSession(body.access_token, body.refresh_token);
        setToken(body.access_token);
      },
      logout: async () => {
        const refresh = localStorage.getItem("evalastra.refresh");
        if (refresh) {
          await api("/api/v1/auth/logout", { method: "POST", body: JSON.stringify({ refresh_token: refresh }) }).catch(() => undefined);
        }
        clearSession();
        setToken(null);
        queryClient.clear();
      },
      switchTeam: (next) => {
        setActiveTeamId(next);
        setTeamId(next);
        void queryClient.invalidateQueries({ queryKey: ["team"] });
      },
    }),
    [meQuery.data, meQuery.isLoading, queryClient, team, teams, token],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("AuthProvider is missing");
  return value;
}
