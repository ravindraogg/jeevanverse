from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class ClaimSummary(BaseModel):
    id: str
    claim_number: str
    policy_number: str
    plan_code: str | None = None
    claim_type: str
    is_network_hospital: bool | None = None
    policy_rule_version: str | None = None
    network_updated_by: str | None = None
    network_updated_at: datetime | None = None
    network_update_reason: str | None = None
    status: str
    proposed_decision: str | None = None
    final_decision: str | None = None
    payable_amount: float | None = None
    total_billed: float | None = None
    patient_name: str | None = None
    admission_date: str | None = None
    discharge_date: str | None = None
    diagnosis: str | None = None
    risk_level: str
    soap_status: str
    soap_reference: str | None = None
    created_at: datetime
    updated_at: datetime


class ClaimListResponse(BaseModel):
    items: list[ClaimSummary]
    total: int
    page: int
    page_size: int


class DocumentPageOut(BaseModel):
    id: str
    page_number: int
    classification: str
    classification_confidence: float
    raw_ocr_text: str


class DocumentOut(BaseModel):
    id: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    pages: list[DocumentPageOut] = []


class ExtractedFieldOut(BaseModel):
    id: str
    field_name: str
    field_value: str | None = None
    confidence: float
    extraction_method: str
    document_id: str | None = None
    page_number: int | None = None
    bbox_json: list | None = None
    ocr_block_index: int | None = None
    conflict_flag: bool = False


class FraudSignalOut(BaseModel):
    id: str
    signal_type: str
    severity: str
    confidence: float
    detection_method: str
    explanation: str
    evidence_json: dict
    status: str
    review_reason: str | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None


class AdjudicationLineOut(BaseModel):
    id: str
    description: str
    category: str
    billed_amount: float
    eligible_amount_before_limits: float
    non_payable_amount: float
    room_rent_proportional_deduction: float
    sub_limit_deduction: float
    copay_amount: float
    payable_amount: float
    reason_codes: list[str]
    rule_ids: list[str]
    policy_citations: list[dict]
    calculation_trace: dict


class AdjudicationOut(BaseModel):
    id: str
    policy_version: str
    rule_version: str
    decision: str
    reason: str
    total_billed: float
    eligible_amount: float
    total_deductions: float
    payable_amount: float
    policy_clauses: list[str]
    copay_breakdown_json: dict | None = None
    llm_reasoning_json: dict | None = None
    line_results: list[AdjudicationLineOut] = []


class NetworkStatusUpdateRequest(BaseModel):
    is_network_hospital: bool
    reason: str = Field(min_length=3, max_length=1000)


class OfficerDecisionRequest(BaseModel):
    decision: Literal["approve", "partial", "reject", "query"]
    payable_amount: Decimal | None = None
    reason: str = Field(min_length=3, max_length=2000)
    push_to_soap: bool = False


class EvalClaimRequest(BaseModel):
    claim_id: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    policy_number: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._/\-]+$")
    files: list[str] = Field(min_length=1, max_length=10)
    network: bool = True


class EvalClaimResponse(BaseModel):
    status_url: str


class EvalResultFields(BaseModel):
    patient_name: str | None = None
    admission_date: str | None = None
    discharge_date: str | None = None
    diagnosis: str | None = None
    total_billed: float | None = None


class EvalResultPayload(BaseModel):
    decision: Literal["approve", "partial", "reject", "query"]
    claim_type: Literal["inpatient", "daycare"] = "inpatient"
    payable_amount: float
    fields: EvalResultFields
    fraud_flags: list[str]


class EvalStatusResponse(BaseModel):
    status: Literal["queued", "processing", "ready", "failed"]
    result: EvalResultPayload | None = None
