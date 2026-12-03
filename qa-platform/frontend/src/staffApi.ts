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
export type CampaignDetail = CampaignItem & {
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
