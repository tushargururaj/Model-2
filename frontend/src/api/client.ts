import type {
  AdminAuditRecordsResponse,
  AppConfigItem,
  AuditPrioritizeRequest,
  AuditPrioritizeResponse,
  AuthUser,
  ClaimDetail,
  ClaimsListResponse,
  CommunityDashboardResponse,
  ForgotPasswordResponse,
  GmwFeatureCollection,
  InspectionScheduleItem,
  LedgerResponse,
  LoginPortal,
  LoginResponse,
  OfficialDecisionType,
  UserRole,
  ValidationResponse,
  Verdict,
  WriteActionResponse,
} from "../types/tideproof";

const rawBaseUrl = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "http://localhost:8000";
export const API_BASE = rawBaseUrl.replace(/\/+$/, "");
const TOKEN_STORAGE_KEY = "tideproof_auth_token";

export function getStoredToken(): string | null {
  return window.localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export function resolveApiUrl(path: string): string {
  if (path.startsWith("http://") || path.startsWith("https://")) {
    return path;
  }
  const normalized = path.startsWith("/") ? path : `/${path}`;
  return `${API_BASE}${normalized}`;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getStoredToken();
  const isFormData = typeof FormData !== "undefined" && init?.body instanceof FormData;
  const authHeader: Record<string, string> = token
    ? { Authorization: `Bearer ${token}` }
    : {};

  let res: Response;
  try {
    res = await fetch(resolveApiUrl(path), {
      ...init,
      headers: {
        ...(isFormData ? {} : { "Content-Type": "application/json" }),
        ...authHeader,
        ...init?.headers,
      },
    });
  } catch (err) {
    if (err instanceof Error && err.name === "AbortError") {
      throw err;
    }
    throw new Error(
      `Unable to reach TideProof API at ${API_BASE || window.location.origin}. Check backend status or CORS configuration.`
    );
  }

  if (!res.ok) {
    const text = await res.text();
    let msg = text || res.statusText;
    try {
      const parsed = JSON.parse(text) as { detail?: string | Array<{ msg?: string }> };
      if (typeof parsed.detail === "string") {
        msg = parsed.detail;
      } else if (Array.isArray(parsed.detail)) {
        msg = parsed.detail.map((d) => d.msg ?? JSON.stringify(d)).join("; ");
      }
    } catch {
      // keep raw text
    }
    throw new Error(msg || `Request failed (${res.status})`);
  }
  return (await res.json()) as T;
}

export async function checkBackendHealth(signal?: AbortSignal): Promise<{ status: string; service: string; environment?: string }> {
  return requestJson("/health", { signal });
}

export async function loginUser(
  username: string,
  password: string,
  portal?: LoginPortal
): Promise<LoginResponse> {
  const res = await requestJson<LoginResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password, ...(portal ? { portal } : {}) }),
  });
  setStoredToken(res.access_token);
  return res;
}

export async function registerCommunityUser(payload: {
  username: string;
  email: string;
  password: string;
  display_name: string;
  organization: string;
}): Promise<LoginResponse> {
  const res = await requestJson<LoginResponse>("/api/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  setStoredToken(res.access_token);
  return res;
}

export async function requestPasswordReset(identifier: string): Promise<ForgotPasswordResponse> {
  return requestJson<ForgotPasswordResponse>("/api/auth/forgot-password", {
    method: "POST",
    body: JSON.stringify({ identifier }),
  });
}

export async function resetPassword(token: string, newPassword: string): Promise<{ status: string; message: string }> {
  return requestJson<{ status: string; message: string }>("/api/auth/reset-password", {
    method: "POST",
    body: JSON.stringify({ token, new_password: newPassword }),
  });
}

export async function fetchCurrentUser(): Promise<{ user: AuthUser }> {
  return requestJson<{ user: AuthUser }>("/api/auth/me");
}

export async function updateOwnProfile(payload: {
  display_name?: string;
  email?: string;
}): Promise<{ user: AuthUser }> {
  return requestJson<{ user: AuthUser }>("/api/auth/profile", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function fetchClaims(
  params?: {
    verdict?: Verdict;
    min_priority?: number;
    has_overlap?: boolean;
  },
  signal?: AbortSignal
): Promise<ClaimsListResponse> {
  const query = new URLSearchParams();
  if (params?.verdict) query.set("verdict", params.verdict);
  if (params?.min_priority !== undefined) query.set("min_priority", String(params.min_priority));
  if (params?.has_overlap !== undefined) query.set("has_overlap", String(params.has_overlap));
  const qs = query.toString();
  return requestJson<ClaimsListResponse>(`/api/claims${qs ? `?${qs}` : ""}`, { signal });
}

export function fetchClaimDetail(
  claimId: string,
  signal?: AbortSignal
): Promise<ClaimDetail> {
  return requestJson<ClaimDetail>(`/api/claims/${encodeURIComponent(claimId)}`, { signal });
}

export function fetchCommunityDashboard(signal?: AbortSignal): Promise<CommunityDashboardResponse> {
  return requestJson<CommunityDashboardResponse>("/api/claims/community/dashboard", { signal });
}

export function createCommunityClaim(payload: {
  site_name: string;
  community_name: string;
  organization_name?: string;
  region: string;
  claimed_planting_date: string;
  area_hectares: number;
  sapling_count: number;
  species: string;
  planting_method: string;
  community_notes: string;
  center_lon?: number;
  center_lat?: number;
  geometry?: Record<string, unknown>;
}): Promise<WriteActionResponse> {
  return requestJson<WriteActionResponse>("/api/claims", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchGmwLayer(
  bbox?: string,
  signal?: AbortSignal
): Promise<GmwFeatureCollection> {
  const qs = bbox ? `?bbox=${encodeURIComponent(bbox)}` : "";
  return requestJson<GmwFeatureCollection>(`/api/layers/gmw${qs}`, { signal });
}

export function prioritizeAudits(
  payload: AuditPrioritizeRequest,
  signal?: AbortSignal
): Promise<AuditPrioritizeResponse> {
  return requestJson<AuditPrioritizeResponse>("/api/audit/prioritize", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export function fetchInspectionsList(
  signal?: AbortSignal
): Promise<{ total: number; inspections: InspectionScheduleItem[] }> {
  return requestJson<{ total: number; inspections: InspectionScheduleItem[] }>("/api/audit/inspections", { signal });
}

export function submitCommunityEvidence(
  claimId: string,
  payload: { photo_count: number; sapling_count?: number; survival_notes: string }
): Promise<WriteActionResponse> {
  return requestJson<WriteActionResponse>(
    `/api/claims/${encodeURIComponent(claimId)}/community-evidence`,
    { method: "POST", body: JSON.stringify(payload) }
  );
}

export function uploadEvidencePhotos(
  claimId: string,
  files: File[],
  caption: string
): Promise<WriteActionResponse> {
  const formData = new FormData();
  for (const file of files) {
    formData.append("files", file);
  }
  formData.append("caption", caption);
  return requestJson<WriteActionResponse>(
    `/api/claims/${encodeURIComponent(claimId)}/evidence-uploads`,
    { method: "POST", body: formData }
  );
}

export async function fetchAuthorizedEvidenceBlobUrl(fileUrl: string): Promise<string> {
  const token = getStoredToken();
  const res = await fetch(resolveApiUrl(fileUrl), {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) {
    throw new Error(`Unable to fetch evidence image (${res.status})`);
  }
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}

export function signoffReconciliation(
  claimId: string,
  auditNote: string
): Promise<WriteActionResponse> {
  return requestJson<WriteActionResponse>(
    `/api/claims/${encodeURIComponent(claimId)}/reconcile-signoff`,
    { method: "POST", body: JSON.stringify({ audit_note: auditNote }) }
  );
}

export function logFieldInspection(
  claimId: string,
  payload: { inspection_notes: string; observed_survival_pct: number }
): Promise<WriteActionResponse> {
  return requestJson<WriteActionResponse>(
    `/api/claims/${encodeURIComponent(claimId)}/field-inspection`,
    { method: "POST", body: JSON.stringify(payload) }
  );
}

export function recordVerificationDecision(
  claimId: string,
  payload: {
    entry_kind: "NOTE" | "DECISION";
    official_decision?: OfficialDecisionType;
    note: string;
  }
): Promise<WriteActionResponse> {
  return requestJson<WriteActionResponse>(
    `/api/claims/${encodeURIComponent(claimId)}/decisions`,
    { method: "POST", body: JSON.stringify(payload) }
  );
}

export function createEvidenceRequest(
  claimId: string,
  requestNote: string
): Promise<WriteActionResponse> {
  return requestJson<WriteActionResponse>(
    `/api/claims/${encodeURIComponent(claimId)}/evidence-requests`,
    { method: "POST", body: JSON.stringify({ request_note: requestNote }) }
  );
}

export function updateEvidenceRequestStatus(
  claimId: string,
  requestId: number,
  status: "OPEN" | "SUBMITTED" | "RESOLVED"
): Promise<{ status: string; claim_id: string; claim_detail: ClaimDetail }> {
  return requestJson(
    `/api/claims/${encodeURIComponent(claimId)}/evidence-requests/${requestId}`,
    { method: "PATCH", body: JSON.stringify({ status }) }
  );
}

export function scheduleInspection(
  claimId: string,
  payload: { scheduled_date: string; assigned_inspector: string; priority_note: string }
): Promise<WriteActionResponse> {
  return requestJson<WriteActionResponse>(
    `/api/claims/${encodeURIComponent(claimId)}/inspections`,
    { method: "POST", body: JSON.stringify(payload) }
  );
}

export function updateInspectionSchedule(
  claimId: string,
  inspectionId: number,
  payload: {
    status: "SCHEDULED" | "IN_PROGRESS" | "COMPLETED" | "CANCELLED";
    observed_survival_pct?: number;
    inspection_notes?: string;
  }
): Promise<WriteActionResponse> {
  return requestJson<WriteActionResponse>(
    `/api/claims/${encodeURIComponent(claimId)}/inspections/${inspectionId}`,
    { method: "PATCH", body: JSON.stringify(payload) }
  );
}

export function fetchLedger(signal?: AbortSignal): Promise<LedgerResponse> {
  return requestJson<LedgerResponse>("/api/ledger", { signal });
}

export function verifyLedger(anchoredHash?: string): Promise<LedgerResponse> {
  return requestJson<LedgerResponse>("/api/ledger/verify", {
    method: "POST",
    body: JSON.stringify(anchoredHash ? { anchored_hash: anchoredHash } : {}),
  });
}

export function simulateLedgerTamper(blockIndex?: number): Promise<LedgerResponse> {
  return requestJson<LedgerResponse>("/api/ledger/simulate-tamper", {
    method: "POST",
    body: JSON.stringify(blockIndex !== undefined ? { block_index: blockIndex } : {}),
  });
}

export function resetLedger(): Promise<LedgerResponse> {
  return requestJson<LedgerResponse>("/api/ledger/reset", { method: "POST" });
}

export function fetchValidationSummary(signal?: AbortSignal): Promise<ValidationResponse> {
  return requestJson<ValidationResponse>("/api/validation/summary", { signal });
}

export function runValidationSuite(): Promise<ValidationResponse> {
  return requestJson<ValidationResponse>("/api/validation/run", { method: "POST" });
}

export function fetchAdminUsers(): Promise<{ total: number; users: AuthUser[] }> {
  return requestJson<{ total: number; users: AuthUser[] }>("/api/admin/users");
}

export function createAdminUser(payload: {
  username: string;
  email: string;
  password: string;
  display_name: string;
  organization: string;
  authorized_organizations?: string;
  role: UserRole;
}): Promise<{ user: AuthUser }> {
  return requestJson<{ user: AuthUser }>("/api/admin/users", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateAdminUser(
  userId: number,
  payload: {
    display_name?: string;
    email?: string;
    organization?: string;
    authorized_organizations?: string;
    role?: UserRole;
    is_active?: boolean;
  }
): Promise<{ user: AuthUser }> {
  return requestJson<{ user: AuthUser }>(`/api/admin/users/${userId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function fetchAdminAuditRecords(): Promise<AdminAuditRecordsResponse> {
  return requestJson<AdminAuditRecordsResponse>("/api/admin/audit-records");
}

export function fetchAdminConfigs(): Promise<{ configs: AppConfigItem[] }> {
  return requestJson<{ configs: AppConfigItem[] }>("/api/admin/config");
}

export function updateAdminConfigs(configs: Record<string, string>): Promise<{ status: string; configs: AppConfigItem[] }> {
  return requestJson<{ status: string; configs: AppConfigItem[] }>("/api/admin/config", {
    method: "PUT",
    body: JSON.stringify({ configs }),
  });
}
