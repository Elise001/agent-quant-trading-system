"""rebuild news event evidence

Revision ID: f5c8e1a3b6d9
Revises: f4b7d9e2a3c5
Create Date: 2026-06-13 10:00:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f5c8e1a3b6d9"
down_revision = "f4b7d9e2a3c5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    jsonb = postgresql.JSONB(astext_type=sa.Text())
    op.create_table(
        "news_materials",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("material_id", sa.String(length=64), nullable=False),
        sa.Column("discovery_url", sa.Text(), nullable=False),
        sa.Column("canonical_url", sa.Text(), nullable=False),
        sa.Column("publisher_name", sa.String(length=128), nullable=False),
        sa.Column("publisher_domain", sa.String(length=128), nullable=False),
        sa.Column("source_level", sa.String(length=32), nullable=False),
        sa.Column("content_role", sa.String(length=32), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text()),
        sa.Column("body_text", sa.Text()),
        sa.Column("content_type", sa.String(length=32), nullable=False, server_default="HTML"),
        sa.Column("published_at", sa.DateTime(), nullable=False),
        sa.Column("discovered_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("fetched_at", sa.DateTime()),
        sa.Column("fetch_status", sa.String(length=32), nullable=False, server_default="DISCOVERED"),
        sa.Column("body_status", sa.String(length=32), nullable=False, server_default="MISSING"),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("raw_json", jsonb, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_news_materials_material_id", "news_materials", ["material_id"], unique=True)
    op.create_index("ix_news_materials_canonical_url", "news_materials", ["canonical_url"], unique=True)
    for column in (
        "publisher_name",
        "publisher_domain",
        "source_level",
        "content_role",
        "published_at",
        "fetch_status",
        "body_status",
        "content_hash",
    ):
        op.create_index(f"ix_news_materials_{column}", "news_materials", [column])

    op.add_column("news_events", sa.Column("event_key", sa.String(length=64), nullable=True))
    op.add_column(
        "news_events",
        sa.Column("content_role", sa.String(length=32), nullable=False, server_default="DISCOVERY"),
    )
    op.add_column(
        "news_events",
        sa.Column("evidence_grade", sa.String(length=32), nullable=False, server_default="DISCOVERY"),
    )
    op.add_column(
        "news_events",
        sa.Column("available_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.add_column(
        "news_events",
        sa.Column("selection_eligible", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("news_events", sa.Column("fact_json", jsonb, nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.add_column(
        "news_events",
        sa.Column("expectation_json", jsonb, nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.add_column(
        "news_events",
        sa.Column("causal_chain_json", jsonb, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column(
        "news_events",
        sa.Column("counter_evidence_json", jsonb, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.execute("UPDATE news_events SET event_key = raw_content_hash WHERE event_key IS NULL")
    op.alter_column("news_events", "event_key", nullable=False)
    op.create_index("ix_news_events_event_key", "news_events", ["event_key"], unique=True)
    for column in ("content_role", "evidence_grade", "available_at", "selection_eligible"):
        op.create_index(f"ix_news_events_{column}", "news_events", [column])

    op.add_column("event_evidence", sa.Column("material_id", sa.String(length=64)))
    op.add_column("event_evidence", sa.Column("excerpt_text", sa.Text()))
    op.add_column("event_evidence", sa.Column("locator", sa.String(length=256)))
    op.create_index("ix_event_evidence_material_id", "event_evidence", ["material_id"])


def downgrade() -> None:
    op.drop_index("ix_event_evidence_material_id", table_name="event_evidence")
    op.drop_column("event_evidence", "locator")
    op.drop_column("event_evidence", "excerpt_text")
    op.drop_column("event_evidence", "material_id")
    for column in ("selection_eligible", "available_at", "evidence_grade", "content_role"):
        op.drop_index(f"ix_news_events_{column}", table_name="news_events")
    op.drop_index("ix_news_events_event_key", table_name="news_events")
    for column in (
        "counter_evidence_json",
        "causal_chain_json",
        "expectation_json",
        "fact_json",
        "selection_eligible",
        "available_at",
        "evidence_grade",
        "content_role",
        "event_key",
    ):
        op.drop_column("news_events", column)
    op.drop_table("news_materials")
