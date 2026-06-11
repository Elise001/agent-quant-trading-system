"""add trade plan simulation oms

Revision ID: 8f1a3c5d7e90
Revises: 7e9f2a4c1b30
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "8f1a3c5d7e90"
down_revision = "7e9f2a4c1b30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "trade_plans",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("plan_id", sa.String(64), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("name", sa.String(128)),
        sa.Column("asset_type", sa.String(32), nullable=False, server_default="A_SHARE"),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("source_run_id", sa.String(64)),
        sa.Column("source_phase", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="WAITING"),
        sa.Column("decision", sa.String(32)),
        sa.Column("entry_price_low", sa.Float()),
        sa.Column("entry_price_high", sa.Float()),
        sa.Column("trigger_price", sa.Float()),
        sa.Column("stop_loss_price", sa.Float()),
        sa.Column("take_profit_price", sa.Float()),
        sa.Column("max_position_pct", sa.Float()),
        sa.Column("risk_reward_ratio", sa.Float()),
        sa.Column("horizon_days", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("expires_on", sa.Date()),
        sa.Column("triggered_at", sa.DateTime()),
        sa.Column("closed_at", sa.DateTime()),
        sa.Column("latest_price", sa.Float()),
        sa.Column("evidence_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("plan_id", name="uq_trade_plans_plan_id"),
    )
    for column in ("plan_id", "symbol", "asset_type", "trade_date", "source_run_id", "source_phase", "status", "expires_on"):
        op.create_index(f"ix_trade_plans_{column}", "trade_plans", [column])

    op.create_table(
        "trade_plan_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("plan_id", sa.String(64), sa.ForeignKey("trade_plans.plan_id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("phase", sa.String(32), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("from_status", sa.String(32)),
        sa.Column("to_status", sa.String(32)),
        sa.Column("price", sa.Float()),
        sa.Column("quantity", sa.Integer()),
        sa.Column("reason", sa.Text()),
        sa.Column("details_json", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    for column in ("plan_id", "event_date", "phase", "event_type"):
        op.create_index(f"ix_trade_plan_events_{column}", "trade_plan_events", [column])

    op.create_table(
        "simulation_positions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("plan_id", sa.String(64), sa.ForeignKey("trade_plans.plan_id", ondelete="CASCADE"), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("asset_type", sa.String(32), nullable=False, server_default="A_SHARE"),
        sa.Column("status", sa.String(32), nullable=False, server_default="OPEN"),
        sa.Column("opened_on", sa.Date(), nullable=False),
        sa.Column("closed_on", sa.Date()),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("available_quantity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("average_cost", sa.Float(), nullable=False),
        sa.Column("current_price", sa.Float()),
        sa.Column("market_value", sa.Float()),
        sa.Column("realized_pnl", sa.Float(), nullable=False, server_default="0"),
        sa.Column("unrealized_pnl", sa.Float()),
        sa.Column("stop_loss_price", sa.Float()),
        sa.Column("take_profit_price", sa.Float()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("plan_id", name="uq_simulation_positions_plan_id"),
    )
    for column in ("plan_id", "symbol", "status", "opened_on", "closed_on"):
        op.create_index(f"ix_simulation_positions_{column}", "simulation_positions", [column])

    op.create_table(
        "simulated_fills",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("fill_id", sa.String(64), nullable=False),
        sa.Column("plan_id", sa.String(64), sa.ForeignKey("trade_plans.plan_id", ondelete="CASCADE"), nullable=False),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("phase", sa.String(32), nullable=False),
        sa.Column("side", sa.String(8), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("reference_price", sa.Float(), nullable=False),
        sa.Column("fill_price", sa.Float(), nullable=False),
        sa.Column("fee_amount", sa.Float(), nullable=False, server_default="0"),
        sa.Column("slippage_bps", sa.Float(), nullable=False, server_default="8"),
        sa.Column("reason", sa.Text()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("fill_id", name="uq_simulated_fills_fill_id"),
    )
    for column in ("fill_id", "plan_id", "symbol", "trade_date", "phase", "side"):
        op.create_index(f"ix_simulated_fills_{column}", "simulated_fills", [column])


def downgrade() -> None:
    op.drop_table("simulated_fills")
    op.drop_table("simulation_positions")
    op.drop_table("trade_plan_events")
    op.drop_table("trade_plans")
