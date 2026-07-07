from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import delete

from app.db.models import PositionRecord, StrategyVersionRecord, TradeThesisRecord
from app.services.daily_plan_service import DailyPlanService
from tests.core_trading_helpers import thesis


@pytest.fixture(autouse=True)
def isolated_daily_plan_capacity_tables(db, monkeypatch):
    db.execute(delete(PositionRecord))
    db.execute(delete(TradeThesisRecord))
    db.execute(delete(StrategyVersionRecord))
    db.flush()
    monkeypatch.setattr(DailyPlanService, "_strategy_quality_gates", lambda self: {})


def weak_quality_gate() -> dict:
    return {
        "WEAK_SUPPORT_RECLAIM": {
            "shadow_gate": "PASSED",
            "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
        }
    }


def test_daily_plan_portfolio_capacity_blocks_new_recommendations_when_slots_full(db):
    held = thesis("capacity-held-thesis", "009910", "银行")
    db.add(held)
    for index in range(5):
        db.add(
            PositionRecord(
                position_id=f"capacity-open-{index}",
                thesis_id=f"capacity-held-{index}",
                symbol=f"10{index:04d}",
                name="既有持仓",
                sector="银行" if index < 2 else "其他板块",
                status="OPEN",
                opened_on=date(2098, 1, 1),
                quantity=100,
                available_quantity=100,
                average_cost=10,
                position_pct=10,
                stop_loss=9,
                take_profit_1=11,
                latest_action="HOLD",
            )
        )
    db.flush()
    service = DailyPlanService(db)
    symbol = SimpleNamespace(symbol="009911", name="新增候选", industry_board="科技成长")
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        90,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )

    selected, blocked, gate = service._select_with_portfolio_capacity([(90, symbol, signal, {})])

    assert selected == []
    assert blocked[0][0] == "持仓数量已达当日可新增上限"
    assert gate["remaining_slots"] == 0
    assert gate["open_positions"] == 5


def test_daily_plan_research_trial_limit_can_exceed_production_limit_without_changing_production(db):
    service = DailyPlanService(db)
    candidates = []
    for index in range(5):
        symbol = SimpleNamespace(symbol=f"00997{index}", name=f"研究候选{index}", industry_board=f"行业{index}")
        signal = service.engine._signal(
            "WEAK_SUPPORT_RECLAIM",
            90 - index,
            {
                "trade_date": date(2098, 1, 2).isoformat(),
                "close": 10,
                "support20": 9,
                "pullback_low": 9,
                "strategy_context": {"route_regime": "WEAK"},
            },
            service.engine.neutral_context("test"),
            ["test"],
            [],
            stop=9,
            days=20,
            status="WAITING",
        )
        candidates.append((90 - index, symbol, signal, {}, {}, "RESEARCH_TRIAL"))

    selected, blocked, gate = service._select_with_portfolio_capacity(candidates)

    assert len(selected) == 4
    assert len(blocked) == 1
    assert gate["daily_recommendation_limit"] == 4
    assert gate["production_recommendation_limit"] == 3
    assert gate["research_recommendation_limit"] == 4


def test_daily_plan_production_limit_remains_three_when_production_candidate_exists(db):
    service = DailyPlanService(db)
    candidates = []
    for index in range(5):
        symbol = SimpleNamespace(symbol=f"00998{index}", name=f"生产候选{index}", industry_board=f"行业{index}")
        signal = service.engine._signal(
            "WEAK_SUPPORT_RECLAIM",
            90 - index,
            {
                "trade_date": date(2098, 1, 2).isoformat(),
                "close": 10,
                "support20": 9,
                "pullback_low": 9,
                "strategy_context": {"route_regime": "WEAK"},
            },
            service.engine.neutral_context("test"),
            ["test"],
            [],
            stop=9,
            days=20,
            status="WAITING",
        )
        candidates.append((90 - index, symbol, signal, {}, {}, "PRODUCTION"))

    selected, blocked, gate = service._select_with_portfolio_capacity(candidates)

    assert len(selected) == 3
    assert len(blocked) == 2
    assert gate["daily_recommendation_limit"] == 3
    assert gate["production_recommendation_limit"] == 3
    assert gate["research_recommendation_limit"] == 4


def test_daily_plan_switch_candidates_compare_new_signal_with_current_holdings(db):
    held = thesis("switch-held-thesis", "009912", "银行")
    held.score = 86
    db.add(held)
    db.add(
        PositionRecord(
            position_id="switch-open",
            thesis_id=held.thesis_id,
            symbol=held.symbol,
            name="已有强势持仓",
            sector="银行",
            status="OPEN",
            opened_on=date(2098, 1, 1),
            quantity=100,
            available_quantity=100,
            average_cost=10,
            current_price=10.7,
            position_pct=10,
            stop_loss=9.6,
            take_profit_1=11,
            latest_action="HOLD",
        )
    )
    db.flush()
    service = DailyPlanService(db)
    symbol = SimpleNamespace(symbol="009913", name="新增一般候选", industry_board="科技成长")
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        88,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )

    _, _, gate = service._select_with_portfolio_capacity([(88, symbol, signal, {})])

    switch = gate["switch_candidates"][0]
    assert switch["verdict"] == "KEEP_CURRENT"
    assert switch["against_symbol"] == "009912"
    assert switch["against_hold_score"] > held.score
    assert "against_strategy_bonus" in switch
    assert switch["candidate_switch_score"] > switch["candidate_score"]
    assert "继续持有" in switch["reason"]


def test_daily_plan_switch_candidates_flag_manual_switch_when_new_signal_is_stronger(db):
    held = thesis("switch-weak-held-thesis", "009914", "银行")
    held.score = 62
    db.add(held)
    db.add(
        PositionRecord(
            position_id="switch-weak-open",
            thesis_id=held.thesis_id,
            symbol=held.symbol,
            name="弱势持仓",
            sector="银行",
            status="OPEN",
            opened_on=date(2098, 1, 1),
            quantity=100,
            available_quantity=100,
            average_cost=10,
            current_price=9.4,
            position_pct=10,
            stop_loss=9,
            take_profit_1=11,
            latest_action="STRUCTURE_EXIT",
        )
    )
    db.flush()
    service = DailyPlanService(db)
    symbol = SimpleNamespace(symbol="009915", name="新增强势候选", industry_board="科技成长")
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        82,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )

    _, _, gate = service._select_with_portfolio_capacity([(92, symbol, signal, {})])

    switch = gate["switch_candidates"][0]
    assert switch["verdict"] == "REVIEW_SWITCH"
    assert switch["against_action"] == "STRUCTURE_EXIT"
    assert switch["candidate_risk_reward"] > 1
    assert switch["advantage"] >= 8


def test_daily_plan_switch_candidates_watch_when_holding_not_exit_triggered(db):
    held = thesis("switch-watch-held-thesis", "009919", "银行")
    held.score = 76
    db.add(held)
    db.add(
        PositionRecord(
            position_id="switch-watch-open",
            thesis_id=held.thesis_id,
            symbol=held.symbol,
            name="仍可持有",
            sector="银行",
            status="OPEN",
            opened_on=date(2098, 1, 1),
            quantity=100,
            available_quantity=100,
            average_cost=10,
            current_price=10.1,
            position_pct=10,
            stop_loss=9,
            take_profit_1=12,
            latest_action="HOLD",
        )
    )
    db.flush()
    service = DailyPlanService(db)
    symbol = SimpleNamespace(symbol="009920", name="新增优势候选", industry_board="科技成长")
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        92,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )

    selected, _, gate = service._select_with_portfolio_capacity(
        [(84, symbol, signal, {})],
        strategy_gates=weak_quality_gate(),
    )
    actions = service._capital_actions_for_candidates(selected, gate)

    switch = gate["switch_candidates"][0]
    assert switch["verdict"] == "WATCH_SWITCH"
    assert switch["exit_triggered"] is False
    assert 8 <= switch["advantage"] < 18
    assert actions["009920"]["action"] == "WATCH_SWITCH"
    assert "替换观察" in actions["009920"]["message"]


def test_daily_plan_hold_score_includes_position_strategy_quality(db):
    weak_thesis = thesis("hold-quality-weak", "009921", "银行")
    weak_thesis.score = 76
    weak_thesis.strategy_key = "WEAK_SUPPORT_RECLAIM"
    weak_thesis.route_regime = "WEAK"
    strong_thesis = thesis("hold-quality-strong", "009922", "银行")
    strong_thesis.score = 76
    strong_thesis.strategy_key = "WEAK_SUPPORT_RECLAIM"
    strong_thesis.route_regime = "WEAK"
    db.add_all([weak_thesis, strong_thesis])
    weak_position = PositionRecord(
        position_id="hold-quality-weak-position",
        thesis_id=weak_thesis.thesis_id,
        symbol=weak_thesis.symbol,
        name="弱质量持仓",
        sector="银行",
        status="OPEN",
        opened_on=date(2098, 1, 1),
        quantity=100,
        available_quantity=100,
        average_cost=10,
        current_price=10.1,
        position_pct=10,
        stop_loss=9,
        take_profit_1=12,
        latest_action="HOLD",
    )
    strong_position = PositionRecord(
        position_id="hold-quality-strong-position",
        thesis_id=strong_thesis.thesis_id,
        symbol=strong_thesis.symbol,
        name="强质量持仓",
        sector="银行",
        status="OPEN",
        opened_on=date(2098, 1, 1),
        quantity=100,
        available_quantity=100,
        average_cost=10,
        current_price=10.1,
        position_pct=10,
        stop_loss=9,
        take_profit_1=12,
        latest_action="HOLD",
    )
    db.add_all([weak_position, strong_position])
    db.flush()
    service = DailyPlanService(db)
    weak_gate = {
        "WEAK_SUPPORT_RECLAIM": {
            "managed_win_rate": 42,
            "managed_average_return": -1,
            "complementarity": {
                "routes": [
                    {
                        "key": "WEAK",
                        "recent_gate": {
                            "status": "FAILED",
                            "managed_win_rate": 40,
                            "managed_average_return": -1,
                        },
                    }
                ]
            },
        }
    }
    strong_gate = {
        "WEAK_SUPPORT_RECLAIM": {
            "managed_win_rate": 68,
            "managed_average_return": 5,
            "complementarity": {
                "routes": [
                    {
                        "key": "WEAK",
                        "recent_gate": {
                            "status": "PASSED",
                            "managed_win_rate": 66,
                            "managed_average_return": 4,
                        },
                    }
                ]
            },
        }
    }

    weak_score = service._hold_score(weak_position, strategy_gates=weak_gate)
    strong_score = service._hold_score(strong_position, strategy_gates=strong_gate)

    assert weak_score["hold_strategy_bonus"] < 0
    assert strong_score["hold_strategy_bonus"] > 0
    assert strong_score["hold_score"] > weak_score["hold_score"]
    assert strong_score["hold_route_recent_gate"] == "PASSED"


def test_daily_plan_capital_action_marks_buy_candidate_without_positions(db):
    service = DailyPlanService(db)
    symbol = SimpleNamespace(symbol="009916", name="新增候选", industry_board="科技成长")
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        90,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    selected, _, gate = service._select_with_portfolio_capacity([(90, symbol, signal, {})])

    actions = service._capital_actions_for_candidates(selected, gate)

    assert actions["009916"]["action"] == "BUY_CANDIDATE"
    assert actions["009916"]["planned_position_pct"] > 0
    assert actions["009916"]["remaining_slots"] == 5


def test_daily_plan_capital_action_marks_manual_switch_for_stronger_candidate(db):
    held = thesis("capital-action-held-thesis", "009917", "银行")
    held.score = 62
    db.add(held)
    db.add(
        PositionRecord(
            position_id="capital-action-open",
            thesis_id=held.thesis_id,
            symbol=held.symbol,
            name="弱势持仓",
            sector="银行",
            status="OPEN",
            opened_on=date(2098, 1, 1),
            quantity=100,
            available_quantity=100,
            average_cost=10,
            current_price=9.4,
            position_pct=10,
            stop_loss=9,
            take_profit_1=11,
            latest_action="STRUCTURE_EXIT",
        )
    )
    db.flush()
    service = DailyPlanService(db)
    symbol = SimpleNamespace(symbol="009918", name="新增强势候选", industry_board="科技成长")
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        92,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    selected, _, gate = service._select_with_portfolio_capacity([(92, symbol, signal, {})])

    actions = service._capital_actions_for_candidates(selected, gate)

    assert actions["009918"]["action"] == "REVIEW_SWITCH"
    assert actions["009918"]["switch_candidate"]["against_symbol"] == "009917"
    assert "人工评估换仓" in actions["009918"]["message"]


def test_daily_plan_switch_score_penalizes_low_quality_strategy(db):
    service = DailyPlanService(db)
    signal = service.engine._signal(
        "BREAKOUT_IGNITION",
        92,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "resistance60": 9,
            "strategy_context": {"route_regime": "EXPANSION"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9.5,
        days=10,
        status="WAITING",
    )

    weak = service._candidate_switch_score(
        92,
        signal,
        {
            "shadow_gate": "PASSED",
            "walk_forward_status": "WALK_FORWARD_QUALITY_FAILED",
            "win_rate_20d": 32.0,
            "average_return_20d": -1.6,
            "metric_source": "HISTORICAL_REPLAY",
        },
    )
    strong = service._candidate_switch_score(
        92,
        signal,
        {
            "shadow_gate": "PASSED",
            "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
            "win_rate_20d": 65.0,
            "average_return_20d": 4.8,
            "metric_source": "HISTORICAL_REPLAY",
        },
    )

    assert weak["quality_bonus"] < 0
    assert strong["quality_bonus"] > weak["quality_bonus"]
    assert strong["switch_score"] > weak["switch_score"]
    assert weak["strategy_metric_source"] == "HISTORICAL_REPLAY"


def test_daily_plan_switch_score_prefers_managed_path_over_20d_window(db):
    service = DailyPlanService(db)
    signal = service.engine._signal(
        "BREAKOUT_IGNITION",
        92,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "resistance60": 9,
            "strategy_context": {"route_regime": "EXPANSION"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9.5,
        days=10,
        status="WAITING",
    )

    pretty_20d_weak_path = service._candidate_switch_score(
        92,
        signal,
        {
            "shadow_gate": "PASSED",
            "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
            "win_rate_20d": 90.0,
            "average_return_20d": 9.0,
            "managed_win_rate": 35.0,
            "managed_average_return": -2.0,
            "metric_source": "HISTORICAL_REPLAY",
        },
    )
    weak_20d_strong_path = service._candidate_switch_score(
        92,
        signal,
        {
            "shadow_gate": "PASSED",
            "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
            "win_rate_20d": 35.0,
            "average_return_20d": -2.0,
            "managed_win_rate": 80.0,
            "managed_average_return": 6.0,
            "metric_source": "HISTORICAL_REPLAY",
        },
    )

    assert weak_20d_strong_path["quality_bonus"] > pretty_20d_weak_path["quality_bonus"]
    assert weak_20d_strong_path["switch_score"] > pretty_20d_weak_path["switch_score"]


def test_daily_plan_switch_score_uses_holding_window_thesis_distribution(db):
    service = DailyPlanService(db)
    signal = service.engine._signal(
        "BREAKOUT_IGNITION",
        80,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "resistance60": 9,
            "strategy_context": {"route_regime": "EXPANSION"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )

    managed_window = service._candidate_switch_score(
        80,
        signal,
        {
            "managed_win_rate": 75,
            "managed_average_return": 6,
            "holding_window_thesis": {
                "code": "MANAGED_WINDOW_REQUIRED",
                "can_hold_full_window": False,
                "near_full_window_sample_ratio": 20,
            },
        },
    )
    full_window = service._candidate_switch_score(
        80,
        signal,
        {
            "managed_win_rate": 75,
            "managed_average_return": 6,
            "holding_window_thesis": {
                "code": "FULL_20D_HOLD_CANDIDATE",
                "can_hold_full_window": True,
                "near_full_window_sample_ratio": 80,
            },
        },
    )

    assert full_window["quality_bonus"] > managed_window["quality_bonus"]
    assert full_window["holding_window_thesis"]["can_hold_full_window"] is True


def test_daily_plan_ranking_score_prefers_recent_route_stability(db):
    service = DailyPlanService(db)
    signal = service.engine._signal(
        "TREND_PULLBACK",
        86,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "resistance60": 9,
            "strategy_context": {"route_regime": "HOT"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    signal.features["strategy_context"]["route_regime"] = "HOT"
    stable = service._candidate_ranking_score(
        signal,
        0,
        {
            "shadow_gate": "PASSED",
            "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
            "managed_win_rate": 68,
            "managed_average_return": 7,
            "complementarity": {
                "routes": [
                    {
                        "key": "HOT",
                        "recent_gate": {
                            "status": "PASSED",
                            "managed_win_rate": 78,
                            "managed_average_return": 7,
                        },
                    }
                ]
            },
        },
    )
    stale = service._candidate_ranking_score(
        signal,
        0,
        {
            "shadow_gate": "PASSED",
            "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
            "managed_win_rate": 68,
            "managed_average_return": 7,
            "complementarity": {
                "routes": [
                    {
                        "key": "HOT",
                        "recent_gate": {
                            "status": "FAILED",
                            "managed_win_rate": 40,
                            "managed_average_return": -1,
                        },
                    }
                ]
            },
        },
    )

    assert stable["route_recent_gate"] == "PASSED"
    assert stable["route_stability_bonus"] > 0
    assert stale["route_stability_bonus"] < 0
    assert stable["score"] > stale["score"]
