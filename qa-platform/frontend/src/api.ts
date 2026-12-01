const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export type Branding = { primary_color?: string };
export type Me = {
  username: string;
  campaign: { id: number; slug: string; name: string; branding: Branding };
};
export type InteractionSummary = {
  id: number;
  channel: "chat" | "email";
  agent_name: string;
  occurred_at: string;
  preview: string;
  ai_total: number | null;
  alert_count: number;
  evaluated: boolean;
};
export type CriterionView = {
  id: string;
  description: string;
  weight: number;
  critical: boolean;
  score: number | null;
  evidence: string;
};
export type Alert = { type: string; severity: "low" | "medium" | "high"; evidence: string };
export type Evaluation = {
  status: string;
  ai_total: number | null;
  rubric_version: number;
  criteria: CriterionView[];
  alerts: Alert[];
};
export type InteractionDetail = {
  id: number;
  channel: "chat" | "email";
  agent_name: string;
  occurred_at: string;
  content: string;
  evaluation: Evaluation | null;
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(
  path: string,
  options: { method?: string; token?: string; body?: unknown } = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method: options.method ?? "GET",
      headers: {
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(options.token ? { Authorization: `Bearer ${options.token}` } : {}),
      },
      body: options.body ? JSON.stringify(options.body) : undefined,
    });
  } catch {
    throw new ApiError(0, "No se pudo conectar con el servidor. Revisa que el backend esté activo.");
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const detail = typeof data?.detail === "string" ? data.detail : "Algo salió mal. Intenta de nuevo.";
    throw new ApiError(response.status, detail);
  }
  return response.json() as Promise<T>;
}

export const login = (username: string, password: string) =>
  request<{ access_token: string }>("/auth/login", {
    method: "POST",
    body: { username, password },
  });

export const getMe = (token: string) => request<Me>("/me", { token });

export const listInteractions = (token: string) =>
  request<InteractionSummary[]>("/interactions", { token });

export const getInteraction = (token: string, id: number) =>
  request<InteractionDetail>(`/interactions/${id}`, { token });
