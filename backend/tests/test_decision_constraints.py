from datetime import date

import pytest

from app.core.enums import AssetType, DecisionType, RiskLevel, Timeframe
from app.schemas.agent_result import AgentResult
from app.schemas.decision import DecisionResult, RiskArbitrationResult
from app.schemas.market_packet import MarketPacket, PacketMetadata, PriceSnapshot, SymbolInfo, TechnicalSnapshot
from app.services.decision_service import DecisionService


def test_block_risk_cannot_permit_buy():
    with pytest.raises(ValueError):
        RiskArbitrationResult(
            run_id="r1",
            symbol="000001",
            asset_type=AssetType.A_SHARE,
            timeframe=Timeframe.DAY_1,
            trade_date=date(2026, 5, 27),
            risk_level=RiskLevel.BLOCK,
            decision_permission=[DecisionType.BUY],
        )


def test_high_risk_cannot_produce_buy():
    with pytest.raises(ValueError):
        DecisionResult(
            run_id="r1",
            symbol="000001",
            asset_type=AssetType.A_SHARE,
            timeframe=Timeframe.DAY_1,
            trade_date=date(2026, 5, 27),
            decision=DecisionType.BUY,
            confidence=80,
            risk_level=RiskLevel.HIGH,
            reason="invalid",
        )


def _packet(close=10.0, ma5=9.8, ma10=9.6, ma20=9.2, volatility=3.0):
    return MarketPacket(
        run_id="r-plan",
        symbol="000001",
        asset_type=AssetType.A_SHARE,
        timeframe=Timeframe.DAY_1,
        trade_date=date(2026, 5, 27),
        symbol_info=SymbolInfo(code="000001"),
        price=PriceSnapshot(close=close),
        technical=TechnicalSnapshot(ma5=ma5, ma10=ma10, ma20=ma20, volatility=volatility, close_above_ma20=True),
        metadata=PacketMetadata(data_source="test", quality_score=90),
    )


def test_low_risk_buy_generates_direct_buy_trade_plan():
    plan = DecisionService()._trade_plan(_packet(), DecisionType.BUY, RiskLevel.LOW)

    assert plan.buy_allowed is True
    assert plan.action_label == "买入"
    assert plan.entry_price_low == 9.75
    assert plan.entry_price_high == 10.0
    assert plan.plan_horizon == "日线波段观察，预计 5-20 个交易日内验证"
    assert plan.stop_loss_price is not None
    assert plan.stop_loss_pct is not None
    assert plan.take_profit_price is not None
    assert plan.take_profit_pct is not None
    assert plan.risk_reward_ratio is not None
    assert plan.max_position_pct is not None
    assert plan.entry_basis
    assert plan.position_basis
    assert plan.evidence_refs
    assert plan.data_as_of["analysis_trade_date"] == "2026-05-27"
    assert plan.buy_conditions
    assert plan.cancel_conditions
    assert plan.add_position_rules
    assert plan.reduce_position_rules


def test_high_or_block_risk_trade_plan_blocks_buying():
    plan = DecisionService()._trade_plan(_packet(), DecisionType.REDUCE, RiskLevel.HIGH)

    assert plan.buy_allowed is False
    assert plan.entry_price_low is None
    assert plan.entry_price_high is None
    assert plan.action_label == "暂不买入"
    assert plan.max_position_pct == 0
    assert plan.position_hint == "0%"
    assert plan.evidence_refs


def test_trade_plan_uses_volatility_buffer_when_no_ma_support():
    plan = DecisionService()._trade_plan(
        _packet(close=10.0, ma5=10.8, ma10=10.6, ma20=10.3, volatility=5.0),
        DecisionType.BUY,
        RiskLevel.LOW,
    )

    assert plan.entry_price_low == 9.45
    assert plan.entry_price_high == 10.0
    assert "波动缓冲" in plan.entry_basis[0]


def test_decision_reason_hides_internal_service_name():
    reason = DecisionService()._decision_reason(
        AgentResult(
            run_id="r1",
            symbol="000001",
            asset_type=AssetType.A_SHARE,
            timeframe=Timeframe.DAY_1,
            trade_date=date(2026, 5, 27),
            agent_name="decision_agent",
            status="SUCCESS",
            summary="AI 决策建议为 CONDITIONAL_BUY。",
            score=70,
            reasoning=[],
            evidence={},
        ),
        constrained=True,
    )

    assert "DecisionService" not in reason
    assert "交易计划" in reason
    assert "风险权限" in reason
