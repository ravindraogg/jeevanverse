"""Baseline schema (pre-remediation tables).

Conditional table/index creation allows this revision to adopt a legacy
unversioned SQLite database as well as create a fresh database.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_baseline_schema"
down_revision = None
branch_labels = None
depends_on = None

metadata = sa.MetaData()

sa.Table(
    "claims",
    metadata,
    sa.Column("id", sa.String(64), primary_key=True),
    sa.Column("claim_number", sa.String(64), nullable=False),
    sa.Column("tenant_id", sa.String(64), nullable=False),
    sa.Column("policy_number", sa.String(64), nullable=False),
    sa.Column("plan_code", sa.String(32), nullable=True),
    sa.Column("claim_type", sa.String(32), nullable=False),
    sa.Column("status", sa.String(32), nullable=False),
    sa.Column("proposed_decision", sa.String(32), nullable=True),
    sa.Column("final_decision", sa.String(32), nullable=True),
    sa.Column("payable_amount", sa.Numeric(12, 2), nullable=True),
    sa.Column("total_billed", sa.Numeric(12, 2), nullable=True),
    sa.Column("patient_name", sa.String(255), nullable=True),
    sa.Column("admission_date", sa.String(32), nullable=True),
    sa.Column("discharge_date", sa.String(32), nullable=True),
    sa.Column("diagnosis", sa.String(512), nullable=True),
    sa.Column("risk_level", sa.String(16), nullable=False),
    sa.Column("assigned_to", sa.String(64), nullable=True),
    sa.Column("soap_status", sa.String(32), nullable=False),
    sa.Column("soap_reference", sa.String(128), nullable=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
)
sa.Index("ix_claims_claim_number", metadata.tables["claims"].c.claim_number, unique=True)
sa.Index("ix_claims_policy_number", metadata.tables["claims"].c.policy_number)
sa.Index("ix_claims_status", metadata.tables["claims"].c.status)
sa.Index("ix_claims_tenant_id", metadata.tables["claims"].c.tenant_id)

sa.Table(
    "documents",
    metadata,
    sa.Column("id", sa.String(64), primary_key=True),
    sa.Column("claim_id", sa.String(64), sa.ForeignKey("claims.id", ondelete="CASCADE"), nullable=False),
    sa.Column("filename", sa.String(255), nullable=False),
    sa.Column("content_type", sa.String(128), nullable=False),
    sa.Column("size_bytes", sa.Integer(), nullable=False),
    sa.Column("sha256", sa.String(64), nullable=False),
    sa.Column("storage_key", sa.String(512), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
)
sa.Index("ix_documents_claim_id", metadata.tables["documents"].c.claim_id)
sa.Index("ix_documents_sha256", metadata.tables["documents"].c.sha256)

sa.Table(
    "document_pages",
    metadata,
    sa.Column("id", sa.String(64), primary_key=True),
    sa.Column("document_id", sa.String(64), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
    sa.Column("page_number", sa.Integer(), nullable=False),
    sa.Column("image_storage_key", sa.String(512), nullable=False),
    sa.Column("classification", sa.String(32), nullable=False),
    sa.Column("classification_confidence", sa.Float(), nullable=False),
    sa.Column("raw_ocr_text", sa.Text(), nullable=False),
    sa.Column("ocr_blocks_json", sa.JSON(), nullable=False),
)
sa.Index("ix_document_pages_document_id", metadata.tables["document_pages"].c.document_id)

sa.Table(
    "processing_jobs",
    metadata,
    sa.Column("id", sa.String(64), primary_key=True),
    sa.Column("claim_id", sa.String(64), sa.ForeignKey("claims.id", ondelete="CASCADE"), nullable=False),
    sa.Column("idempotency_key", sa.String(128), nullable=False),
    sa.Column("status", sa.String(32), nullable=False),
    sa.Column("current_stage", sa.String(64), nullable=False),
    sa.Column("error_message", sa.Text(), nullable=True),
    sa.Column("retry_count", sa.Integer(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
)
sa.Index("ix_processing_jobs_claim_id", metadata.tables["processing_jobs"].c.claim_id)
sa.Index("ix_processing_jobs_idempotency_key", metadata.tables["processing_jobs"].c.idempotency_key, unique=True)
sa.Index("ix_processing_jobs_status", metadata.tables["processing_jobs"].c.status)

sa.Table(
    "extracted_fields",
    metadata,
    sa.Column("id", sa.String(64), primary_key=True),
    sa.Column("claim_id", sa.String(64), sa.ForeignKey("claims.id", ondelete="CASCADE"), nullable=False),
    sa.Column("field_name", sa.String(64), nullable=False),
    sa.Column("field_value", sa.Text(), nullable=True),
    sa.Column("confidence", sa.Float(), nullable=False),
    sa.Column("extraction_method", sa.String(64), nullable=False),
    sa.Column("document_id", sa.String(64), nullable=True),
    sa.Column("page_number", sa.Integer(), nullable=True),
    sa.Column("bbox_json", sa.JSON(), nullable=True),
    sa.Column("conflict_flag", sa.Boolean(), nullable=False),
)
sa.Index("ix_extracted_fields_claim_id", metadata.tables["extracted_fields"].c.claim_id)
sa.Index("ix_extracted_fields_field_name", metadata.tables["extracted_fields"].c.field_name)

sa.Table(
    "line_items",
    metadata,
    sa.Column("id", sa.String(64), primary_key=True),
    sa.Column("claim_id", sa.String(64), sa.ForeignKey("claims.id", ondelete="CASCADE"), nullable=False),
    sa.Column("description", sa.String(512), nullable=False),
    sa.Column("category", sa.String(64), nullable=False),
    sa.Column("quantity", sa.Numeric(10, 2), nullable=True),
    sa.Column("unit_price", sa.Numeric(12, 2), nullable=True),
    sa.Column("amount", sa.Numeric(12, 2), nullable=False),
    sa.Column("document_id", sa.String(64), nullable=True),
    sa.Column("page_number", sa.Integer(), nullable=True),
    sa.Column("bbox_json", sa.JSON(), nullable=True),
)
sa.Index("ix_line_items_claim_id", metadata.tables["line_items"].c.claim_id)

sa.Table(
    "fraud_signals",
    metadata,
    sa.Column("id", sa.String(64), primary_key=True),
    sa.Column("claim_id", sa.String(64), sa.ForeignKey("claims.id", ondelete="CASCADE"), nullable=False),
    sa.Column("signal_type", sa.String(64), nullable=False),
    sa.Column("severity", sa.String(16), nullable=False),
    sa.Column("confidence", sa.Float(), nullable=False),
    sa.Column("detection_method", sa.String(64), nullable=False),
    sa.Column("explanation", sa.Text(), nullable=False),
    sa.Column("evidence_json", sa.JSON(), nullable=False),
    sa.Column("status", sa.String(32), nullable=False),
    sa.Column("review_reason", sa.Text(), nullable=True),
    sa.Column("reviewed_by", sa.String(64), nullable=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
)
sa.Index("ix_fraud_signals_claim_id", metadata.tables["fraud_signals"].c.claim_id)
sa.Index("ix_fraud_signals_signal_type", metadata.tables["fraud_signals"].c.signal_type)

sa.Table(
    "policy_chunks",
    metadata,
    sa.Column("id", sa.String(64), primary_key=True),
    sa.Column("plan_code", sa.String(32), nullable=False),
    sa.Column("policy_name", sa.String(128), nullable=False),
    sa.Column("uin", sa.String(64), nullable=False),
    sa.Column("version", sa.String(32), nullable=False),
    sa.Column("page_number", sa.Integer(), nullable=False),
    sa.Column("clause_id", sa.String(32), nullable=False),
    sa.Column("section_heading", sa.String(255), nullable=False),
    sa.Column("text", sa.Text(), nullable=False),
    sa.Column("content_hash", sa.String(64), nullable=False),
)
sa.Index("ix_policy_chunks_clause_id", metadata.tables["policy_chunks"].c.clause_id)
sa.Index("ix_policy_chunks_plan_code", metadata.tables["policy_chunks"].c.plan_code)

sa.Table(
    "adjudication_runs",
    metadata,
    sa.Column("id", sa.String(64), primary_key=True),
    sa.Column("claim_id", sa.String(64), sa.ForeignKey("claims.id", ondelete="CASCADE"), nullable=False),
    sa.Column("policy_version", sa.String(32), nullable=False),
    sa.Column("rule_version", sa.String(32), nullable=False),
    sa.Column("decision", sa.String(32), nullable=False),
    sa.Column("reason", sa.Text(), nullable=False),
    sa.Column("total_billed", sa.Numeric(12, 2), nullable=False),
    sa.Column("eligible_amount", sa.Numeric(12, 2), nullable=False),
    sa.Column("total_deductions", sa.Numeric(12, 2), nullable=False),
    sa.Column("payable_amount", sa.Numeric(12, 2), nullable=False),
    sa.Column("policy_clauses", sa.JSON(), nullable=False),
    sa.Column("llm_reasoning_json", sa.JSON(), nullable=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
)
sa.Index("ix_adjudication_runs_claim_id", metadata.tables["adjudication_runs"].c.claim_id)

sa.Table(
    "adjudication_line_results",
    metadata,
    sa.Column("id", sa.String(64), primary_key=True),
    sa.Column(
        "adjudication_run_id",
        sa.String(64),
        sa.ForeignKey("adjudication_runs.id", ondelete="CASCADE"),
        nullable=False,
    ),
    sa.Column("description", sa.String(512), nullable=False),
    sa.Column("category", sa.String(64), nullable=False),
    sa.Column("billed_amount", sa.Numeric(12, 2), nullable=False),
    sa.Column("eligible_amount_before_limits", sa.Numeric(12, 2), nullable=False),
    sa.Column("non_payable_amount", sa.Numeric(12, 2), nullable=False),
    sa.Column("room_rent_proportional_deduction", sa.Numeric(12, 2), nullable=False),
    sa.Column("sub_limit_deduction", sa.Numeric(12, 2), nullable=False),
    sa.Column("copay_amount", sa.Numeric(12, 2), nullable=False),
    sa.Column("payable_amount", sa.Numeric(12, 2), nullable=False),
    sa.Column("reason_codes", sa.JSON(), nullable=False),
    sa.Column("rule_ids", sa.JSON(), nullable=False),
    sa.Column("policy_citations", sa.JSON(), nullable=False),
    sa.Column("calculation_trace", sa.JSON(), nullable=False),
)
sa.Index("ix_adjudication_line_results_adjudication_run_id", metadata.tables["adjudication_line_results"].c.adjudication_run_id)

sa.Table(
    "officer_actions",
    metadata,
    sa.Column("id", sa.String(64), primary_key=True),
    sa.Column("claim_id", sa.String(64), sa.ForeignKey("claims.id", ondelete="CASCADE"), nullable=False),
    sa.Column("actor_id", sa.String(64), nullable=False),
    sa.Column("actor_role", sa.String(32), nullable=False),
    sa.Column("action", sa.String(32), nullable=False),
    sa.Column("prior_decision", sa.String(32), nullable=True),
    sa.Column("new_decision", sa.String(32), nullable=False),
    sa.Column("prior_payable", sa.Numeric(12, 2), nullable=True),
    sa.Column("new_payable", sa.Numeric(12, 2), nullable=False),
    sa.Column("is_override", sa.Boolean(), nullable=False),
    sa.Column("reason", sa.Text(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
)
sa.Index("ix_officer_actions_claim_id", metadata.tables["officer_actions"].c.claim_id)

sa.Table(
    "soap_deliveries",
    metadata,
    sa.Column("id", sa.String(64), primary_key=True),
    sa.Column("claim_id", sa.String(64), sa.ForeignKey("claims.id", ondelete="CASCADE"), nullable=False),
    sa.Column("request_id", sa.String(128), nullable=False),
    sa.Column("decision", sa.String(32), nullable=False),
    sa.Column("payable_amount", sa.Numeric(12, 2), nullable=False),
    sa.Column("status", sa.String(32), nullable=False),
    sa.Column("reference_number", sa.String(128), nullable=True),
    sa.Column("attempts", sa.Integer(), nullable=False),
    sa.Column("last_error", sa.Text(), nullable=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
)
sa.Index("ix_soap_deliveries_claim_id", metadata.tables["soap_deliveries"].c.claim_id)
sa.Index("ix_soap_deliveries_request_id", metadata.tables["soap_deliveries"].c.request_id, unique=True)

sa.Table(
    "audit_events",
    metadata,
    sa.Column("id", sa.String(64), primary_key=True),
    sa.Column("claim_id", sa.String(64), nullable=True),
    sa.Column("tenant_id", sa.String(64), nullable=False),
    sa.Column("actor_id", sa.String(64), nullable=False),
    sa.Column("actor_role", sa.String(32), nullable=False),
    sa.Column("event_type", sa.String(64), nullable=False),
    sa.Column("correlation_id", sa.String(64), nullable=False),
    sa.Column("payload_json", sa.JSON(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
)
sa.Index("ix_audit_events_claim_id", metadata.tables["audit_events"].c.claim_id)
sa.Index("ix_audit_events_event_type", metadata.tables["audit_events"].c.event_type)
sa.Index("ix_audit_events_tenant_id", metadata.tables["audit_events"].c.tenant_id)


def _index_names(bind) -> set[str]:
    inspector = sa.inspect(bind)
    names: set[str] = set()
    for table_name in inspector.get_table_names():
        for idx in inspector.get_indexes(table_name):
            names.add(idx["name"])
    return names


def upgrade() -> None:
    bind = op.get_bind()
    existing_tables = set(sa.inspect(bind).get_table_names())
    for table in metadata.sorted_tables:
        if table.name not in existing_tables:
            table.create(bind)
    existing_indexes = _index_names(bind)
    for table in metadata.sorted_tables:
        for index in table.indexes:
            if index.name and index.name not in existing_indexes:
                index.create(bind)


def downgrade() -> None:
    bind = op.get_bind()
    for table in reversed(metadata.sorted_tables):
        if table.name in sa.inspect(bind).get_table_names():
            table.drop(bind)
