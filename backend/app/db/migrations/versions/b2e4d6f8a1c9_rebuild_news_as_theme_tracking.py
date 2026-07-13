"""rebuild news as theme tracking

Revision ID: b2e4d6f8a1c9
Revises: a9c4e7f1b2d8
Create Date: 2026-07-07 23:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b2e4d6f8a1c9"
down_revision: str | None = "a9c4e7f1b2d8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.types.TypeEngine:
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def _drop_index(name: str, table: str) -> None:
    op.execute(sa.text(f"DROP INDEX IF EXISTS {name}"))


def _drop_table(name: str) -> None:
    op.execute(sa.text(f"DROP TABLE IF EXISTS {name}"))


def upgrade() -> None:
    for table, indexes in (
        (
            "event_evidence",
            (
                "ix_event_evidence_content_hash",
                "ix_event_evidence_event_id",
                "ix_event_evidence_evidence_id",
                "ix_event_evidence_material_id",
            ),
        ),
        (
            "event_impacts",
            ("ix_event_impacts_event_id", "ix_event_impacts_sector", "ix_event_impacts_symbol"),
        ),
        (
            "news_events",
            (
                "ix_news_events_available_at",
                "ix_news_events_content_role",
                "ix_news_events_event_id",
                "ix_news_events_event_key",
                "ix_news_events_event_type",
                "ix_news_events_evidence_grade",
                "ix_news_events_published_at",
                "ix_news_events_raw_content_hash",
                "ix_news_events_risk_level",
                "ix_news_events_selection_eligible",
                "ix_news_events_source_level",
                "ix_news_events_source_name",
                "ix_news_events_source_type",
                "ix_news_events_verification_status",
            ),
        ),
        (
            "news_materials",
            (
                "ix_news_materials_body_status",
                "ix_news_materials_canonical_url",
                "ix_news_materials_content_hash",
                "ix_news_materials_content_role",
                "ix_news_materials_fetch_status",
                "ix_news_materials_material_id",
                "ix_news_materials_published_at",
                "ix_news_materials_publisher_domain",
                "ix_news_materials_publisher_name",
                "ix_news_materials_source_level",
            ),
        ),
    ):
        for index in indexes:
            _drop_index(index, table)
    for table in ("event_evidence", "event_impacts", "news_events", "news_materials"):
        _drop_table(table)

    op.create_table(
        "tracked_themes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("theme_id", sa.String(length=64), nullable=False),
        sa.Column("theme_key", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("core_claim", sa.Text(), nullable=False),
        sa.Column("keywords_json", _json_type(), nullable=False),
        sa.Column("assets_json", _json_type(), nullable=False),
        sa.Column("sectors_json", _json_type(), nullable=False),
        sa.Column("trigger_variables_json", _json_type(), nullable=False),
        sa.Column("counter_variables_json", _json_type(), nullable=False),
        sa.Column("query_json", _json_type(), nullable=False),
        sa.Column("daily_plan_relation_json", _json_type(), nullable=False),
        sa.Column("last_evidence_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tracked_themes_theme_id", "tracked_themes", ["theme_id"], unique=True)
    op.create_index("ix_tracked_themes_theme_key", "tracked_themes", ["theme_key"], unique=True)
    for column in ("name", "category", "status", "last_evidence_at"):
        op.create_index(f"ix_tracked_themes_{column}", "tracked_themes", [column])

    op.create_table(
        "theme_evidence",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("evidence_id", sa.String(length=64), nullable=False),
        sa.Column("theme_id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("source_name", sa.String(length=128), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("canonical_url", sa.Text(), nullable=False),
        sa.Column("source_level", sa.String(length=32), nullable=False),
        sa.Column("evidence_role", sa.String(length=32), nullable=False),
        sa.Column("direction", sa.String(length=32), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("published_at", sa.DateTime(), nullable=False),
        sa.Column("discovered_at", sa.DateTime(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("excerpt_text", sa.Text(), nullable=True),
        sa.Column("raw_json", _json_type(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("theme_id", "content_hash", name="uq_theme_evidence_theme_hash"),
    )
    op.create_index("ix_theme_evidence_evidence_id", "theme_evidence", ["evidence_id"], unique=True)
    for column in (
        "theme_id",
        "canonical_url",
        "source_name",
        "source_level",
        "evidence_role",
        "direction",
        "published_at",
        "content_hash",
    ):
        op.create_index(f"ix_theme_evidence_{column}", "theme_evidence", [column])

    op.create_table(
        "theme_causal_chains",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chain_id", sa.String(length=64), nullable=False),
        sa.Column("theme_id", sa.String(length=64), nullable=False),
        sa.Column("step_order", sa.Integer(), nullable=False),
        sa.Column("step_type", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=256), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("evidence_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_theme_causal_chains_chain_id", "theme_causal_chains", ["chain_id"], unique=True)
    for column in ("theme_id", "step_type", "evidence_id"):
        op.create_index(f"ix_theme_causal_chains_{column}", "theme_causal_chains", [column])

    op.create_table(
        "theme_market_impacts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("impact_id", sa.String(length=64), nullable=False),
        sa.Column("theme_id", sa.String(length=64), nullable=False),
        sa.Column("target_type", sa.String(length=32), nullable=False),
        sa.Column("target_name", sa.String(length=128), nullable=False),
        sa.Column("direction", sa.String(length=32), nullable=False),
        sa.Column("strength", sa.Float(), nullable=False),
        sa.Column("relation", sa.String(length=32), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_theme_market_impacts_impact_id", "theme_market_impacts", ["impact_id"], unique=True)
    for column in ("theme_id", "target_type", "target_name", "relation"):
        op.create_index(f"ix_theme_market_impacts_{column}", "theme_market_impacts", [column])


def downgrade() -> None:
    for table, indexes in (
        (
            "theme_market_impacts",
            (
                "ix_theme_market_impacts_relation",
                "ix_theme_market_impacts_target_name",
                "ix_theme_market_impacts_target_type",
                "ix_theme_market_impacts_theme_id",
                "ix_theme_market_impacts_impact_id",
            ),
        ),
        (
            "theme_causal_chains",
            (
                "ix_theme_causal_chains_evidence_id",
                "ix_theme_causal_chains_step_type",
                "ix_theme_causal_chains_theme_id",
                "ix_theme_causal_chains_chain_id",
            ),
        ),
        (
            "theme_evidence",
            (
                "ix_theme_evidence_content_hash",
                "ix_theme_evidence_published_at",
                "ix_theme_evidence_direction",
                "ix_theme_evidence_evidence_role",
                "ix_theme_evidence_source_level",
                "ix_theme_evidence_source_name",
                "ix_theme_evidence_canonical_url",
                "ix_theme_evidence_theme_id",
                "ix_theme_evidence_evidence_id",
            ),
        ),
        (
            "tracked_themes",
            (
                "ix_tracked_themes_last_evidence_at",
                "ix_tracked_themes_status",
                "ix_tracked_themes_category",
                "ix_tracked_themes_name",
                "ix_tracked_themes_theme_key",
                "ix_tracked_themes_theme_id",
            ),
        ),
    ):
        for index in indexes:
            _drop_index(index, table)
        _drop_table(table)
