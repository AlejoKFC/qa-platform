// Same-origin by default: Vite (vite.config.ts) forwards /api to the backend.
const API_URL = import.meta.env.VITE_API_URL ?? "/api";

export type Branding = { primary_color?: string };
export type Channel = "chat" | "ticket";
export type ReviewStatus = "pending" | "on_hold" | "approved" | "corrected";
export type Me = {
  username: string;
  campaign: { id: number; slug: string; name: string; branding: Branding; channels: Channel[] };
};
export type InteractionSummary = {
  id: number;
  channel: Channel;
  agent_id: number;
  agent_name: string;
  occurred_at: string;
  preview: string;
  ai_total: number | null;
  total: number | null;
  status: ReviewStatus | null;
  alert_count: number;
  has_high_alert: boolean;
  topic: string | null;
  evaluated: boolean;
};
export type InteractionPage = { items: InteractionSummary[]; total: number; limit: number; offset: number };
export type ListView = "queue" | "all";
export type StatusFilter = "open" | "pending" | "on_hold" | "reviewed" | "not_analyzed";
export type ListFilter = {
  channel?: Channel;
  agentId?: number;
  view?: ListView;
  status?: StatusFilter;
  alerts?: "any" | "high";
  scoreBelow?: number;
  topic?: string;
  limit?: number;
  offset?: number;
};
export type CriterionView = {
  id: string;
  name: string;
  description: string;
  source: string | null;
  source_ref: string | null;
  quotes: string[];
  weight: number;
  critical: boolean;
  score: number | null;
  evidence: string;
  applicable: boolean;
  final_score: number | null;
};
export type Alert = { type: string; severity: "low" | "medium" | "high"; evidence: string };
export type Evaluation = {
  status: ReviewStatus;
  ai_total: number | null;
  final_total: number | null;
  rubric_version: number;
  provider: string;
  rubric_source_filename: string | null;
  review_seconds: number | null;
  review_note: string | null;
  analyzed_chars: number | null; // set when the AI only read the beginning and the end
  topic: string | null; // main contact reason, from the campaign's closed list
  criteria: CriterionView[];
  alerts: Alert[];
};
export type InteractionDetail = {
  id: number;
  channel: Channel;
  agent_id: number;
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

export async function request<T>(
  path: string,
  options: { method?: string; token?: string; body?: unknown; form?: FormData } = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method: options.method ?? "GET",
      headers: {
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(options.token ? { Authorization: `Bearer ${options.token}` } : {}),
      },
      body: options.form ?? (options.body ? JSON.stringify(options.body) : undefined),
    });
  } catch {
    throw new ApiError(0, "Could not reach the server. Make sure the backend is running.");
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const detail = typeof data?.detail === "string" ? data.detail : "Something went wrong. Please try again.";
    throw new ApiError(response.status, detail);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const login = (username: string, password: string) =>
  request<{ access_token: string }>("/auth/login", {
    method: "POST",
    body: { username, password },
  });

export const getMe = (token: string) => request<Me>("/me", { token });
export const refreshSession = (token: string) =>
  request<{ access_token: string }>("/auth/refresh", { method: "POST", token });

export const listInteractions = (token: string, filter: ListFilter = {}) => {
  const params = new URLSearchParams();
  if (filter.channel) params.set("channel", filter.channel);
  if (filter.agentId !== undefined) params.set("agent_id", String(filter.agentId));
  if (filter.view) params.set("view", filter.view);
  if (filter.status) params.set("status", filter.status);
  if (filter.alerts) params.set("alerts", filter.alerts);
  if (filter.scoreBelow !== undefined) params.set("score_below", String(filter.scoreBelow));
  if (filter.topic) params.set("topic", filter.topic);
  if (filter.limit !== undefined) params.set("limit", String(filter.limit));
  if (filter.offset !== undefined) params.set("offset", String(filter.offset));
  const query = params.toString();
  return request<InteractionPage>(`/interactions${query ? `?${query}` : ""}`, { token });
};

export const getInteraction = (token: string, id: number) =>
  request<InteractionDetail>(`/interactions/${id}`, { token });

export type ReviewMetrics = {
  evaluated: number;
  reviewed: number;
  approved_unchanged: number;
  corrected: number;
  on_hold: number;
  concordance: number | null;
  mean_abs_error_total: number | null;
  avg_review_seconds: number | null;
  baseline_seconds: number | null;
  estimated_seconds_saved: number | null;
  providers: string[];
};

export const startReview = (token: string, id: number) =>
  request<void>(`/interactions/${id}/review/start`, { method: "POST", token });

export const submitReview = (
  token: string,
  id: number,
  body: {
    action: "approve" | "correct" | "hold";
    scores?: Record<string, number>;
    note?: string;
    active_seconds?: number;
  },
) => request<Evaluation>(`/interactions/${id}/review`, { method: "POST", token, body });

export const getMetrics = (token: string) => request<ReviewMetrics>("/metrics/review", { token });

export type AgentSummary = { id: number; full_name: string; evaluated: number; qa_avg: number | null };
export type RankingEntry = { rank: number; agent_id: number; full_name: string; qa_avg: number; evaluated: number };
export type Ranking = { min_sample: number; entries: RankingEntry[] };
export type CriterionAverage = { id: string; description: string; average: number; samples: number };
export type HistoryItem = {
  interaction_id: number;
  channel: Channel;
  occurred_at: string;
  preview: string;
  total: number | null;
  status: ReviewStatus | null;
  alert_count: number;
};
export type AgentProfile = {
  id: number;
  full_name: string;
  interactions_total: number;
  evaluated: number;
  reviewed: number;
  qa_avg: number | null;
  alerts_total: number;
  small_sample: boolean;
  min_sample: number;
  strengths: CriterionAverage[];
  improvements: CriterionAverage[];
  history: HistoryItem[];
};

export const searchAgents = (token: string, search: string) =>
  request<AgentSummary[]>(`/agents?search=${encodeURIComponent(search)}&limit=8`, { token });
export const getRanking = (token: string) => request<Ranking>("/agents/ranking", { token });
export const getAgent = (token: string, id: number) => request<AgentProfile>(`/agents/${id}`, { token });

export type TopicStat = {
  topic: string;
  count: number;
  share: number;
  average_score: number | null;
  high_alerts: number;
  previous_count: number;
};
export type TopicsSummary = { days: number; topics: TopicStat[]; available: string[] };
export const getTopics = (token: string, days = 30) => request<TopicsSummary>(`/topics?days=${days}`, { token });
