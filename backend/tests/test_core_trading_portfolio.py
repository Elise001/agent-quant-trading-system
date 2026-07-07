from datetime import date, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import delete

from app.db.models import (
    DailyBarRecord,
    PositionEventRecord,
    PositionRecord,
    StrategyVersionRecord,
    TradeThesisRecord,
)
from app.schemas.core_trading import ConfirmBuyRequest
from app.services.daily_plan_service import DailyPlanService
from app.services.portfolio_service import PortfolioService
from tests.core_trading_helpers import thesis


@pytest.fixture(autouse=True)
def isolated_portfolio_tables(db, monkeypatch):
    db.execute(delete(PositionEventRecord))
    db.execute(delete(PositionRecord))
    db.execute(delete(TradeThesisRecord))
    db.execute(delete(StrategyVersionRecord))
    db.flush()
    monkeypatch.setattr(PortfolioService, "_strategy_quality_gates", lambda self: {})


def add_daily_bars(
    db,
    symbol: str,
    closes: list[float],
    *,
    lows: list[float] | None = None,
    start: date = date(2098, 1, 4),
):
    lows = lows or [min(close, 9.8) for close in closes]
    for index, close in enumerate(closes):
        db.add(
            DailyBarRecord(
                symbol=symbol,
                trade_date=start + timedelta(days=index),
                open=10,
                high=10.5,
                low=lows[index],
                close=close,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            )
        )


def add_strategy_version(db, item, *, backtest_json: dict):
    db.add(
        StrategyVersionRecord(
            strategy_key=item.strategy_key,
            version=item.strategy_version,
            name="测试策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json=backtest_json,
            source_note="test",
            effective_from=date(2098, 1, 1),
        )
    )


def test_confirm_buy_schema_enforces_single_stock_limit():
    with pytest.raises(ValidationError):
        ConfirmBuyRequest(price=10, quantity=100, position_pct=21, trade_date=date.today())


def test_confirm_buy_creates_official_position_and_enforces_t_plus_one(db):
    item = thesis("test-confirm-buy")
    item.max_holding_days = 5
    db.add(item)
    add_daily_bars(db, item.symbol, [10.1] * 5)
    db.flush()
    service = PortfolioService(db)
    result = service.confirm_buy(
        item.thesis_id,
        price=10,
        quantity=100,
        position_pct=10,
        trade_date=date(2098, 1, 3),
    )
    assert result["position_pct"] == 10
    assert result["stop_loss"] == 9.3
    assert result["max_holding_days"] == 5
    with pytest.raises(ValueError, match=r"T\+1"):
        service.adjust(result["position_id"], {"action": "TIME_EXIT", "reason": "test"}, date(2098, 1, 3))
    refreshed = service.refresh_actions(date(2098, 1, 8))[0]
    assert refreshed["latest_action"] == "TIME_EXIT"
    assert refreshed["exit_state"] == "TIME_EXIT_DUE"
    assert refreshed["holding_days"] == 5
    assert refreshed["days_to_time_exit"] == 0
    assert refreshed["holding_progress"] == 1
    assert refreshed["holding_window_plan"]["code"] == "REVIEW_AT_WINDOW_END"
    assert refreshed["holding_window_plan"]["source_code"] == "NO_TIME_EXIT_EVIDENCE"


def test_confirm_buy_allows_research_trial_after_user_real_trade_confirmation(db):
    item = thesis("test-confirm-buy-research-trial")
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "forward_validation_eligible": False,
    }
    db.add(item)
    db.flush()

    row = PortfolioService(db).confirm_buy(
        item.thesis_id,
        price=10,
        quantity=100,
        position_pct=5,
        trade_date=date(2098, 1, 3),
    )

    assert row["thesis_id"] == item.thesis_id
    assert row["position_pct"] == 5


def test_real_trade_gate_allows_user_confirmed_test_system_candidate():
    item = thesis("test-real-trade-gate-research-trial")
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "forward_validation_eligible": False,
    }

    gate = PortfolioService.real_trade_gate(item)

    assert gate["can_confirm_buy"] is True
    assert gate["reason_code"] == "USER_CONFIRMED_REAL_TRADE_ALLOWED"
    assert gate["gate_scope"] == "REAL_TRADE_CONFIRMATION_ONLY"
    assert gate["gate_role"] == "REAL_TRADE_RECORD_GATE"
    assert gate["selection_authority"] == "STRATEGY_COMBO"
    assert gate["candidate_selection_authority"] == "STRATEGY_COMBO"
    assert gate["record_authority"] == "USER_MANUAL_REAL_FILL"
    assert gate["affects_candidate_selection"] is False
    assert gate["selection_blocking"] is False
    assert gate["candidate_visibility_blocking"] is False
    assert gate["blocks_recommendation"] is False
    assert gate["blocks_candidate_selection"] is False
    assert gate["blocks_candidate_visibility"] is False
    assert gate["can_record_real_trade"] is True
    assert gate["manual_confirmation_blocking"] is False
    assert gate["real_trade_record_blocking"] is False
    assert gate["position_creation_blocking"] is False
    assert gate["candidate_scope"] == "TEST_SYSTEM_RESEARCH_CANDIDATE"


def test_confirm_buy_allows_formal_forward_ineligible_candidate_after_user_confirmation(db):
    item = thesis("test-confirm-buy-forward-ineligible")
    item.features_json = {
        "recommendation_tier": "PRODUCTION",
        "forward_validation_eligible": False,
    }
    db.add(item)
    db.flush()

    row = PortfolioService(db).confirm_buy(
        item.thesis_id,
        price=10,
        quantity=100,
        position_pct=5,
        trade_date=date(2098, 1, 3),
    )

    assert row["thesis_id"] == item.thesis_id


def test_position_actions_use_holding_window_gate_before_time_exit(db):
    item = thesis("test-holding-window-position")
    item.strategy_key = "HOLDING_WINDOW_POSITION"
    item.strategy_version = "holding-window-position-test"
    item.max_holding_days = 15
    item.features_json = {
        "holding_window_policy": {
            "pilot_exit_rules": [{"key": "cycle", "action": "PILOT_EXIT_RULE", "exit_rule": "loss_cut_10d"}],
            "disabled_exit_rules": [],
            "full_window_preferred": [],
        }
    }
    db.add(item)
    add_strategy_version(
        db,
        item,
        backtest_json={
            "holding_window_gate": {
                "code": "FULL_WINDOW_ACCEPTABLE",
                "message": "旧审计允许观察满窗",
                "production_ready": False,
            },
            "holding_window_decision": {
                "code": "PILOT_EARLY_EXIT",
                "sample_count": 49,
                "time_exit_sample_count": 43,
                "time_exit_win_rate": 55.8,
                "time_exit_average_return": 3.89,
                "reasons": ["HAS_PILOT_EXIT_RULE"],
            },
        },
    )
    add_daily_bars(db, item.symbol, [10.1] * 9 + [9.8], lows=[9.9] * 10)
    db.flush()
    service = PortfolioService(db)
    position = service.confirm_buy(
        item.thesis_id,
        price=10,
        quantity=100,
        position_pct=10,
        trade_date=date(2098, 1, 3),
    )

    before_rule = service.refresh_actions(date(2098, 1, 9))[0]
    refreshed = service.refresh_actions(date(2098, 1, 13))[0]

    assert position["holding_window_gate"]["code"] == "FULL_WINDOW_ACCEPTABLE"
    assert position["holding_window_decision"]["code"] == "PILOT_EARLY_EXIT"
    assert before_rule["holding_days"] == 6
    assert before_rule["latest_action"] == "HOLD"
    assert before_rule["holding_window_plan"]["code"] == "OBSERVE_PATH"
    assert refreshed["holding_days"] == 10
    assert refreshed["latest_action"] == "RISK_EXIT"
    assert refreshed["exit_state"] == "HOLDING_WINDOW_REVIEW"
    assert refreshed["days_to_time_exit"] == 5
    assert refreshed["holding_window_plan"]["code"] == "REVIEW_BEFORE_WINDOW_END"
    assert refreshed["holding_window_plan"]["source_code"] == "PILOT_EARLY_EXIT"
    assert refreshed["holding_window_plan"]["gate_code"] == "FULL_WINDOW_ACCEPTABLE"
    assert refreshed["holding_window_plan"]["decision_code"] == "PILOT_EARLY_EXIT"
    assert refreshed["holding_window_plan"]["triggered_policy"]["exit_rule"] == "loss_cut_10d"
    assert refreshed["holding_window_plan"]["trigger_evidence"]["return_pct"] == pytest.approx(-2.0)
    assert refreshed["holding_window_plan"]["trigger_evidence"]["as_of_date"] == "2098-01-13"
    assert "HAS_PILOT_EXIT_RULE" in refreshed["holding_window_plan"]["reasons"]


def test_position_full_window_policy_suppresses_generic_early_review(db):
    item = thesis("test-full-window-policy-position")
    item.strategy_key = "FULL_WINDOW_POLICY_POSITION"
    item.strategy_version = "full-window-policy-test"
    item.max_holding_days = 10
    item.features_json = {
        "holding_window_policy": {
            "pilot_exit_rules": [],
            "disabled_exit_rules": [],
            "full_window_preferred": [{"key": "growth", "action": "FULL_WINDOW_PREFERRED"}],
        }
    }
    db.add(item)
    add_strategy_version(
        db,
        item,
        backtest_json={
            "holding_window_decision": {
                "code": "PILOT_EARLY_EXIT",
                "reasons": ["HAS_PILOT_EXIT_RULE"],
            },
        },
    )
    add_daily_bars(db, item.symbol, [9.8] * 6, lows=[9.7] * 6)
    db.flush()

    service = PortfolioService(db)
    service.confirm_buy(item.thesis_id, price=10, quantity=100, position_pct=10, trade_date=date(2098, 1, 3))
    refreshed = service.refresh_actions(date(2098, 1, 9))[0]

    assert refreshed["holding_days"] == 6
    assert refreshed["latest_action"] == "HOLD"
    assert refreshed["holding_window_plan"]["code"] == "FULL_WINDOW_ACCEPTABLE"
    assert refreshed["holding_window_plan"]["policy_counts"]["full_window_preferred"] == 1


def test_position_loss_break_recent_low_policy_requires_actual_break(db):
    item = thesis("test-loss-break-low-policy-position")
    item.strategy_key = "LOSS_BREAK_LOW_POLICY"
    item.strategy_version = "loss-break-low-policy-test"
    item.max_holding_days = 15
    item.features_json = {
        "holding_window_policy": {
            "pilot_exit_rules": [{"key": "loss3", "action": "PILOT_EXIT_RULE", "exit_rule": "loss3_break_5d_low"}],
            "disabled_exit_rules": [],
            "full_window_preferred": [],
        }
    }
    db.add(item)
    add_strategy_version(
        db,
        item,
        backtest_json={
            "holding_window_decision": {
                "code": "PILOT_EARLY_EXIT",
                "reasons": ["HAS_PILOT_EXIT_RULE"],
            },
        },
    )
    closes = [10.1, 10.0, 9.9, 9.8, 9.7, 9.6, 9.35]
    add_daily_bars(db, item.symbol, closes, lows=[9.7, 9.6, 9.5, 9.45, 9.4, 9.4, 9.35])
    db.flush()

    service = PortfolioService(db)
    service.confirm_buy(item.thesis_id, price=10, quantity=100, position_pct=10, trade_date=date(2098, 1, 3))
    not_broken = service.refresh_actions(date(2098, 1, 9))[0]
    broken = service.refresh_actions(date(2098, 1, 10))[0]

    assert not_broken["holding_days"] == 6
    assert not_broken["latest_action"] == "HOLD"
    assert not_broken["holding_window_plan"]["code"] == "OBSERVE_PATH"
    assert not_broken["holding_window_plan"]["triggered_policy"] is None
    assert broken["holding_days"] == 7
    assert broken["latest_action"] == "RISK_EXIT"
    assert broken["holding_window_plan"]["triggered_policy"]["exit_rule"] == "loss3_break_5d_low"
    evidence = broken["holding_window_plan"]["trigger_evidence"]
    assert evidence["exit_rule"] == "loss3_break_5d_low"
    assert evidence["current_price"] == 9.35
    assert evidence["average_cost"] == 10.0
    assert evidence["return_pct"] == pytest.approx(-6.5)
    assert evidence["recent_low"] == 9.4
    assert evidence["as_of_date"] == "2098-01-10"
    assert len(evidence["recent_low_dates"]) == 5


def test_daily_plan_thesis_row_exposes_holding_window_gate(db):
    item = thesis("test-thesis-row-holding-window")
    item.features_json = {
        "holding_window_gate": {
            "code": "EARLY_EXIT_PREFERRED",
            "message": "到期退出低于整体路径",
            "production_ready": False,
        },
        "holding_window_decision": {
            "code": "PILOT_EARLY_EXIT",
            "sample_count": 49,
            "time_exit_sample_count": 43,
        },
        "holding_window_thesis": {
            "code": "MANAGED_WINDOW_REQUIRED",
            "can_hold_full_window": False,
            "managed_average_holding_days": 13.8,
        },
        "holding_window_policy": {
            "matched": [{"key": "cycle", "action": "PILOT_EXIT_RULE"}],
            "pilot_exit_rules": [{"key": "cycle", "action": "PILOT_EXIT_RULE"}],
            "disabled_exit_rules": [{"key": "disabled", "action": "DISABLE_EXIT_RULE"}],
            "full_window_preferred": [],
        },
    }
    db.add(item)
    db.flush()

    row = DailyPlanService(db)._thesis_row(item)

    assert row["holding_window_gate"]["code"] == "EARLY_EXIT_PREFERRED"
    assert row["holding_window_decision"]["code"] == "PILOT_EARLY_EXIT"
    assert row["holding_window_thesis"]["code"] == "MANAGED_WINDOW_REQUIRED"
    assert row["holding_window_thesis"]["can_hold_full_window"] is False
    assert row["holding_window_policy"]["matched"][0]["key"] == "cycle"
    assert row["holding_window_policy_counts"] == {
        "pilot_exit_rules": 1,
        "disabled_exit_rules": 1,
        "full_window_preferred": 0,
    }
    assert row["real_trade_gate"]["can_confirm_buy"] is True
    assert row["real_trade_gate"]["reason_code"] == "USER_CONFIRMED_REAL_TRADE_ALLOWED"
    assert "features_json" not in row


def test_daily_plan_thesis_row_exposes_real_trade_gate_allowed_for_test_system(db):
    item = thesis("test-thesis-row-real-trade-gate")
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "forward_validation_eligible": False,
    }
    db.add(item)
    db.flush()

    row = DailyPlanService(db)._thesis_row(item)

    assert row["real_trade_gate"]["can_confirm_buy"] is True
    assert row["real_trade_gate"]["reason_code"] == "USER_CONFIRMED_REAL_TRADE_ALLOWED"
    assert row["real_trade_gate"]["gate_scope"] == "REAL_TRADE_CONFIRMATION_ONLY"
    assert row["real_trade_gate"]["gate_role"] == "REAL_TRADE_RECORD_GATE"
    assert row["real_trade_gate"]["selection_authority"] == "STRATEGY_COMBO"
    assert row["real_trade_gate"]["affects_candidate_selection"] is False
    assert row["real_trade_gate"]["selection_blocking"] is False
    assert row["real_trade_gate"]["candidate_visibility_blocking"] is False
    assert row["real_trade_gate"]["blocks_candidate_selection"] is False
    assert row["real_trade_gate"]["can_record_real_trade"] is True
    assert row["real_trade_gate"]["real_trade_record_blocking"] is False
    assert row["real_trade_gate"]["position_creation_blocking"] is False
    assert row["recommendation_tier"] == "RESEARCH_TRIAL"


def test_daily_plan_thesis_row_uses_legacy_holding_window_fallback(db):
    item = thesis("test-thesis-row-legacy-holding-window")
    item.features_json = {}
    db.add(item)
    db.flush()

    row = DailyPlanService(db)._thesis_row(item)

    assert row["holding_window_thesis"]["code"] == "WINDOW_EVIDENCE_PENDING"
    assert row["holding_window_thesis"]["can_hold_full_window"] is False
    assert row["holding_window_thesis"]["decision_code"] == "LEGACY_SIGNAL_WITHOUT_THESIS"
    assert "只能按止盈、止损、替换和路径复核管理" in row["holding_window_thesis"]["message"]


def test_daily_plan_thesis_row_falls_back_to_matching_strategy_version_thesis(db):
    db.add(
        StrategyVersionRecord(
            strategy_key="WINDOW_VERSIONED",
            version="2098.01",
            name="窗口版本",
            status="ACTIVE",
            parameters_json={},
            backtest_json={
                "holding_window_thesis": {
                    "code": "MANAGED_WINDOW_REQUIRED",
                    "can_hold_full_window": False,
                    "near_full_window_sample_ratio": 40,
                }
            },
            source_note="test",
            effective_from=date(2098, 1, 1),
        )
    )
    item = thesis("test-thesis-row-version-holding-window", strategy_key="WINDOW_VERSIONED")
    item.strategy_version = "2098.01"
    item.features_json = {}
    db.add(item)
    db.flush()

    row = DailyPlanService(db)._thesis_row(item)

    assert row["holding_window_thesis"]["code"] == "MANAGED_WINDOW_REQUIRED"
    assert row["holding_window_thesis"]["source"] == "strategy_version_fallback"
    assert row["holding_window_thesis"]["near_full_window_sample_ratio"] == 40


def test_confirm_buy_enforces_strategy_position_cap(db):
    item = thesis("test-confirm-buy-position-cap")
    item.features_json = {"risk_control": {"max_position_pct": 5.0, "position_mode": "PILOT"}}
    db.add(item)
    db.flush()

    service = PortfolioService(db)

    with pytest.raises(ValueError, match="试运行仓位"):
        service.confirm_buy(item.thesis_id, price=10, quantity=100, position_pct=6, trade_date=date(2098, 1, 3))


def test_position_row_exposes_holding_window_thesis_from_signal(db):
    item = thesis("position-holding-window-thesis", "009965")
    item.features_json = {
        "holding_window_thesis": {
            "code": "MANAGED_WINDOW_REQUIRED",
            "can_hold_full_window": False,
            "managed_average_holding_days": 11.5,
        },
        "holding_window_decision": {
            "code": "PILOT_EARLY_EXIT",
        },
    }
    db.add(item)
    db.flush()

    service = PortfolioService(db)
    row = service.confirm_buy(item.thesis_id, price=10, quantity=100, position_pct=5, trade_date=date(2098, 1, 3))

    assert row["holding_window_thesis"]["code"] == "MANAGED_WINDOW_REQUIRED"
    assert row["holding_window_thesis"]["can_hold_full_window"] is False
    assert row["holding_window_decision"]["code"] == "PILOT_EARLY_EXIT"


def test_position_row_exposes_strategy_quality_summary(db, monkeypatch):
    item = thesis("test-position-strategy-quality", "009923")
    item.strategy_key = "WEAK_SUPPORT_RECLAIM"
    item.strategy_family = "WEAK_SUPPORT_RECLAIM"
    item.route_regime = "WEAK"
    db.add(item)
    db.flush()

    monkeypatch.setattr(
        PortfolioService,
        "_strategy_quality_gates",
        lambda self: {
            "WEAK_SUPPORT_RECLAIM": {
                "managed_win_rate": 66,
                "managed_average_return": 4.5,
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
                "complementarity": {
                    "routes": [
                        {
                            "key": "WEAK",
                            "recent_gate": {
                                "status": "PASSED",
                                "managed_win_rate": 62,
                                "managed_average_return": 3.2,
                            },
                        }
                    ]
                },
            }
        },
    )

    row = PortfolioService(db).confirm_buy(
        item.thesis_id,
        price=10,
        quantity=100,
        position_pct=5,
        trade_date=date(2098, 1, 3),
    )

    assert row["strategy_key"] == "WEAK_SUPPORT_RECLAIM"
    assert row["route_regime"] == "WEAK"
    assert row["strategy_quality"]["managed_win_rate"] == 66
    assert row["strategy_quality"]["route_recent_gate"] == "PASSED"
    assert row["strategy_quality"]["route_recent_managed_average_return"] == 3.2


def test_confirm_buy_allows_paper_observation_after_user_real_trade_confirmation(db):
    item = thesis("test-paper-buy-block")
    item.origin = "PAPER_OBSERVATION"
    item.status = "PAPER_BLOCKED"
    db.add(item)
    db.flush()

    row = PortfolioService(db).confirm_buy(
        item.thesis_id,
        price=10,
        quantity=100,
        position_pct=1,
        trade_date=date(2098, 1, 3),
    )

    assert row["thesis_id"] == item.thesis_id


def test_sector_position_limit_is_hard_block(db):
    first = thesis("test-sector-first", "009902")
    second = thesis("test-sector-second", "009903")
    db.add_all([first, second])
    db.flush()
    service = PortfolioService(db)
    service.confirm_buy(first.thesis_id, price=10, quantity=100, position_pct=20, trade_date=date(2098, 1, 3))
    db.add(
        PositionRecord(
            position_id="test-existing-sector",
            thesis_id="test-existing-thesis",
            symbol="009904",
            sector="测试板块",
            status="OPEN",
            opened_on=date(2098, 1, 1),
            quantity=100,
            available_quantity=100,
            average_cost=10,
            position_pct=20,
            stop_loss=9,
            take_profit_1=11,
            latest_action="HOLD",
        )
    )
    db.commit()
    with pytest.raises(ValueError, match="单板块"):
        service.confirm_buy(second.thesis_id, price=10, quantity=100, position_pct=10, trade_date=date(2098, 1, 3))
