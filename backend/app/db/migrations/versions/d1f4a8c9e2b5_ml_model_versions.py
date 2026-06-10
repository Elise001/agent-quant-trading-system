"""add ml model versions

Revision ID: d1f4a8c9e2b5
Revises: c2e8f1a4b9d7
Create Date: 2026-06-04 00:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql.type_api import TypeEngine


revision: str = "d1f4a8c9e2b5"
down_revision: Union[str, None] = "c2e8f1a4b9d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _jsonb() -> TypeEngine:
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def upgrade() -> None:
    op.create_table(
        "ml_model_versions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("model_id", sa.String(length=64), nullable=False),
        sa.Column("engine", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("publish_status", sa.String(length=32), nullable=False),
        sa.Column("artifact_dir", sa.Text(), nullable=False),
        sa.Column("sample_count", sa.Integer(), nullable=False),
        sa.Column("feature_names_json", _jsonb(), nullable=False),
        sa.Column("target_names_json", _jsonb(), nullable=False),
        sa.Column("submodels_json", _jsonb(), nullable=False),
        sa.Column("metrics_json", _jsonb(), nullable=False),
        sa.Column("training_window_json", _jsonb(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ml_model_versions_engine", "ml_model_versions", ["engine"], unique=False)
    op.create_index("ix_ml_model_versions_model_id", "ml_model_versions", ["model_id"], unique=True)
    op.create_index("ix_ml_model_versions_publish_status", "ml_model_versions", ["publish_status"], unique=False)
    op.create_index("ix_ml_model_versions_review_status", "ml_model_versions", ["review_status"], unique=False)
    op.create_index("ix_ml_model_versions_status", "ml_model_versions", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_ml_model_versions_status", table_name="ml_model_versions")
    op.drop_index("ix_ml_model_versions_review_status", table_name="ml_model_versions")
    op.drop_index("ix_ml_model_versions_publish_status", table_name="ml_model_versions")
    op.drop_index("ix_ml_model_versions_model_id", table_name="ml_model_versions")
    op.drop_index("ix_ml_model_versions_engine", table_name="ml_model_versions")
    op.drop_table("ml_model_versions")
