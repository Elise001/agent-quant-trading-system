"""event fetch jobs

Revision ID: f8a7c6d5e4b3
Revises: e6b2a9c4d8f0
Create Date: 2026-06-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f8a7c6d5e4b3"
down_revision: str | None = "e6b2a9c4d8f0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "event_fetch_jobs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("budget_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("stats_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("agent_summary_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_event_fetch_jobs_job_id", "event_fetch_jobs", ["job_id"], unique=True)
    op.create_index("ix_event_fetch_jobs_status", "event_fetch_jobs", ["status"], unique=False)

    op.create_table(
        "event_fetch_source_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("source_name", sa.String(length=128), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("fetched_count", sa.Integer(), nullable=False),
        sa.Column("kept_count", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_event_fetch_source_items_job_id", "event_fetch_source_items", ["job_id"], unique=False)
    op.create_index("ix_event_fetch_source_items_source_name", "event_fetch_source_items", ["source_name"], unique=False)
    op.create_index("ix_event_fetch_source_items_status", "event_fetch_source_items", ["status"], unique=False)

    op.create_table(
        "event_raw_evidence",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("source_name", sa.String(length=128), nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("content_excerpt", sa.Text(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("evidence_hash", sa.String(length=128), nullable=False),
        sa.Column("quality_score", sa.Float(), nullable=True),
        sa.Column("raw_payload_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_event_raw_evidence_job_id", "event_raw_evidence", ["job_id"], unique=False)
    op.create_index("ix_event_raw_evidence_source_name", "event_raw_evidence", ["source_name"], unique=False)
    op.create_index("ix_event_raw_evidence_evidence_hash", "event_raw_evidence", ["evidence_hash"], unique=False)

    op.create_table(
        "event_agent_artifacts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.String(length=64), nullable=False),
        sa.Column("stage", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("model_provider", sa.String(length=64), nullable=True),
        sa.Column("model_name", sa.String(length=128), nullable=True),
        sa.Column("prompt_version", sa.String(length=64), nullable=True),
        sa.Column("input_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("output_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_event_agent_artifacts_job_id", "event_agent_artifacts", ["job_id"], unique=False)
    op.create_index("ix_event_agent_artifacts_stage", "event_agent_artifacts", ["stage"], unique=False)
    op.create_index("ix_event_agent_artifacts_status", "event_agent_artifacts", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_event_agent_artifacts_status", table_name="event_agent_artifacts")
    op.drop_index("ix_event_agent_artifacts_stage", table_name="event_agent_artifacts")
    op.drop_index("ix_event_agent_artifacts_job_id", table_name="event_agent_artifacts")
    op.drop_table("event_agent_artifacts")
    op.drop_index("ix_event_raw_evidence_evidence_hash", table_name="event_raw_evidence")
    op.drop_index("ix_event_raw_evidence_source_name", table_name="event_raw_evidence")
    op.drop_index("ix_event_raw_evidence_job_id", table_name="event_raw_evidence")
    op.drop_table("event_raw_evidence")
    op.drop_index("ix_event_fetch_source_items_status", table_name="event_fetch_source_items")
    op.drop_index("ix_event_fetch_source_items_source_name", table_name="event_fetch_source_items")
    op.drop_index("ix_event_fetch_source_items_job_id", table_name="event_fetch_source_items")
    op.drop_table("event_fetch_source_items")
    op.drop_index("ix_event_fetch_jobs_status", table_name="event_fetch_jobs")
    op.drop_index("ix_event_fetch_jobs_job_id", table_name="event_fetch_jobs")
    op.drop_table("event_fetch_jobs")
