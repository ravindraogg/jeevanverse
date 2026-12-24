export const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export type UserRole =
  | "officer"
  | "senior_reviewer"
  | "ops_manager"
  | "integration_admin"
  | "auditor";

let activeRole: UserRole = "officer";

export function setActiveClientRole(role: UserRole) {
  activeRole = role;
}

export function getActiveClientRole(): UserRole {
  return activeRole;
}

export interface AuthMeResponse {
  user_id: string;
  username: string;
  role: UserRole;
  tenant_id: string;
  permissions: string[];
}

export interface ClaimSummary {
  id: string;
  claim_number: string;
  policy_number: string;
  plan_code: string | null;
  claim_type: string;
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
  conflict_flag: boolean;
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
  policy_citations: { clause_id: string; summary: string }[];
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
  updated_at: string;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set("X-Demo-Role", activeRole);
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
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
  getMe: () => apiFetch<AuthMeResponse>("/api/auth/me"),

  getOperationsMetrics: () =>
    apiFetch<{
      total_claims: number;
      by_status: Record<string, number>;
      by_decision: Record<string, number>;
      by_fraud_signal: Record<string, number>;
    }>("/api/metrics/operations"),

  getSoapHealth: () =>
    apiFetch<{ status: string; endpoint: string; error?: string; last_delivery_status?: string | null }>(
      "/api/integrations/soap/health"
    ),

  listSoapDeliveries: () => apiFetch<SoapDeliveryItem[]>("/api/integrations/soap/deliveries"),

  retrySoapDelivery: (deliveryId: string) =>
    apiFetch<{ id: string; status: string; reference_number: string | null }>(
      `/api/integrations/soap/deliveries/${deliveryId}/retry`,
      { method: "POST" }
    ),

  listGlobalAudit: (eventType?: string) => {
    const qs = eventType ? `?event_type=${encodeURIComponent(eventType)}` : "";
    return apiFetch<AuditEventItem[]>(`/api/audit${qs}`);
  },

  listClaims: (params?: { status?: string; search?: string; page?: number }) => {
    const sp = new URLSearchParams();
    if (params?.status) sp.set("status", params.status);
    if (params?.search) sp.set("search", params.search);
    if (params?.page) sp.set("page", String(params.page));
    const qs = sp.toString();
    return apiFetch<ClaimListResponse>(`/api/claims${qs ? `?${qs}` : ""}`);
  },

  createClaim: async (formData: FormData): Promise<ClaimSummary> => {
    const res = await fetch(`${API_BASE}/api/claims`, {
      method: "POST",
      headers: { "X-Demo-Role": activeRole },
      body: formData,
    });
    if (!res.ok) throw new Error(await res.text());
    return res.json() as Promise<ClaimSummary>;
  },

  getClaim: (id: string) => apiFetch<ClaimSummary>(`/api/claims/${id}`),
  getDocuments: (id: string) => apiFetch<ClaimDocument[]>(`/api/claims/${id}/documents`),
  getFields: (id: string) => apiFetch<ExtractedField[]>(`/api/claims/${id}/fields`),
  getFraud: (id: string) => apiFetch<FraudSignal[]>(`/api/claims/${id}/fraud`),
  getAdjudication: (id: string) => apiFetch<AdjudicationResult | null>(`/api/claims/${id}/adjudication`),
  getAudit: (id: string) => apiFetch<AuditEventItem[]>(`/api/claims/${id}/audit`),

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
