"""add data source quota usage ledger

Revision ID: a7f3d9c2e6b1
Revises: b4f7e2a9c8d1
Create Date: 2026-06-02 00:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a7f3d9c2e6b1"
down_revision: Union[str, None] = "b4f7e2a9c8d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "data_source_quota_usage",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("endpoint", sa.String(length=128), nullable=False),
        sa.Column("quota_date", sa.Date(), nullable=False),
        sa.Column("scope", sa.String(length=32), nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=True),
        sa.Column("batch_id", sa.String(length=64), nullable=True),
        sa.Column("request_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_data_source_quota_usage_source", "data_source_quota_usage", ["source"])
    op.create_index("ix_data_source_quota_usage_quota_date", "data_source_quota_usage", ["quota_date"])
    op.create_index("ix_data_source_quota_usage_scope", "data_source_quota_usage", ["scope"])
    op.create_index("ix_data_source_quota_usage_job_id", "data_source_quota_usage", ["job_id"])
    op.create_index("ix_data_source_quota_usage_batch_id", "data_source_quota_usage", ["batch_id"])
    op.create_index("ix_data_source_quota_usage_status", "data_source_quota_usage", ["status"])


def downgrade() -> None:
    op.drop_index("ix_data_source_quota_usage_status", table_name="data_source_quota_usage")
    op.drop_index("ix_data_source_quota_usage_batch_id", table_name="data_source_quota_usage")
    op.drop_index("ix_data_source_quota_usage_job_id", table_name="data_source_quota_usage")
    op.drop_index("ix_data_source_quota_usage_scope", table_name="data_source_quota_usage")
    op.drop_index("ix_data_source_quota_usage_quota_date", table_name="data_source_quota_usage")
    op.drop_index("ix_data_source_quota_usage_source", table_name="data_source_quota_usage")
    op.drop_table("data_source_quota_usage")
