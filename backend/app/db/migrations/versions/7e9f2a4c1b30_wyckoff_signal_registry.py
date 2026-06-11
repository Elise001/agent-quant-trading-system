"""add wyckoff signal registry

Revision ID: 7e9f2a4c1b30
Revises: 6d8e1f3a9b20
"""

from alembic import op
import sqlalchemy as sa


revision = "7e9f2a4c1b30"
down_revision = "6d8e1f3a9b20"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wyckoff_signal_registry",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("signal_type", sa.String(32), nullable=False),
        sa.Column("track", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="OBSERVING"),
        sa.Column("weight_multiplier", sa.Float(), nullable=False, server_default="1"),
        sa.Column("sample_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("hit_rate", sa.Float(), nullable=True),
        sa.Column("avg_return", sa.Float(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False, server_default="样本不足，继续观察。"),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("signal_type", "track", name="uq_wyckoff_signal_registry_signal_track"),
    )
    op.create_index("ix_wyckoff_signal_registry_signal_type", "wyckoff_signal_registry", ["signal_type"])
    op.create_index("ix_wyckoff_signal_registry_track", "wyckoff_signal_registry", ["track"])
    op.create_index("ix_wyckoff_signal_registry_status", "wyckoff_signal_registry", ["status"])


def downgrade() -> None:
    op.drop_index("ix_wyckoff_signal_registry_status", table_name="wyckoff_signal_registry")
    op.drop_index("ix_wyckoff_signal_registry_track", table_name="wyckoff_signal_registry")
    op.drop_index("ix_wyckoff_signal_registry_signal_type", table_name="wyckoff_signal_registry")
    op.drop_table("wyckoff_signal_registry")
