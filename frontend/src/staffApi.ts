import { request } from "./api";

export type Role = "developer" | "manager";
export type CampaignStatus = "draft" | "pending_approval" | "active" | "rejected";
export type StaffMe = { username: string; display_name: string; role: Role };

export type RubricCriterion = {
  id: string;
  name: string;
  description: string;
  weight: number;
  critical: boolean;
  source: string | null;
  source_ref: string | null;
};
export type Upload = {
  id: number;
  filename: string;
  size_bytes: number;
  sha256: string;
  analysis_status: "pending" | "succeeded" | "failed";
  analysis_method: string | null;
  analysis_error: string | null;
  analysis_hints: string[];
  criteria: RubricCriterion[] | null;
  warnings: string[];
  created_at: string;
};
export type CampaignItem = {
  id: number;
  slug: string;
  name: string;
  department: string | null;
  status: CampaignStatus;
  channels: string[];
  primary_color: string | null;
  analysts_count: number;
  created_at: string;
};
export type CampaignOverview = {
  interactions: number;
  analyzed: number;
  awaiting_decision: number;
  reviewed: number;
  last_import_at: string | null;
  last_import_by: string | null;
  report_recipients: number;
  slack_connected: boolean;
};
export type CampaignDetail = CampaignItem & {
  overview: CampaignOverview | null;
  description: string | null;
  language: string;
  latest_upload: Upload | null;
  active_rubric: {
    version: number;
    source_filename: string | null;
    analysis_method: string | null;
    criteria: RubricCriterion[];
  } | null;
  analysts: { username: string; is_active: boolean; created_at: string }[];
  review: {
    requested_by: string | null;
    requested_at: string | null;
    reviewed_by: string | null;
    reviewed_at: string | null;
    review_note: string | null;
  };
};
export type Basics = {
  name: string;
  department: string;
  description: string;
  channels: string[];
  language: "en" | "es";
  primary_color: string | null;
};

export const staffLogin = (username: string, password: string) =>
  request<{ access_token: string }>("/staff/auth/login", { method: "POST", body: { username, password } });
export const staffMe = (token: string) => request<StaffMe>("/staff/me", { token });
export const listCampaigns = (token: string) => request<CampaignItem[]>("/staff/campaigns", { token });
export const getCampaign = (token: string, id: number) => request<CampaignDetail>(`/staff/campaigns/${id}`, { token });
export const createCampaign = (token: string, body: Basics) =>
  request<CampaignDetail>("/staff/campaigns", { method: "POST", token, body });
export const updateCampaign = (token: string, id: number, body: Basics) =>
  request<CampaignDetail>(`/staff/campaigns/${id}`, { method: "PUT", token, body });
export const uploadRubric = (token: string, id: number, file: File) => {
  const form = new FormData();
  form.append("file", file);
  return request<Upload>(`/staff/campaigns/${id}/rubric`, { method: "POST", token, form });
};
export const retryRubric = (token: string, id: number) =>
  request<Upload>(`/staff/campaigns/${id}/rubric/retry`, { method: "POST", token });
export const submitCampaign = (token: string, id: number) =>
  request<CampaignDetail>(`/staff/campaigns/${id}/submit`, { method: "POST", token });
export const approveCampaign = (token: string, id: number) =>
  request<CampaignDetail>(`/staff/campaigns/${id}/approve`, { method: "POST", token });
export const rejectCampaign = (token: string, id: number, note: string) =>
  request<CampaignDetail>(`/staff/campaigns/${id}/reject`, { method: "POST", token, body: { note } });
export const addAnalyst = (token: string, id: number, username: string, password: string) =>
  request<CampaignDetail>(`/staff/campaigns/${id}/analysts`, { method: "POST", token, body: { username, password } });

export type ReportRun = {
  id: number;
  report_date: string;
  trigger: "scheduled" | "manual";
  status: "sent" | "failed";
  recipients: string[];
  error: string | null;
  created_at: string;
};
export type ReportSettings = {
  recipients: string[];
  send_time: string;
  timezone: string;
  email_configured: boolean;
  allowed_domains: string[];
  recipients_changed_by: string | null;
  recipients_changed_at: string | null;
  default_date: string;
  runs: ReportRun[];
};
export type ReportPreview = { report_date: string; subject: string; html: string };

const reportsPath = (id: number) => `/staff/campaigns/${id}/reports`;
export const getReportSettings = (token: string, id: number) => request<ReportSettings>(reportsPath(id), { token });
export const saveRecipients = (token: string, id: number, recipients: string[]) =>
  request<string[]>(`${reportsPath(id)}/recipients`, { method: "PUT", token, body: { recipients } });
export const previewReport = (token: string, id: number, date: string) =>
  request<ReportPreview>(`${reportsPath(id)}/preview?date=${encodeURIComponent(date)}`, { token });
export const sendReport = (token: string, id: number, date: string) =>
  request<ReportRun>(`${reportsPath(id)}/send`, { method: "POST", token, body: { report_date: date } });

export type CampaignTopics = { topics: string[]; custom: boolean };
export type SlackStatus = {
  configured: boolean;
  hint: string | null;
  connected_at: string | null;
  last_sent_at: string | null;
  last_error: string | null;
};
const settingsPath = (id: number) => `/staff/campaigns/${id}`;
export const getCampaignTopics = (token: string, id: number) =>
  request<CampaignTopics>(`${settingsPath(id)}/topics`, { token });
export const saveCampaignTopics = (token: string, id: number, topics: string[]) =>
  request<CampaignTopics>(`${settingsPath(id)}/topics`, { method: "PUT", token, body: { topics } });
export const getSlack = (token: string, id: number) => request<SlackStatus>(`${settingsPath(id)}/slack`, { token });
export const connectSlack = (token: string, id: number, webhookUrl: string) =>
  request<SlackStatus>(`${settingsPath(id)}/slack`, { method: "PUT", token, body: { webhook_url: webhookUrl } });
export const disconnectSlack = (token: string, id: number) =>
  request<void>(`${settingsPath(id)}/slack`, { method: "DELETE", token });
export const testSlack = (token: string, id: number) =>
  request<void>(`${settingsPath(id)}/slack/test`, { method: "POST", token });

export const refreshStaffSession = (token: string) =>
  request<{ access_token: string }>("/staff/auth/refresh", { method: "POST", token });

export type ImportResult = {
  dry_run: boolean;
  rows: number;
  imported: number;
  skipped_existing: number;
  new_agents: string[];
  errors: number;
  error_messages: string[];
  redactions: Record<string, number>;
  batch_id: number | null;
};
export type ImportBatch = {
  id: number;
  filename: string | null;
  rows: number;
  imported: number;
  skipped_existing: number;
  errors: number;
  new_agents: number;
  redactions: Record<string, number>;
  created_by: string;
  created_at: string;
};
const importsPath = (id: number) => `/staff/campaigns/${id}/imports`;
export const listImports = (token: string, id: number) => request<ImportBatch[]>(importsPath(id), { token });
export const importInteractions = (token: string, id: number, file: File, dryRun: boolean) => {
  const form = new FormData();
  form.append("file", file);
  return request<ImportResult>(`${importsPath(id)}?dry_run=${dryRun}`, { method: "POST", token, form });
};
export const deleteCampaign = (token: string, id: number) =>
  request<void>(`/staff/campaigns/${id}`, { method: "DELETE", token });
