"""enforce a single current version for each strategy

Revision ID: e8b4c6d2a1f0
Revises: c7a9e4d2b6f1
Create Date: 2026-06-14 01:10:00
"""

import sqlalchemy as sa
from alembic import op

revision = "e8b4c6d2a1f0"
down_revision = "c7a9e4d2b6f1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        WITH ranked AS (
            SELECT id,
                   row_number() OVER (
                       PARTITION BY strategy_key
                       ORDER BY effective_from DESC NULLS LAST, version DESC, id DESC
                   ) AS position
            FROM strategy_versions
            WHERE retired_at IS NULL
        )
        UPDATE strategy_versions AS strategy
        SET status = 'RETIRED', retired_at = CURRENT_TIMESTAMP
        FROM ranked
        WHERE strategy.id = ranked.id AND ranked.position > 1
        """
    )
    op.create_index(
        "uq_strategy_versions_current_key",
        "strategy_versions",
        ["strategy_key"],
        unique=True,
        postgresql_where=sa.text("retired_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_strategy_versions_current_key", table_name="strategy_versions")
