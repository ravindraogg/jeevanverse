from datetime import UTC, datetime
from decimal import Decimal
import uuid

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(UTC)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(String(64), index=True, default="starr-default")
    username: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32), index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class Claim(Base):
    __tablename__ = "claims"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    claim_number: Mapped[str] = mapped_column(String(64), index=True, unique=True)
    tenant_id: Mapped[str] = mapped_column(String(64), index=True, default="starr-default")
    eval_claim_id: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True, index=True)
    eval_request_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    bill_fingerprint: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    policy_number: Mapped[str] = mapped_column(String(64), index=True)
    plan_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    claim_type: Mapped[str] = mapped_column(String(32), default="inpatient")
    is_network_hospital: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    policy_rule_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    network_updated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    network_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    network_update_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), index=True, default="queued")
    proposed_decision: Mapped[str | None] = mapped_column(String(32), nullable=True)
    final_decision: Mapped[str | None] = mapped_column(String(32), nullable=True)
    payable_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    total_billed: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    patient_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    admission_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    discharge_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
    diagnosis: Mapped[str | None] = mapped_column(String(512), nullable=True)
    risk_level: Mapped[str] = mapped_column(String(16), default="low")
    assigned_to: Mapped[str | None] = mapped_column(String(64), nullable=True)
    soap_status: Mapped[str] = mapped_column(String(32), default="not_sent")
    soap_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    documents: Mapped[list["Document"]] = relationship(back_populates="claim", cascade="all, delete-orphan")
    extracted_fields: Mapped[list["ExtractedField"]] = relationship(back_populates="claim", cascade="all, delete-orphan")
    line_items: Mapped[list["LineItem"]] = relationship(back_populates="claim", cascade="all, delete-orphan")
    fraud_signals: Mapped[list["FraudSignal"]] = relationship(back_populates="claim", cascade="all, delete-orphan")
    adjudication_runs: Mapped[list["AdjudicationRun"]] = relationship(back_populates="claim", cascade="all, delete-orphan")


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(128))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    claim: Mapped["Claim"] = relationship(back_populates="documents")
    pages: Mapped[list["DocumentPage"]] = relationship(back_populates="document", cascade="all, delete-orphan")


class DocumentPage(Base):
    __tablename__ = "document_pages"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page_number: Mapped[int] = mapped_column(Integer)
    image_storage_key: Mapped[str] = mapped_column(String(512))
    classification: Mapped[str] = mapped_column(String(32), default="other")
    classification_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    raw_ocr_text: Mapped[str] = mapped_column(Text, default="")
    ocr_blocks_json: Mapped[list] = mapped_column(JSON, default=list)

    document: Mapped["Document"] = relationship(back_populates="pages")


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(32), index=True, default="queued")
    current_stage: Mapped[str] = mapped_column(String(64), default="queued")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, default=3)
    replay_count: Mapped[int] = mapped_column(Integer, default=0)
    stage_timings_json: Mapped[dict] = mapped_column(JSON, default=dict)
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dead_lettered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class ExtractedField(Base):
    __tablename__ = "extracted_fields"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    field_name: Mapped[str] = mapped_column(String(64), index=True)
    field_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    extraction_method: Mapped[str] = mapped_column(String(64), default="ocr_parser")
    document_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bbox_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    ocr_block_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    conflict_flag: Mapped[bool] = mapped_column(Boolean, default=False)

    claim: Mapped["Claim"] = relationship(back_populates="extracted_fields")


class LineItem(Base):
    __tablename__ = "line_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    description: Mapped[str] = mapped_column(String(512))
    category: Mapped[str] = mapped_column(String(64), default="other")
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    document_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bbox_json: Mapped[list | None] = mapped_column(JSON, nullable=True)

    claim: Mapped["Claim"] = relationship(back_populates="line_items")


class FraudSignal(Base):
    __tablename__ = "fraud_signals"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    signal_type: Mapped[str] = mapped_column(String(64), index=True)
    severity: Mapped[str] = mapped_column(String(16), default="medium")
    confidence: Mapped[float] = mapped_column(Float, default=0.8)
    detection_method: Mapped[str] = mapped_column(String(64), default="deterministic")
    explanation: Mapped[str] = mapped_column(Text)
    evidence_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), default="open")
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    claim: Mapped["Claim"] = relationship(back_populates="fraud_signals")


class PolicyChunk(Base):
    __tablename__ = "policy_chunks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    plan_code: Mapped[str] = mapped_column(String(32), index=True)
    policy_name: Mapped[str] = mapped_column(String(128))
    uin: Mapped[str] = mapped_column(String(64))
    version: Mapped[str] = mapped_column(String(32), default="v1")
    page_number: Mapped[int] = mapped_column(Integer)
    clause_id: Mapped[str] = mapped_column(String(32), index=True)
    section_heading: Mapped[str] = mapped_column(String(255))
    text: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))


class AdjudicationRun(Base):
    __tablename__ = "adjudication_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    policy_version: Mapped[str] = mapped_column(String(32), default="v1")
    rule_version: Mapped[str] = mapped_column(String(32), default="rules-2026.1")
    decision: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(Text)
    total_billed: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    eligible_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    total_deductions: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    payable_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    policy_clauses: Mapped[list] = mapped_column(JSON, default=list)
    copay_breakdown_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    llm_reasoning_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    claim: Mapped["Claim"] = relationship(back_populates="adjudication_runs")
    line_results: Mapped[list["AdjudicationLineResult"]] = relationship(
        back_populates="adjudication_run", cascade="all, delete-orphan"
    )


class AdjudicationLineResult(Base):
    __tablename__ = "adjudication_line_results"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    adjudication_run_id: Mapped[str] = mapped_column(ForeignKey("adjudication_runs.id", ondelete="CASCADE"), index=True)
    description: Mapped[str] = mapped_column(String(512))
    category: Mapped[str] = mapped_column(String(64))
    billed_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    eligible_amount_before_limits: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    non_payable_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"))
    room_rent_proportional_deduction: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"))
    sub_limit_deduction: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"))
    copay_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"))
    payable_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    reason_codes: Mapped[list] = mapped_column(JSON, default=list)
    rule_ids: Mapped[list] = mapped_column(JSON, default=list)
    policy_citations: Mapped[list] = mapped_column(JSON, default=list)
    calculation_trace: Mapped[dict] = mapped_column(JSON, default=dict)

    adjudication_run: Mapped["AdjudicationRun"] = relationship(back_populates="line_results")


class OfficerAction(Base):
    __tablename__ = "officer_actions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    actor_id: Mapped[str] = mapped_column(String(64))
    actor_role: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(32))
    prior_decision: Mapped[str | None] = mapped_column(String(32), nullable=True)
    new_decision: Mapped[str] = mapped_column(String(32))
    prior_payable: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    new_payable: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    is_override: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class SoapDelivery(Base):
    __tablename__ = "soap_deliveries"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), index=True)
    request_id: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    decision: Mapped[str] = mapped_column(String(32))
    payable_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    status: Mapped[str] = mapped_column(String(32), default="pending")
    reference_number: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=_uuid)
    claim_id: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    tenant_id: Mapped[str] = mapped_column(String(64), index=True, default="starr-default")
    actor_id: Mapped[str] = mapped_column(String(64))
    actor_role: Mapped[str] = mapped_column(String(32))
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    correlation_id: Mapped[str] = mapped_column(String(64), default="-")
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    prev_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
