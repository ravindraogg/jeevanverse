"""Remediation schema: auth users, evaluator isolation, durable job metadata,
evidence block index, audit hash chain, fraud review timestamp, SOAP outbox
retry/reconciliation metadata.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_remediation_schema"
down_revision = "0001_baseline_schema"
branch_labels = None
depends_on = None


def _inspector():
    return sa.inspect(op.get_bind())


def _has_table(name: str) -> bool:
    return name in _inspector().get_table_names()


def _columns(table: str) -> set[str]:
    return {col["name"] for col in _inspector().get_columns(table)}


def _add_column(table: str, column: sa.Column) -> None:
    if column.name not in _columns(table):
        op.add_column(table, column)


def _index_names(table: str) -> set[str]:
    return {idx["name"] for idx in _inspector().get_indexes(table)}


def _create_index(name: str, table: str, columns: list[str], unique: bool = False) -> None:
    if name not in _index_names(table):
        op.create_index(name, table, columns, unique=unique)


def upgrade() -> None:
    if not _has_table("users"):
        op.create_table(
            "users",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("tenant_id", sa.String(64), nullable=False, server_default="starr-default"),
            sa.Column("username", sa.String(128), nullable=False),
            sa.Column("password_hash", sa.String(255), nullable=False),
            sa.Column("role", sa.String(32), nullable=False),
            sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("1")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )
        _create_index("ix_users_tenant_id", "users", ["tenant_id"])
        _create_index("ix_users_username", "users", ["username"], unique=True)
        _create_index("ix_users_role", "users", ["role"])

    _add_column("claims", sa.Column("eval_claim_id", sa.String(128), nullable=True))
    _add_column("claims", sa.Column("eval_request_hash", sa.String(64), nullable=True))
    _add_column("claims", sa.Column("bill_fingerprint", sa.String(255), nullable=True))
    _create_index("ix_claims_eval_claim_id", "claims", ["eval_claim_id"], unique=True)
    _create_index("ix_claims_bill_fingerprint", "claims", ["bill_fingerprint"])

    _add_column("processing_jobs", sa.Column("max_retries", sa.Integer(), nullable=False, server_default="3"))
    _add_column("processing_jobs", sa.Column("replay_count", sa.Integer(), nullable=False, server_default="0"))
    _add_column("processing_jobs", sa.Column("stage_timings_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
    _add_column("processing_jobs", sa.Column("queued_at", sa.DateTime(timezone=True), nullable=True))
    _add_column("processing_jobs", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
    _add_column("processing_jobs", sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True))
    _add_column("processing_jobs", sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    _add_column("processing_jobs", sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True))
    _add_column("processing_jobs", sa.Column("dead_lettered_at", sa.DateTime(timezone=True), nullable=True))

    _add_column("extracted_fields", sa.Column("ocr_block_index", sa.Integer(), nullable=True))
    _add_column("fraud_signals", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    _add_column("audit_events", sa.Column("prev_hash", sa.String(64), nullable=True))
    _add_column("audit_events", sa.Column("event_hash", sa.String(64), nullable=True))

    _add_column("soap_deliveries", sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=True))
    _add_column("soap_deliveries", sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True))
    _add_column("soap_deliveries", sa.Column("reconciled_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for table, columns in {
        "soap_deliveries": ["reconciled_at", "next_retry_at", "last_attempt_at"],
        "audit_events": ["event_hash", "prev_hash"],
        "fraud_signals": ["reviewed_at"],
        "extracted_fields": ["ocr_block_index"],
        "processing_jobs": [
            "dead_lettered_at",
            "next_attempt_at",
            "last_heartbeat_at",
            "finished_at",
            "started_at",
            "queued_at",
            "stage_timings_json",
            "replay_count",
            "max_retries",
        ],
        "claims": ["bill_fingerprint", "eval_request_hash", "eval_claim_id"],
    }.items():
        existing = _columns(table)
        with op.batch_alter_table(table) as batch:
            for col in columns:
                if col in existing:
                    batch.drop_column(col)
    for name, table in [
        ("ix_claims_bill_fingerprint", "claims"),
        ("ix_claims_eval_claim_id", "claims"),
    ]:
        if name in _index_names(table):
            op.drop_index(name, table_name=table)
    if _has_table("users"):
        op.drop_table("users")
