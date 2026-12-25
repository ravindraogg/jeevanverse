export const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000").replace(
  /\/$/,
  ""
);

const TOKEN_STORAGE_KEY = "starr_access_token";
let memoryToken: string | null = null;

export type UserRole =
  | "officer"
  | "senior_reviewer"
  | "ops_manager"
  | "integration_admin"
  | "auditor";

export function getStoredToken(): string | null {
  if (memoryToken) return memoryToken;
  if (typeof window === "undefined") return null;
  memoryToken = window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
  return memoryToken;
}

export function setStoredToken(token: string | null) {
  memoryToken = token;
  if (typeof window === "undefined") return;
  if (token) {
    window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export function clearStoredToken() {
  setStoredToken(null);
}

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = message;
  }
}

export interface AuthMeResponse {
  user_id: string;
  username: string;
  role: UserRole;
  tenant_id: string;
  permissions: string[];
}

export interface AuthLoginResponse extends AuthMeResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface ClaimSummary {
  id: string;
  claim_number: string;
  policy_number: string;
  plan_code: string | null;
  claim_type: string;
  is_network_hospital: boolean | null;
  policy_rule_version: string | null;
  network_updated_by: string | null;
  network_updated_at: string | null;
  network_update_reason: string | null;
  status: string;
  proposed_decision: string | null;
  final_decision: string | null;
  payable_amount: number | null;
  total_billed: number | null;
  patient_name: string | null;
  admission_date: string | null;
  discharge_date: string | null;
  diagnosis: string | null;
  risk_level: string;
  soap_status: string;
  soap_reference: string | null;
  created_at: string;
  updated_at: string;
}

export interface ClaimListResponse {
  items: ClaimSummary[];
  total: number;
  page: number;
  page_size: number;
}

export interface ClaimListParams {
  status?: string;
  search?: string;
  risk_level?: string;
  claim_type?: string;
  soap_status?: string;
  date_from?: string;
  date_to?: string;
  page?: number;
  page_size?: number;
}

export interface ClaimsSummary {
  total_claims: number;
  by_status: Record<string, number>;
  by_decision: Record<string, number>;
  by_fraud_signal: Record<string, number>;
  by_risk: Record<string, number>;
  by_soap_status: Record<string, number>;
  by_claim_type: Record<string, number>;
  open_count: number;
  needs_review_count: number;
  high_risk_count: number;
  failed_count: number;
  decided_count: number;
  oldest_open_age_hours: number;
  average_open_age_hours: number;
}

export interface DocumentPage {
  id: string;
  page_number: number;
  classification: string;
  classification_confidence: number;
  raw_ocr_text: string;
}

export interface ClaimDocument {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  pages: DocumentPage[];
}

export interface ExtractedField {
  id: string;
  field_name: string;
  field_value: string | null;
  confidence: number;
  extraction_method: string;
  document_id: string | null;
  page_number: number | null;
  bbox_json: number[] | null;
  ocr_block_index: number | null;
  conflict_flag: boolean;
}

export interface EvidenceField {
  field_id: string;
  field_name: string;
  field_value: string | null;
  confidence: number;
  extraction_method: string;
  document_id: string | null;
  document_filename: string | null;
  page_number: number | null;
  bbox: number[] | null;
  highlight_available: boolean;
  ocr_block_index: number | null;
  ocr_block_text: string | null;
  source_available: boolean;
  note: string | null;
}

export interface FraudSignal {
  id: string;
  signal_type: string;
  severity: string;
  confidence: number;
  detection_method: string;
  explanation: string;
  evidence_json: Record<string, unknown>;
  status: string;
  review_reason: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
}

export interface AdjudicationCitation {
  clause_id?: string;
  summary?: string;
  text?: string;
  [key: string]: unknown;
}

export interface AdjudicationLine {
  id: string;
  description: string;
  category: string;
  billed_amount: number;
  eligible_amount_before_limits: number;
  non_payable_amount: number;
  room_rent_proportional_deduction: number;
  sub_limit_deduction: number;
  copay_amount: number;
  payable_amount: number;
  reason_codes: string[];
  rule_ids: string[];
  policy_citations: AdjudicationCitation[];
  calculation_trace: Record<string, unknown>;
}

export interface CopayBreakdown {
  rule_version: string;
  claim_type: string;
  is_network_hospital: boolean | null;
  base_copay_pct: number;
  non_network_copay_pct: number;
  combined_copay_pct: number;
  final_copay_pct: number;
  capped_at_30_pct: boolean;
}

export interface AdjudicationResult {
  id: string;
  policy_version: string;
  rule_version: string;
  decision: string;
  reason: string;
  total_billed: number;
  eligible_amount: number;
  total_deductions: number;
  payable_amount: number;
  policy_clauses: string[];
  copay_breakdown_json?: CopayBreakdown | null;
  line_results: AdjudicationLine[];
}

export interface AuditEventItem {
  id: string;
  claim_id?: string | null;
  event_type: string;
  actor_id: string;
  actor_role: string;
  correlation_id: string;
  payload: Record<string, unknown>;
  prev_hash?: string | null;
  event_hash?: string | null;
  created_at: string;
}

export interface SoapDeliveryItem {
  id: string;
  claim_id: string;
  request_id: string;
  decision: string;
  payable_amount: number;
  status: string;
  reference_number: string | null;
  attempts: number;
  last_error: string | null;
  last_attempt_at?: string | null;
  next_retry_at?: string | null;
  reconciled_at?: string | null;
  updated_at: string;
}

export interface ProcessingJobItem {
  id: string;
  claim_id: string;
  status: string;
  current_stage: string;
  error_message: string | null;
  retry_count: number;
  max_retries: number;
  replay_count: number;
  stage_timings: Record<string, unknown>;
  queued_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  next_attempt_at: string | null;
  dead_lettered_at: string | null;
}

function authHeaders(init?: HeadersInit): Headers {
  const headers = new Headers(init);
  const token = getStoredToken();
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  return headers;
}

function notifyAuthExpired() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("starr-auth-expired"));
  }
}

async function parseErrorResponse(res: Response): Promise<ApiError> {
  let message = `Request failed (HTTP ${res.status})`;
  try {
    const contentType = res.headers.get("content-type") ?? "";
    if (contentType.includes("application/json")) {
      const data: unknown = await res.json();
      if (data && typeof data === "object" && "detail" in data) {
        const detail = (data as { detail?: unknown }).detail;
        if (typeof detail === "string") {
          message = detail;
        } else if (detail !== undefined) {
          message = JSON.stringify(detail);
        }
      }
    } else {
      const text = (await res.text()).trim();
      if (text) message = text.slice(0, 500);
    }
  } catch {
    // Keep fallback HTTP status message.
  }
  return new ApiError(res.status, message);
}

function isAuthRequest(path: string): boolean {
  return path.startsWith("/api/auth/login");
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = authHeaders(init?.headers);
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });
  if (!res.ok) {
    const err = await parseErrorResponse(res);
    if (res.status === 401 && !isAuthRequest(path)) {
      clearStoredToken();
      notifyAuthExpired();
    }
    throw err;
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export async function apiFetchBlob(path: string): Promise<Blob> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: "GET",
    headers: authHeaders(),
    cache: "no-store",
  });
  if (!res.ok) {
    const err = await parseErrorResponse(res);
    if (res.status === 401) {
      clearStoredToken();
      notifyAuthExpired();
    }
    throw err;
  }
  return res.blob();
}

export function formatINR(amount: number | null | undefined): string {
  if (amount === null || amount === undefined) return "—";
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(amount);
}

export const api = {
  login: async (username: string, password: string): Promise<AuthLoginResponse> => {
    const res = await fetch(`${API_BASE}/api/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
      cache: "no-store",
    });
    if (!res.ok) {
      throw await parseErrorResponse(res);
    }
    const data = (await res.json()) as AuthLoginResponse;
    setStoredToken(data.access_token);
    return data;
  },

  logout: async (): Promise<void> => {
    try {
      await apiFetch<{ status: string }>("/api/auth/logout", { method: "POST" });
    } catch {
      // Session cookie may already be expired; clear local token regardless.
    } finally {
      clearStoredToken();
    }
  },

  getMe: () => apiFetch<AuthMeResponse>("/api/auth/me"),

  getClaimsSummary: () => apiFetch<ClaimsSummary>("/api/claims/summary"),

  getOperationsMetrics: () =>
    apiFetch<{
      total_claims: number;
      by_status: Record<string, number>;
      by_decision: Record<string, number>;
      by_fraud_signal: Record<string, number>;
    }>("/api/metrics/operations"),

  getSoapHealth: () =>
    apiFetch<{
      status: string;
      endpoint: string;
      error?: string;
      last_delivery_status?: string | null;
    }>("/api/integrations/soap/health"),

  listSoapDeliveries: () => apiFetch<SoapDeliveryItem[]>("/api/integrations/soap/deliveries"),

  retrySoapDelivery: (deliveryId: string) =>
    apiFetch<{ id: string; status: string; reference_number: string | null }>(
      `/api/integrations/soap/deliveries/${deliveryId}/retry`,
      { method: "POST" }
    ),

  listGlobalAudit: (eventType?: string, limit?: number) => {
    const sp = new URLSearchParams();
    if (eventType) sp.set("event_type", eventType);
    if (limit) sp.set("limit", String(limit));
    const qs = sp.toString();
    return apiFetch<AuditEventItem[]>(`/api/audit${qs ? `?${qs}` : ""}`);
  },

  verifyAuditChain: () =>
    apiFetch<{ valid: boolean; error: string | null; tenant_id: string }>("/api/audit/verify"),

  listClaims: (params?: ClaimListParams) => {
    const sp = new URLSearchParams();
    if (params?.status) sp.set("status", params.status);
    if (params?.search) sp.set("search", params.search);
    if (params?.risk_level) sp.set("risk_level", params.risk_level);
    if (params?.claim_type) sp.set("claim_type", params.claim_type);
    if (params?.soap_status) sp.set("soap_status", params.soap_status);
    if (params?.date_from) sp.set("date_from", params.date_from);
    if (params?.date_to) sp.set("date_to", params.date_to);
    if (params?.page) sp.set("page", String(params.page));
    if (params?.page_size) sp.set("page_size", String(params.page_size));
    const qs = sp.toString();
    return apiFetch<ClaimListResponse>(`/api/claims${qs ? `?${qs}` : ""}`);
  },

  createClaim: (formData: FormData) =>
    apiFetch<ClaimSummary>("/api/claims", {
      method: "POST",
      body: formData,
    }),

  getClaim: (id: string) => apiFetch<ClaimSummary>(`/api/claims/${id}`),
  getClaimJobs: (id: string) => apiFetch<ProcessingJobItem[]>(`/api/claims/${id}/jobs`),
  getDocuments: (id: string) => apiFetch<ClaimDocument[]>(`/api/claims/${id}/documents`),
  getDocumentPageBlob: (documentId: string, pageNumber: number) =>
    apiFetchBlob(`/api/documents/${documentId}/pages/${pageNumber}`),
  getFields: (id: string) => apiFetch<ExtractedField[]>(`/api/claims/${id}/fields`),
  getEvidence: (id: string) => apiFetch<EvidenceField[]>(`/api/claims/${id}/evidence`),
  getFraud: (id: string) => apiFetch<FraudSignal[]>(`/api/claims/${id}/fraud`),
  getAdjudication: (id: string) => apiFetch<AdjudicationResult | null>(`/api/claims/${id}/adjudication`),
  getAudit: (id: string) => apiFetch<AuditEventItem[]>(`/api/claims/${id}/audit`),

  reviewFraudSignal: (
    claimId: string,
    signalId: string,
    body: { status: "reviewed" | "false_positive" | "escalated"; reason: string }
  ) =>
    apiFetch<{
      id: string;
      status: string;
      review_reason: string;
      reviewer: string;
      reviewed_at: string | null;
      claim_status: string;
      risk_level: string;
    }>(`/api/claims/${claimId}/fraud/${signalId}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),

  retryClaimJob: (jobId: string) =>
    apiFetch<ProcessingJobItem>(`/api/jobs/${jobId}/retry`, { method: "POST" }),

  updateNetworkStatus: (id: string, body: { is_network_hospital: boolean; reason: string }) =>
    apiFetch<ClaimSummary>(`/api/claims/${id}/network`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),

  submitDecision: (
    id: string,
    body: { decision: string; payable_amount?: number; reason: string; push_to_soap: boolean }
  ) =>
    apiFetch<ClaimSummary>(`/api/claims/${id}/decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),

  listPolicies: () =>
    apiFetch<
      {
        id: string;
        plan_code: string;
        policy_name: string;
        uin: string;
        clause_id: string;
        section_heading: string;
        text: string;
      }[]
    >("/api/policies"),
};
