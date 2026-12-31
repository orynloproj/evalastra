const ACCESS = "evalastra.access";
const REFRESH = "evalastra.refresh";
const TEAM = "evalastra.team";

export function getAccessToken() {
  return localStorage.getItem(ACCESS);
}

export function getActiveTeamId() {
  return localStorage.getItem(TEAM);
}

export function setActiveTeamId(teamId: string) {
  localStorage.setItem(TEAM, teamId);
}

export function clearSession() {
  localStorage.removeItem(ACCESS);
  localStorage.removeItem(REFRESH);
}

export function saveSession(access: string, refresh: string) {
  localStorage.setItem(ACCESS, access);
  localStorage.setItem(REFRESH, refresh);
}

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function refreshAccess() {
  const refresh = localStorage.getItem(REFRESH);
  if (!refresh) return null;
  const response = await fetch("/api/v1/auth/refresh", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: refresh }),
  });
  if (!response.ok) {
    clearSession();
    return null;
  }
  const body = (await response.json()) as { access_token: string; refresh_token: string };
  saveSession(body.access_token, body.refresh_token);
  return body.access_token;
}

export async function api<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && init.body) headers.set("Content-Type", "application/json");
  const token = getAccessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(path, { ...init, headers });
  if (response.status === 401 && retry && !path.includes("/auth/login")) {
    const next = await refreshAccess();
    if (next) return api<T>(path, init, false);
  }
  if (!response.ok) {
    let code = "request_failed";
    let message = response.statusText || `Request failed (${response.status})`;
    const raw = await response.text();
    if (raw) {
      try {
        const body = JSON.parse(raw) as { code?: string; message?: string };
        code = body.code ?? code;
        message = body.message ?? message;
      } catch {
        message = raw;
      }
    }
    throw new ApiError(response.status, code, message);
  }
  if (response.headers.get("content-type")?.includes("text/csv")) {
    return (await response.text()) as T;
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const teamKey = (teamId: string | null, ...parts: unknown[]) => ["team", teamId, ...parts];
