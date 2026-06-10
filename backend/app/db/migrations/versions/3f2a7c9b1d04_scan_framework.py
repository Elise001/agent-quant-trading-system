"""scan_framework

Revision ID: 3f2a7c9b1d04
Revises: 6f0b5c2d9a1e
Create Date: 2026-05-27 20:05:00.000000
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "3f2a7c9b1d04"
down_revision = "6f0b5c2d9a1e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "market_data_source_health",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("last_success_at", sa.DateTime(), nullable=True),
        sa.Column("last_failed_at", sa.DateTime(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("quota_state_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("field_coverage_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_market_data_source_health_source"), "market_data_source_health", ["source"], unique=True)
    op.create_index(op.f("ix_market_data_source_health_status"), "market_data_source_health", ["status"], unique=False)

    op.create_table(
        "scan_job_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("scan_id", sa.String(length=64), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("asset_type", sa.String(length=32), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("context_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_scan_job_items_run_id"), "scan_job_items", ["run_id"], unique=False)
    op.create_index(op.f("ix_scan_job_items_scan_id"), "scan_job_items", ["scan_id"], unique=False)
    op.create_index(op.f("ix_scan_job_items_status"), "scan_job_items", ["status"], unique=False)
    op.create_index(op.f("ix_scan_job_items_symbol"), "scan_job_items", ["symbol"], unique=False)

    op.create_table(
        "scan_jobs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("scan_id", sa.String(length=64), nullable=False),
        sa.Column("scan_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("scope_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("total_items", sa.Integer(), nullable=False),
        sa.Column("success_items", sa.Integer(), nullable=False),
        sa.Column("failed_items", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_scan_jobs_scan_id"), "scan_jobs", ["scan_id"], unique=True)
    op.create_index(op.f("ix_scan_jobs_scan_type"), "scan_jobs", ["scan_type"], unique=False)
    op.create_index(op.f("ix_scan_jobs_status"), "scan_jobs", ["status"], unique=False)

    op.create_table(
        "symbol_universe",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=True),
        sa.Column("asset_type", sa.String(length=32), nullable=False),
        sa.Column("exchange", sa.String(length=32), nullable=True),
        sa.Column("listed_status", sa.String(length=32), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_symbol_universe_asset_type"), "symbol_universe", ["asset_type"], unique=False)
    op.create_index(op.f("ix_symbol_universe_exchange"), "symbol_universe", ["exchange"], unique=False)
    op.create_index(op.f("ix_symbol_universe_symbol"), "symbol_universe", ["symbol"], unique=True)

    op.create_table(
        "sector_theme_mappings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("sector", sa.String(length=128), nullable=True),
        sa.Column("industry", sa.String(length=128), nullable=True),
        sa.Column("theme", sa.String(length=128), nullable=True),
        sa.Column("concept", sa.String(length=128), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_sector_theme_mappings_concept"), "sector_theme_mappings", ["concept"], unique=False)
    op.create_index(op.f("ix_sector_theme_mappings_industry"), "sector_theme_mappings", ["industry"], unique=False)
    op.create_index(op.f("ix_sector_theme_mappings_sector"), "sector_theme_mappings", ["sector"], unique=False)
    op.create_index(op.f("ix_sector_theme_mappings_symbol"), "sector_theme_mappings", ["symbol"], unique=False)
    op.create_index(op.f("ix_sector_theme_mappings_theme"), "sector_theme_mappings", ["theme"], unique=False)

    op.create_table(
        "leader_candidates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("scan_id", sa.String(length=64), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("asset_type", sa.String(length=32), nullable=False),
        sa.Column("sector", sa.String(length=128), nullable=True),
        sa.Column("theme", sa.String(length=128), nullable=True),
        sa.Column("rank_score", sa.Float(), nullable=True),
        sa.Column("reason_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("latest_run_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_leader_candidates_latest_run_id"), "leader_candidates", ["latest_run_id"], unique=False)
    op.create_index(op.f("ix_leader_candidates_scan_id"), "leader_candidates", ["scan_id"], unique=False)
    op.create_index(op.f("ix_leader_candidates_sector"), "leader_candidates", ["sector"], unique=False)
    op.create_index(op.f("ix_leader_candidates_symbol"), "leader_candidates", ["symbol"], unique=False)
    op.create_index(op.f("ix_leader_candidates_theme"), "leader_candidates", ["theme"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_leader_candidates_theme"), table_name="leader_candidates")
    op.drop_index(op.f("ix_leader_candidates_symbol"), table_name="leader_candidates")
    op.drop_index(op.f("ix_leader_candidates_sector"), table_name="leader_candidates")
    op.drop_index(op.f("ix_leader_candidates_scan_id"), table_name="leader_candidates")
    op.drop_index(op.f("ix_leader_candidates_latest_run_id"), table_name="leader_candidates")
    op.drop_table("leader_candidates")
    op.drop_index(op.f("ix_sector_theme_mappings_theme"), table_name="sector_theme_mappings")
    op.drop_index(op.f("ix_sector_theme_mappings_symbol"), table_name="sector_theme_mappings")
    op.drop_index(op.f("ix_sector_theme_mappings_sector"), table_name="sector_theme_mappings")
    op.drop_index(op.f("ix_sector_theme_mappings_industry"), table_name="sector_theme_mappings")
    op.drop_index(op.f("ix_sector_theme_mappings_concept"), table_name="sector_theme_mappings")
    op.drop_table("sector_theme_mappings")
    op.drop_index(op.f("ix_symbol_universe_symbol"), table_name="symbol_universe")
    op.drop_index(op.f("ix_symbol_universe_exchange"), table_name="symbol_universe")
    op.drop_index(op.f("ix_symbol_universe_asset_type"), table_name="symbol_universe")
    op.drop_table("symbol_universe")
    op.drop_index(op.f("ix_scan_jobs_status"), table_name="scan_jobs")
    op.drop_index(op.f("ix_scan_jobs_scan_type"), table_name="scan_jobs")
    op.drop_index(op.f("ix_scan_jobs_scan_id"), table_name="scan_jobs")
    op.drop_table("scan_jobs")
    op.drop_index(op.f("ix_scan_job_items_symbol"), table_name="scan_job_items")
    op.drop_index(op.f("ix_scan_job_items_status"), table_name="scan_job_items")
    op.drop_index(op.f("ix_scan_job_items_scan_id"), table_name="scan_job_items")
    op.drop_index(op.f("ix_scan_job_items_run_id"), table_name="scan_job_items")
    op.drop_table("scan_job_items")
    op.drop_index(op.f("ix_market_data_source_health_status"), table_name="market_data_source_health")
    op.drop_index(op.f("ix_market_data_source_health_source"), table_name="market_data_source_health")
    op.drop_table("market_data_source_health")
