"""add basic symbol fields

Revision ID: e6b2a9c4d8f0
Revises: d1f4a8c9e2b5
Create Date: 2026-06-04 00:00:00.000000
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "e6b2a9c4d8f0"
down_revision: Union[str, None] = "d1f4a8c9e2b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("symbol_universe", sa.Column("ts_code", sa.String(length=32), nullable=True))
    op.add_column("symbol_universe", sa.Column("area", sa.String(length=64), nullable=True))
    op.add_column("symbol_universe", sa.Column("industry_board", sa.String(length=128), nullable=True))
    op.add_column("symbol_universe", sa.Column("theme", sa.String(length=128), nullable=True))
    op.add_column("symbol_universe", sa.Column("market", sa.String(length=64), nullable=True))
    op.add_column("symbol_universe", sa.Column("list_date", sa.String(length=16), nullable=True))
    op.create_index("ix_symbol_universe_ts_code", "symbol_universe", ["ts_code"], unique=False)
    op.create_index("ix_symbol_universe_industry_board", "symbol_universe", ["industry_board"], unique=False)
    op.create_index("ix_symbol_universe_theme", "symbol_universe", ["theme"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_symbol_universe_theme", table_name="symbol_universe")
    op.drop_index("ix_symbol_universe_industry_board", table_name="symbol_universe")
    op.drop_index("ix_symbol_universe_ts_code", table_name="symbol_universe")
    op.drop_column("symbol_universe", "list_date")
    op.drop_column("symbol_universe", "market")
    op.drop_column("symbol_universe", "theme")
    op.drop_column("symbol_universe", "industry_board")
    op.drop_column("symbol_universe", "area")
    op.drop_column("symbol_universe", "ts_code")
