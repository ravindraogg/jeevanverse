"""M7 day-care claim type, non-network co-pay, and date-versioned rule fields.

Revision ID: 0003_m7_daycare_network_rules
Revises: 0002_remediation_schema
Create Date: 2026-12-25
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0003_m7_daycare_network_rules"
down_revision = "0002_remediation_schema"
branch_labels = None
depends_on = None


def _columns(inspector: sa.Inspector, table: str) -> set[str]:
    if not inspector.has_table(table):
        return set()
    return {col["name"] for col in inspector.get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    claim_cols = _columns(inspector, "claims")
    with op.batch_alter_table("claims") as batch:
        if "is_network_hospital" not in claim_cols:
            batch.add_column(sa.Column("is_network_hospital", sa.Boolean(), nullable=True))
        if "policy_rule_version" not in claim_cols:
            batch.add_column(sa.Column("policy_rule_version", sa.String(length=32), nullable=True))
        if "network_updated_by" not in claim_cols:
            batch.add_column(sa.Column("network_updated_by", sa.String(length=64), nullable=True))
        if "network_updated_at" not in claim_cols:
            batch.add_column(sa.Column("network_updated_at", sa.DateTime(timezone=True), nullable=True))
        if "network_update_reason" not in claim_cols:
            batch.add_column(sa.Column("network_update_reason", sa.Text(), nullable=True))

    adj_cols = _columns(inspector, "adjudication_runs")
    if "copay_breakdown_json" not in adj_cols:
        with op.batch_alter_table("adjudication_runs") as batch:
            batch.add_column(sa.Column("copay_breakdown_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    adj_cols = _columns(inspector, "adjudication_runs")
    if "copay_breakdown_json" in adj_cols:
        with op.batch_alter_table("adjudication_runs") as batch:
            batch.drop_column("copay_breakdown_json")

    claim_cols = _columns(inspector, "claims")
    with op.batch_alter_table("claims") as batch:
        for col in (
            "network_update_reason",
            "network_updated_at",
            "network_updated_by",
            "policy_rule_version",
            "is_network_hospital",
        ):
            if col in claim_cols:
                batch.drop_column(col)
