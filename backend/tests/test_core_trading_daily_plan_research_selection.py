import json
from collections import Counter
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest
from sqlalchemy import select

from app.db.models import DailyPlanRunRecord, TradeThesisRecord
from app.scripts.backfill_research_data import (
    compact_daily_plan_research_downshift_preview,
    daily_plan_research_preview_audit_artifact,
)
from app.services.daily_plan_service import DailyPlanService
from tests.core_trading_helpers import thesis


def test_daily_plan_get_keeps_research_trial_visible_when_intraday_price_missed(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 4)
    run = DailyPlanRunRecord(
        run_id="research-trial-missed-visible-run",
        trade_date=signal_date,
        status="COMPLETED",
        completed_steps_json=["STRATEGY_SCAN"],
        summary_json={
            "signal_date": signal_date.isoformat(),
            "scan": {
                "selected": 1,
                "research_recommendations": 1,
                "research_sleeve_counts": {"SECTOR_ROUTE": 1},
            },
        },
    )
    item = thesis("research-trial-missed-thesis", "009947", sector="矿物制品")
    item.signal_date = signal_date
    item.origin = "DAILY_PLAN"
    item.strategy_key = "SECTOR_ROUTE_RESEARCH"
    item.strategy_family = "SECTOR_ROUTE_RESEARCH"
    item.status = "MISSED"
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "SECTOR_ROUTE",
        "forward_validation_eligible": False,
        "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
        "forward_validation_note": "研究级多策略候选未通过正式生产门禁，不计入正式前向门禁。",
    }
    db.add_all([run, item])
    db.flush()

    plan = service.get(signal_date)

    assert [row["symbol"] for row in plan["recommendations"]] == ["009947"]
    assert plan["recommendations"][0]["status"] == "MISSED"
    assert plan["recommendations"][0]["recommendation_tier"] == "RESEARCH_TRIAL"
    assert plan["inactive_recommendations"] == []


def test_daily_plan_research_fallback_prefers_actionable_same_sleeve_candidate(db):
    service = DailyPlanService(db)
    context = replace(service.engine.neutral_context("test"), route_regime="WEAK")
    missed_symbol = SimpleNamespace(symbol="009948", name="已错过轮动", industry_board="矿物制品")
    waiting_symbol = SimpleNamespace(symbol="009949", name="等待轮动", industry_board="矿物制品")
    missed_signal = service.engine._signal(
        "SECTOR_ROUTE_RESEARCH",
        90,
        {"trade_date": "2098-03-04", "close": 10, "research_sleeve": "SECTOR_ROUTE"},
        context,
        ["missed"],
        [],
        stop=8.5,
        days=12,
        status="WAITING",
    )
    waiting_signal = service.engine._signal(
        "SECTOR_ROUTE_RESEARCH",
        78,
        {"trade_date": "2098-03-04", "close": 10, "research_sleeve": "SECTOR_ROUTE"},
        context,
        ["waiting"],
        [],
        stop=8.5,
        days=12,
        status="WAITING",
    )

    rows = DailyPlanService._diversified_research_fallback_rows(
        [
            {
                "score": 90,
                "symbol": missed_symbol,
                "signal": missed_signal,
                "gate": {},
                "research_sleeve": "SECTOR_ROUTE",
            },
            {
                "score": 78,
                "symbol": waiting_symbol,
                "signal": waiting_signal,
                "gate": {},
                "research_sleeve": "SECTOR_ROUTE",
            },
        ],
        limit=1,
        actionability={
            ("009948", "SECTOR_ROUTE_RESEARCH"): {"status": "MISSED", "score_penalty": 25.0},
            ("009949", "SECTOR_ROUTE_RESEARCH"): {"status": "NO_SNAPSHOT", "score_penalty": 0.0},
        },
    )

    assert [row["symbol"].symbol for row in rows] == ["009949"]


def test_daily_plan_research_fallback_keeps_missed_sector_route_when_quota_open(db):
    service = DailyPlanService(db)
    context = replace(service.engine.neutral_context("test"), route_regime="WEAK")

    def make_row(symbol: str, sleeve: str, score: float) -> dict:
        signal = service.engine._signal(
            "SECTOR_ROUTE_RESEARCH" if sleeve == "SECTOR_ROUTE" else "DEFENSIVE_REPLACEMENT",
            score,
            {"trade_date": "2098-03-04", "close": 10, "research_sleeve": sleeve},
            context,
            [symbol],
            [],
            stop=9.2,
            days=20 if sleeve == "SECTOR_ROUTE" else 10,
            status="WAITING",
        )
        return {
            "score": score,
            "symbol": SimpleNamespace(symbol=symbol, name=symbol, industry_board=f"行业{symbol}"),
            "signal": signal,
            "gate": {},
            "research_sleeve": sleeve,
        }

    rows = DailyPlanService._diversified_research_fallback_rows(
        [
            make_row("009955", "DEFENSIVE_REPLACEMENT", 95),
            make_row("009956", "DEFENSIVE_REPLACEMENT", 94),
            make_row("009957", "SECTOR_ROUTE", 93),
            make_row("009958", "SECTOR_ROUTE", 92),
        ],
        limit=4,
        actionability={
            ("009955", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
            ("009956", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
            ("009957", "SECTOR_ROUTE_RESEARCH"): {"status": "MISSED", "score_penalty": 25.0},
            ("009958", "SECTOR_ROUTE_RESEARCH"): {"status": "MISSED", "score_penalty": 25.0},
        },
    )

    assert [row["symbol"].symbol for row in rows] == ["009955", "009956", "009957", "009958"]
    assert [row["research_sleeve"] for row in rows].count("SECTOR_ROUTE") == 2


def test_sector_route_research_fallback_uses_stop8_time_exit_20d_policy(db):
    service = DailyPlanService(db)
    context = replace(
        service.engine.neutral_context("test"),
        route_regime="WEAK",
        sector_group="先进制造",
        rps_fast=80.0,
        rps_slow=75.0,
        lowvol_rank=0.55,
        sector_strength=0.72,
        market_breadth_60=0.32,
    )
    symbol = SimpleNamespace(symbol="009950", name="先进制造候选", industry_board="工业机械")

    rows = service._sector_route_research_fallback_rows(
        symbol,
        close=10.0,
        high=10.4,
        low=9.8,
        context=context,
        signal_date=date(2098, 3, 4),
        route_regime="WEAK",
    )

    assert len(rows) == 1
    signal = rows[0]["signal"]
    features = signal.features
    gate = rows[0]["gate"]
    assert signal.stop_loss == pytest.approx(9.2)
    assert signal.max_holding_days == 20
    assert features["sector_route_exit_rule"] == "cat_stop_8_time_exit_20d"
    assert features["sector_route_capacity_exit_variant"] == "cat_stop_8_time_exit_20d"
    assert features["research_exit_policy"]["policy_key"] == "sector_stop8_time_exit_20d"
    assert features["research_exit_policy"]["disable_take_profit"] is True
    assert features["research_exit_policy"]["worst_window_return"] == pytest.approx(-8.19)
    assert gate["managed_average_return"] == pytest.approx(7.84)
    assert gate["managed_worst_return"] == pytest.approx(-8.19)
    assert gate["research_exit_policy"]["sector_capacity_exit_variant"] == "cat_stop_8_time_exit_20d"
    assert rows[0]["ranking_score"] == pytest.approx(87.16)
    assert rows[0]["sector_route_research_downshift_score"] == pytest.approx(87.16)
    assert rows[0]["score_bucket"] == "score_ge85"
    assert rows[0]["gate"]["sector_route_research_downshift_candidate"] is True
    assert rows[0]["research_sleeve"] == "SECTOR_ROUTE"


def test_sector_route_research_downshift_gate_removes_high_score_fallback_risk_slice(db):
    service = DailyPlanService(db)
    context = replace(service.engine.neutral_context("test"), route_regime="WEAK")

    def make_row(
        symbol: str,
        *,
        score: float,
        sector_group: str,
        fallback: bool = True,
        sleeve: str = "SECTOR_ROUTE",
    ) -> dict:
        strategy_key = "SECTOR_ROUTE_RESEARCH" if sleeve == "SECTOR_ROUTE" else "DEFENSIVE_REPLACEMENT"
        signal = service.engine._signal(
            strategy_key,
            score,
            {
                "trade_date": "2098-03-04",
                "close": 10,
                "research_sleeve": sleeve,
                "fallback_research_signal": fallback,
                "sector_route_research_fallback": fallback,
                "sector_group": sector_group,
            },
            context,
            [symbol],
            [],
            stop=8.5,
            days=10,
            status="WAITING",
        )
        return {
            "score": score,
            "ranking_score": score,
            "symbol": SimpleNamespace(symbol=symbol, name=symbol, industry_board=sector_group),
            "signal": signal,
            "gate": {},
            "research_sleeve": sleeve,
            "sector_group": sector_group,
            "fallback_research_signal": fallback,
        }

    rows = DailyPlanService._apply_sector_route_research_downshift_gate(
        [
            make_row("009950", score=96.0, sector_group="先进制造"),
            make_row("009951", score=95.0, sector_group="周期资源"),
            make_row("009952", score=84.9, sector_group="先进制造"),
            make_row("009953", score=96.0, sector_group="先进制造", fallback=False),
            make_row("009954", score=96.0, sector_group="公用运输"),
            make_row("009955", score=96.0, sector_group="先进制造", sleeve="DEFENSIVE_REPLACEMENT"),
        ]
    )

    assert [row["symbol"].symbol for row in rows] == ["009952", "009953", "009954", "009955"]


def test_daily_plan_research_fallback_downshifts_sector_route_risk_slice_to_cash_slot(db):
    service = DailyPlanService(db)
    context = replace(service.engine.neutral_context("test"), route_regime="WEAK")

    def make_row(symbol: str, sleeve: str, score: float, sector_group: str, fallback: bool = False) -> dict:
        strategy_key = "SECTOR_ROUTE_RESEARCH" if sleeve == "SECTOR_ROUTE" else "DEFENSIVE_REPLACEMENT"
        signal = service.engine._signal(
            strategy_key,
            score,
            {
                "trade_date": "2098-03-04",
                "close": 10,
                "research_sleeve": sleeve,
                "fallback_research_signal": fallback,
                "sector_route_research_fallback": fallback,
                "sector_group": sector_group,
            },
            context,
            [symbol],
            [],
            stop=8.5,
            days=10,
            status="WAITING",
        )
        return {
            "score": score,
            "ranking_score": score,
            "symbol": SimpleNamespace(symbol=symbol, name=symbol, industry_board=sector_group),
            "signal": signal,
            "gate": {},
            "research_sleeve": sleeve,
            "sector_group": sector_group,
            "fallback_research_signal": fallback,
        }

    selected = DailyPlanService._diversified_research_fallback_rows(
        [
            make_row("009956", "DEFENSIVE_REPLACEMENT", 90.0, "公用运输"),
            make_row("009957", "DEFENSIVE_REPLACEMENT", 89.0, "公用运输"),
            make_row("009958", "SECTOR_ROUTE", 96.0, "先进制造", fallback=True),
            make_row("009959", "SECTOR_ROUTE", 95.0, "周期资源", fallback=True),
        ],
        limit=4,
        actionability={
            ("009956", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
            ("009957", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
            ("009958", "SECTOR_ROUTE_RESEARCH"): {"status": "WAITING", "score_penalty": 0.0},
            ("009959", "SECTOR_ROUTE_RESEARCH"): {"status": "WAITING", "score_penalty": 0.0},
        },
    )

    assert [row["symbol"].symbol for row in selected] == ["009956", "009957"]
    assert all(row["research_sleeve"] != "SECTOR_ROUTE" for row in selected)
    assert DailyPlanService.RESEARCH_TRIAL_RECOMMENDATION_LIMIT - len(selected) == 2


def test_execution_actionability_summary_flags_triggerable_unconfirmed(db):
    signal = SimpleNamespace(strategy_key="DEFENSIVE_REPLACEMENT")
    row = {
        "symbol": SimpleNamespace(symbol="009955", name="触发待确认"),
        "signal": signal,
        "research_sleeve": "DEFENSIVE_REPLACEMENT",
    }

    summary = DailyPlanService._research_selection_execution_actionability_summary(
        rows=[row],
        selected_rows=[row],
        actionability={
            ("009955", "DEFENSIVE_REPLACEMENT"): {
                "status": "TRIGGERABLE",
                "latest_price": 10.0,
                "entry_low": 9.8,
                "entry_high": 10.2,
            }
        },
        trade_date=date(2098, 3, 5),
    )

    assert summary["selected_status_counts"] == {"TRIGGERABLE": 1}
    assert summary["selected_triggerable_unconfirmed_count"] == 1
    assert summary["selected_triggerable_unconfirmed_symbols"][0]["symbol"] == "009955"
    assert summary["manual_confirmation_required"] is True
    assert "真实持仓必须由用户填写实际成交" in summary["manual_confirmation_note"]


def test_daily_plan_research_selection_downshift_preview_reports_cash_slots(db, monkeypatch):
    service = DailyPlanService(db)
    context = replace(service.engine.neutral_context("test"), route_regime="WEAK")

    def make_row(symbol: str, sleeve: str, score: float, sector_group: str, fallback: bool = False) -> dict:
        strategy_key = "SECTOR_ROUTE_RESEARCH" if sleeve == "SECTOR_ROUTE" else "DEFENSIVE_REPLACEMENT"
        signal = service.engine._signal(
            strategy_key,
            score,
            {
                "trade_date": "2098-03-04",
                "close": 10,
                "research_sleeve": sleeve,
                "fallback_research_signal": fallback,
                "sector_route_research_fallback": fallback,
                "sector_group": sector_group,
            },
            context,
            [symbol],
            [],
            stop=8.5,
            days=10,
            status="WAITING",
        )
        return {
            "score": score,
            "ranking_score": score,
            "symbol": SimpleNamespace(symbol=symbol, name=symbol, industry_board=sector_group),
            "signal": signal,
            "gate": {},
            "research_sleeve": sleeve,
            "sector_group": sector_group,
            "fallback_research_signal": fallback,
        }

    monkeypatch.setattr(
        service,
        "_daily_plan_research_fallback_candidate_rows",
        lambda **_: {
            "rows": [
                make_row("009956", "DEFENSIVE_REPLACEMENT", 90.0, "公用运输"),
                make_row("009957", "DEFENSIVE_REPLACEMENT", 89.0, "公用运输"),
                make_row("009958", "SECTOR_ROUTE", 96.0, "先进制造", fallback=True),
                make_row("009959", "SECTOR_ROUTE", 95.0, "周期资源", fallback=True),
            ],
            "route_regime": "WEAK",
            "market_regime": "REPAIR",
            "source_eligible": 4,
            "scanned_symbols": 4,
        },
    )
    monkeypatch.setattr(
        service,
        "_allocation_stability_sector_path_diagnostics",
        lambda **_: {
            "source": "TEST_SECTOR_PATH_DIAGNOSTIC",
            "exit_rule": "sector_reclaim_then_trail_8_15",
            "preview_only": True,
            "rows": [
                {
                    "group": "overlay_downshifted",
                    "symbol": "009958",
                    "managed_return": -4.0,
                    "mae_pct": -6.0,
                }
            ],
            "summary": {
                "overlay_downshifted": {
                    "count": 1,
                    "return_count": 1,
                    "win_rate_pct": 0.0,
                    "average_return_pct": -4.0,
                    "worst_return_pct": -4.0,
                    "average_mae_pct": -6.0,
                    "worst_mae_pct": -6.0,
                }
            },
        },
    )
    monkeypatch.setattr(
        service,
        "_fallback_intraday_actionability",
        lambda _trade_date, _rows: {
            ("009956", "DEFENSIVE_REPLACEMENT"): {
                "status": "MISSED",
                "score_penalty": 25.0,
                "latest_price": 12.0,
                "entry_low": 9.85,
                "entry_high": 10.1,
            },
            ("009957", "DEFENSIVE_REPLACEMENT"): {
                "status": "WAITING",
                "score_penalty": 0.0,
                "latest_price": 9.8,
                "entry_low": 9.85,
                "entry_high": 10.1,
            },
            ("009958", "SECTOR_ROUTE_RESEARCH"): {
                "status": "WAITING",
                "score_penalty": 0.0,
                "latest_price": 9.8,
                "entry_low": 9.85,
                "entry_high": 10.1,
            },
            ("009959", "SECTOR_ROUTE_RESEARCH"): {"status": "NO_SNAPSHOT", "score_penalty": 0.0},
        },
    )

    preview = service.research_selection_downshift_preview(signal_date=date(2098, 3, 4), trade_date=date(2098, 3, 5))

    assert preview["raw_fallback_candidates"] == 4
    assert preview["downshifted_candidates"] == 2
    assert preview["selected_stock_slots"] == 2
    assert preview["cash_reserve_slots"] == 2
    assert preview["selected_sleeve_counts"] == {"DEFENSIVE_REPLACEMENT": 2}
    assert preview["after_downshift_sleeve_counts"] == {"DEFENSIVE_REPLACEMENT": 2}
    assert [item["symbol"] for item in preview["downshifted_symbols"]] == ["009958", "009959"]
    assert preview["forward_validation"]["source"] == "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY"
    assert preview["execution_actionability"]["status"] == "CHECKED"
    assert preview["execution_actionability"]["raw_status_counts"] == {
        "MISSED": 1,
        "NO_SNAPSHOT": 1,
        "WAITING": 2,
    }
    assert preview["execution_actionability"]["selected_status_counts"] == {"MISSED": 1, "WAITING": 1}
    assert preview["execution_actionability"]["selected_triggerable_unconfirmed_count"] == 0
    assert preview["execution_actionability"]["manual_confirmation_required"] is False
    assert preview["execution_actionability"]["selected_missed_symbols"][0]["symbol"] == "009956"
    assert preview["execution_actionability"]["snapshot_diagnostics"]["status"] == "DB_ONLY_GAP"
    assert preview["execution_actionability"]["snapshot_diagnostics"]["reason"] == "TRADE_DATE_NOT_TODAY"
    assert preview["execution_actionability"]["snapshot_diagnostics"]["selected_missing_snapshot_count"] == 2
    assert preview["execution_actionability"]["snapshot_diagnostics"]["fetch_attempted"] is False
    stability = preview["allocation_stability_preview"]
    assert stability["preview_only"] is True
    assert stability["safe_to_trade"] is False
    assert stability["forward_validation_eligible"] is False
    assert stability["selected_stock_slots"] == 4
    assert stability["cash_reserve_slots"] == 0
    assert stability["selected_sleeve_counts"] == {"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2}
    assert [item["symbol"] for item in stability["selected_symbols"]] == [
        "009958",
        "009959",
        "009956",
        "009957",
    ]
    assert stability["production_delta"]["requires_production_gate_change"] is True
    assert stability["production_delta"]["overlay_symbols_downshifted_by_production"] == ["009958", "009959"]
    assert stability["production_delta"]["sector_path_diagnostics"]["summary"]["overlay_downshifted"][
        "average_return_pct"
    ] == -4.0
    launch = preview["research_launch_candidate"]
    assert launch["status"] == "PAPER_LAUNCH_CANDIDATE"
    assert launch["launch_scope"] == "RESEARCH_PAPER_ONLY"
    assert launch["safe_to_trade"] is False
    assert launch["forward_validation_eligible"] is False
    assert launch["creates_trade_thesis"] is False
    assert launch["places_order"] is False
    assert launch["paper_review_plan"]["status"] == "SCHEDULED"
    assert launch["paper_review_plan"]["signal_date"] == "2098-03-04"
    assert launch["paper_review_plan"]["trade_date"] == "2098-03-05"
    assert launch["paper_review_plan"]["horizon_days"] == 20
    assert launch["paper_review_plan"]["expected_review_date"] == "2098-03-24"
    assert launch["paper_review_plan"]["counts_as_formal_forward"] is False
    assert [item["symbol"] for item in launch["selected_symbols"]] == [
        "009958",
        "009959",
        "009956",
        "009957",
    ]


def test_daily_plan_research_selection_maturity_gate_blocks_failed_sleeves(db, monkeypatch):
    service = DailyPlanService(db)
    context = replace(service.engine.neutral_context("test"), route_regime="WEAK")

    def make_row(symbol: str, sleeve: str, score: float, sector_group: str, fallback: bool = False) -> dict:
        strategy_key = "SECTOR_ROUTE_RESEARCH" if sleeve == "SECTOR_ROUTE" else "DEFENSIVE_REPLACEMENT"
        signal = service.engine._signal(
            strategy_key,
            score,
            {
                "trade_date": "2098-03-04",
                "close": 10,
                "research_sleeve": sleeve,
                "fallback_research_signal": fallback,
                "sector_route_research_fallback": fallback,
                "sector_group": sector_group,
            },
            context,
            [symbol],
            [],
            stop=8.5,
            days=10,
            status="WAITING",
        )
        return {
            "score": score,
            "ranking_score": score,
            "symbol": SimpleNamespace(symbol=symbol, name=symbol, industry_board=sector_group),
            "signal": signal,
            "gate": {},
            "research_sleeve": sleeve,
            "sector_group": sector_group,
            "fallback_research_signal": fallback,
        }

    monkeypatch.setattr(
        service,
        "_daily_plan_research_fallback_candidate_rows",
        lambda **_: {
            "rows": [
                make_row("009960", "DEFENSIVE_REPLACEMENT", 90.0, "公用运输"),
                make_row("009961", "DEFENSIVE_REPLACEMENT", 89.0, "公用运输"),
                make_row("009962", "SECTOR_ROUTE", 80.0, "先进制造", fallback=True),
                make_row("009963", "SECTOR_ROUTE", 79.0, "周期资源", fallback=True),
            ],
            "route_regime": "WEAK",
            "market_regime": "REPAIR",
            "source_eligible": 4,
            "scanned_symbols": 4,
        },
    )
    monkeypatch.setattr(
        service,
        "_research_selection_maturity_gate",
        lambda **_: {
            "status": "BLOCKING_RESEARCH_SLEEVES",
            "source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
            "start": "2097-12-10",
            "end": "2098-03-02",
            "min_mature_samples": 5,
            "blocked_sleeves": ["DEFENSIVE_REPLACEMENT", "SECTOR_ROUTE"],
            "effective_sleeve_limits": {
                "DEFENSIVE_REPLACEMENT": 0,
                "SECTOR_ROUTE": 0,
                "WEAK_REPAIR": 0,
            },
            "sleeves": [
                {
                    "research_sleeve": "DEFENSIVE_REPLACEMENT",
                    "decision_status": "REWORK_REQUIRED",
                    "managed_sample_count": 32,
                    "managed_win_rate": 15.625,
                    "managed_average_return": -3.95,
                    "managed_worst_return": -8.0,
                    "blockers": ["WIN_RATE_TOO_LOW", "RETURN_TOO_LOW"],
                    "blocked": True,
                },
                {
                    "research_sleeve": "SECTOR_ROUTE",
                    "decision_status": "REWORK_REQUIRED",
                    "managed_sample_count": 20,
                    "managed_win_rate": 25.0,
                    "managed_average_return": -3.65,
                    "managed_worst_return": -15.01,
                    "blockers": ["WIN_RATE_TOO_LOW", "RETURN_TOO_LOW"],
                    "blocked": True,
                },
            ],
        },
    )
    monkeypatch.setattr(
        service,
        "_fallback_intraday_actionability",
        lambda _trade_date, _rows: {},
    )

    preview = service.research_selection_downshift_preview(signal_date=date(2098, 3, 4), trade_date=date(2098, 3, 5))

    assert preview["research_maturity_gate"]["status"] == "BLOCKING_RESEARCH_SLEEVES"
    assert preview["research_maturity_gate"]["blocked_sleeves"] == ["DEFENSIVE_REPLACEMENT", "SECTOR_ROUTE"]
    assert preview["after_downshift_sleeve_counts"] == {"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2}
    assert preview["after_maturity_gate_sleeve_counts"] == {}
    assert preview["selected_stock_slots"] == 0
    assert preview["cash_reserve_slots"] == 4
    assert preview["selected_sleeve_counts"] == {}
    assert preview["selected_symbols"] == []


def test_daily_plan_research_selection_preview_exposes_replacement_trial_candidate(db, monkeypatch, tmp_path):
    service = DailyPlanService(db)
    candidate_key = "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos"
    slot_review_path = tmp_path / "trend_capped_slot_left_tail_recent_review_20260629.json"
    slot_review_path.write_text(
        json.dumps(
            {
                "decision": "ALLOW_2_SLOT_RESEARCH_TRIAL_WITH_LEFT_TAIL_MONITOR",
                "candidate_key": candidate_key,
                "sample_count": 16,
                "signal_date_count": 10,
                "slot_reviews": [
                    {
                        "slots": 1,
                        "gate": "CANDIDATE_WITH_LEFT_TAIL_REVIEW",
                        "selected_sample_count": 10,
                        "trend_slot_fill_ratio": 1.0,
                        "active_metrics": {
                            "managed_win_rate": 70.0,
                            "managed_average_return": 9.1,
                            "managed_worst_return": -9.23,
                            "worst_mae": -12.48,
                        },
                        "review_flags": ["MAE_NEAR_REVIEW_FLOOR"],
                        "blockers": [],
                    },
                    {
                        "slots": 2,
                        "gate": "CANDIDATE_WITH_LEFT_TAIL_REVIEW",
                        "selected_sample_count": 14,
                        "trend_slot_fill_ratio": 0.7,
                        "active_metrics": {
                            "managed_win_rate": 71.43,
                            "managed_average_return": 9.1,
                            "managed_worst_return": -10.1,
                            "worst_mae": -12.48,
                        },
                        "review_flags": ["LEFT_TAIL_NEAR_MINUS_10", "MAE_NEAR_REVIEW_FLOOR"],
                        "blockers": [],
                    },
                    {
                        "slots": 4,
                        "gate": "REVIEW_REQUIRED",
                        "blockers": [
                            "TREND_SLOT_FILL_RATIO_BELOW_60PCT",
                            "FULL_4_SLOT_RESTORE_NOT_SUPPORTED",
                        ],
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        service,
        "_daily_plan_research_fallback_candidate_rows",
        lambda **_: {
            "rows": [],
            "route_regime": "WEAK",
            "market_regime": "REPAIR",
            "source_eligible": 0,
            "scanned_symbols": 0,
        },
    )
    monkeypatch.setattr(
        service,
        "_research_selection_maturity_gate",
        lambda **_: {
            "status": "BLOCKING_RESEARCH_SLEEVES",
            "source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
            "start": "2097-12-10",
            "end": "2098-03-02",
            "min_mature_samples": 5,
            "blocked_sleeves": ["DEFENSIVE_REPLACEMENT", "SECTOR_ROUTE"],
            "effective_sleeve_limits": {
                "DEFENSIVE_REPLACEMENT": 0,
                "SECTOR_ROUTE": 0,
                "WEAK_REPAIR": 0,
            },
            "sleeves": [],
        },
    )
    monkeypatch.setattr(
        service,
        "_fallback_intraday_actionability",
        lambda _trade_date, _rows: {},
    )
    monkeypatch.setattr(
        DailyPlanService,
        "REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATH",
        slot_review_path,
    )
    monkeypatch.setattr(
        DailyPlanService,
        "REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATHS",
        (slot_review_path,),
    )
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "TREND_PULLBACK": {
                "trial_candidates": [
                    {
                        "candidate_key": candidate_key,
                        "candidate_type": "CAPITAL_RANKING",
                        "label": "TREND 研究槽",
                        "evidence_role": "FORWARD_TRIAL",
                        "gate_tier": "FORWARD_TRIAL_CANDIDATE",
                        "next_action": "RUN_SHADOW_OR_PAPER_FORWARD_VALIDATION",
                        "base_rank_mode": "trend_breadth_guard_price_position_smooth_momentum",
                        "sample_count": 143,
                        "selected_sample_count": 20,
                        "managed_win_rate": 70.0,
                        "managed_average_return": 13.44,
                        "win_rate_20d": 70.0,
                        "average_return_20d": 17.51,
                    }
                ]
            }
        },
    )

    preview = service.research_selection_downshift_preview(signal_date=date(2098, 3, 4), trade_date=date(2098, 3, 5))

    replacement = preview["replacement_research_trial_candidate"]
    assert replacement["status"] == "RESEARCH_TRIAL_SLOT_CANDIDATE"
    assert replacement["launch_scope"] == "RESEARCH_PAPER_ONLY"
    assert replacement["source"] == "STRATEGY_TRIAL_CANDIDATE_GATE"
    assert replacement["strategy_key"] == "TREND_PULLBACK"
    assert replacement["candidate_key"] == candidate_key
    assert replacement["recommended_research_slots"] == 2
    assert replacement["max_research_slots"] == 2
    assert replacement["slot_review"]["source"] == "TREND_CAPPED_SLOT_LEFT_TAIL_RECENT_REVIEW"
    assert replacement["slot_review"]["selected_slot_review"]["slots"] == 2
    assert replacement["slot_review"]["selected_slot_review"]["gate"] == "CANDIDATE_WITH_LEFT_TAIL_REVIEW"
    assert replacement["paper_review_plan"]["slot_policy"]["recommended_research_slots"] == 2
    assert replacement["paper_review_plan"]["slot_policy"]["selected_slot_gate"] == "CANDIDATE_WITH_LEFT_TAIL_REVIEW"
    assert replacement["full_slot_restore_supported"] is False
    assert replacement["requires_left_tail_review"] is True
    assert replacement["safe_to_trade"] is False
    assert replacement["forward_validation_eligible"] is False
    assert replacement["creates_trade_thesis"] is False
    assert replacement["places_order"] is False
    assert replacement["paper_review_plan"]["status"] == "SCHEDULED"
    assert replacement["paper_review_plan"]["counts_as_formal_forward"] is False
    assert "FULL_4_SLOT_RESTORE_NOT_SUPPORTED_WITHOUT_LIVE_OR_WIDER_COMBO_EVIDENCE" in replacement["blockers"]


def test_daily_plan_research_selection_preview_lists_trend_and_repair_candidates(db, monkeypatch, tmp_path):
    service = DailyPlanService(db)
    trend_key = "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos"
    repair_key = "repair_strong_lowvol_split_reclaim_v1"
    trend_review_path = tmp_path / "trend_review.json"
    repair_review_path = tmp_path / "repair_review.json"
    trend_review_path.write_text(
        json.dumps(
            {
                "artifact": "TREND_CAPPED_SLOT_LEFT_TAIL_RECENT_REVIEW",
                "decision": "KEEP_TREND_CAPPED_2SLOT_RESEARCH_PAPER_ONLY_UNDER_LEFT_TAIL_MONITOR",
                "candidate_key": trend_key,
                "sample_count": 16,
                "signal_date_count": 10,
                "slot_reviews": [
                    {
                        "slots": 2,
                        "gate": "CANDIDATE_WITH_LEFT_TAIL_REVIEW",
                        "selected_sample_count": 14,
                        "trend_slot_fill_ratio": 0.7,
                        "active_metrics": {
                            "managed_win_rate": 71.43,
                            "managed_average_return": 9.1,
                            "managed_worst_return": -10.1,
                            "worst_mae": -12.48,
                        },
                    },
                    {
                        "slots": 4,
                        "blockers": ["FULL_4_SLOT_RESTORE_NOT_SUPPORTED_WITHOUT_LIVE_OR_WIDER_COMBO_EVIDENCE"],
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    repair_review_path.write_text(
        json.dumps(
            {
                "artifact": "REPAIR_SPLIT_CAPPED_2SLOT_RESEARCH_REVIEW_PACKAGE",
                "decision": "KEEP_REPAIR_SPLIT_CAPPED_2SLOT_RESEARCH_PAPER_ONLY_WITH_SCOPE_MONITOR",
                "candidate_key": repair_key,
                "candidate_sample_count": 11,
                "signal_date_count": 3,
                "selected_slot_review": {
                    "slots": 2,
                    "restore_gate": "REPAIR_SPLIT_RESEARCH_TRIAL_CANDIDATE_WITH_LEFT_TAIL_REVIEW",
                    "selected_sample_count": 6,
                    "repair_slot_fill_ratio": 1.0,
                    "active_metrics": {
                        "managed_win_rate": 83.33,
                        "managed_average_return": 9.33,
                        "managed_worst_return": -7.0,
                        "worst_mae": -7.73,
                    },
                    "blockers": [],
                },
                "slot_policy": {
                    "recommended_research_slots": 2,
                    "max_research_slots": 2,
                    "requires_left_tail_review": False,
                    "full_slot_restore_supported": False,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        service,
        "_daily_plan_research_fallback_candidate_rows",
        lambda **_: {
            "rows": [],
            "route_regime": "WEAK",
            "market_regime": "REPAIR",
            "source_eligible": 0,
            "scanned_symbols": 0,
        },
    )
    monkeypatch.setattr(
        service,
        "_research_selection_maturity_gate",
        lambda **_: {
            "status": "BLOCKING_RESEARCH_SLEEVES",
            "blocked_sleeves": ["DEFENSIVE_REPLACEMENT", "SECTOR_ROUTE"],
            "effective_sleeve_limits": {"DEFENSIVE_REPLACEMENT": 0, "SECTOR_ROUTE": 0, "WEAK_REPAIR": 0},
            "sleeves": [],
        },
    )
    monkeypatch.setattr(service, "_fallback_intraday_actionability", lambda _trade_date, _rows: {})
    monkeypatch.setattr(DailyPlanService, "REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATH", trend_review_path)
    monkeypatch.setattr(
        DailyPlanService,
        "REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATHS",
        (trend_review_path, repair_review_path),
    )
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "TREND_PULLBACK": {
                "trial_candidates": [
                    {
                        "candidate_key": trend_key,
                        "candidate_type": "CAPITAL_RANKING",
                        "label": "TREND 研究槽",
                        "evidence_role": "FORWARD_TRIAL",
                        "managed_win_rate": 70.0,
                        "managed_average_return": 13.44,
                        "selected_sample_count": 20,
                    }
                ]
            },
            "REPAIR_STRONG_LOWVOL_RECLAIM": {
                "trial_candidates": [
                    {
                        "candidate_key": repair_key,
                        "candidate_type": "COMPLEMENTARY_REPAIR_SPLIT_GUARDED_RESEARCH",
                        "label": "REPAIR split 研究槽",
                        "evidence_role": "EXPAND_SAMPLE",
                        "managed_win_rate": 90.91,
                        "managed_average_return": 9.87,
                        "selected_sample_count": 11,
                    }
                ]
            },
        },
    )

    preview = service.research_selection_downshift_preview(signal_date=date(2098, 3, 4), trade_date=date(2098, 3, 5))

    candidates = preview["replacement_research_trial_candidates"]
    assert preview["replacement_research_trial_candidate"]["candidate_key"] == trend_key
    assert [item["candidate_key"] for item in candidates] == [trend_key, repair_key]
    repair = candidates[1]
    assert repair["slot_review"]["source"] == "REPAIR_SPLIT_CAPPED_2SLOT_RESEARCH_REVIEW_PACKAGE"
    assert repair["slot_review"]["selected_slot_review"]["slots"] == 2
    assert repair["slot_review"]["selected_slot_review"]["repair_slot_fill_ratio"] == 1.0
    assert repair["recommended_research_slots"] == 2
    assert repair["full_slot_restore_supported"] is False
    assert repair["safe_to_trade"] is False
    assert repair["forward_validation_eligible"] is False
    assert repair["paper_review_plan"]["counts_as_formal_forward"] is False


def test_daily_plan_research_selection_preview_lists_guarded_repair_combo_candidate(db, monkeypatch, tmp_path):
    service = DailyPlanService(db)
    trend_key = "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos"
    repair_key = "repair_combo_guard_cyclical_transport_composite_v1"
    trend_review_path = tmp_path / "trend_review.json"
    guarded_comparison_path = tmp_path / "guarded_comparison.json"
    trend_review_path.write_text(
        json.dumps(
            {
                "artifact": "TREND_CAPPED_SLOT_LEFT_TAIL_RECENT_REVIEW",
                "decision": "KEEP_TREND_CAPPED_2SLOT_RESEARCH_PAPER_ONLY_UNDER_LEFT_TAIL_MONITOR",
                "candidate_key": trend_key,
                "sample_count": 16,
                "signal_date_count": 10,
                "slot_reviews": [
                    {
                        "slots": 2,
                        "gate": "CANDIDATE_WITH_LEFT_TAIL_REVIEW",
                        "selected_sample_count": 14,
                        "trend_slot_fill_ratio": 0.7,
                        "active_metrics": {
                            "managed_win_rate": 71.43,
                            "managed_average_return": 9.1,
                            "managed_worst_return": -10.1,
                            "worst_mae": -12.48,
                        },
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    guarded_comparison_path.write_text(
        json.dumps(
            {
                "artifact": "DAILY_PLAN_RESEARCH_SURFACE_GUARDED_CANDIDATE_COMPARISON",
                "decision": (
                    "DAILY_PLAN_RESEARCH_SURFACE_CAN_SHOW_TREND_PRIMARY_AND_REPAIR_GUARDED_COMPLEMENT_PAPER_ONLY"
                ),
                "boundaries": {
                    "safe_to_trade": False,
                    "forward_validation_eligible": False,
                    "creates_trade_thesis": False,
                    "creates_position": False,
                    "places_order": False,
                    "production_gate_overridden": False,
                    "full_slot_restore_supported": False,
                },
                "comparison": {
                    "repair_guarded_complement": {
                        "candidate_key": repair_key,
                        "strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
                        "candidate_type": "REPAIR_CAPPED_COMPLEMENT_GUARD",
                        "recommended_research_slots": 2,
                        "max_research_slots": 2,
                        "active_metrics": {
                            "sample_count": 15,
                            "win_rate": 80.0,
                            "average_return": 9.105,
                            "worst_return": -7.0,
                            "worst_mae": -11.04,
                            "signal_date_count": 10,
                            "symbol_count": 13,
                        },
                        "gate": {"status": "PASS", "blockers": []},
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        service,
        "_daily_plan_research_fallback_candidate_rows",
        lambda **_: {
            "rows": [],
            "route_regime": "WEAK",
            "market_regime": "REPAIR",
            "source_eligible": 0,
            "scanned_symbols": 0,
        },
    )
    monkeypatch.setattr(
        service,
        "_research_selection_maturity_gate",
        lambda **_: {
            "status": "BLOCKING_RESEARCH_SLEEVES",
            "blocked_sleeves": ["DEFENSIVE_REPLACEMENT", "SECTOR_ROUTE"],
            "effective_sleeve_limits": {"DEFENSIVE_REPLACEMENT": 0, "SECTOR_ROUTE": 0, "WEAK_REPAIR": 0},
            "sleeves": [],
        },
    )
    monkeypatch.setattr(service, "_fallback_intraday_actionability", lambda _trade_date, _rows: {})
    monkeypatch.setattr(DailyPlanService, "REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATH", trend_review_path)
    monkeypatch.setattr(
        DailyPlanService,
        "REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATHS",
        (trend_review_path, guarded_comparison_path),
    )
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "TREND_PULLBACK": {
                "trial_candidates": [
                    {
                        "candidate_key": trend_key,
                        "candidate_type": "CAPITAL_RANKING",
                        "label": "TREND 研究槽",
                        "evidence_role": "FORWARD_TRIAL",
                        "managed_win_rate": 70.0,
                        "managed_average_return": 13.44,
                        "selected_sample_count": 20,
                    }
                ]
            },
            "REPAIR_STRONG_LOWVOL_RECLAIM": {
                "trial_candidates": [
                    {
                        "candidate_key": repair_key,
                        "candidate_type": "REPAIR_CAPPED_COMPLEMENT_GUARD",
                        "label": "REPAIR 组合级左尾 guard 研究候选",
                        "evidence_role": "EXPAND_SAMPLE",
                        "managed_win_rate": 80.0,
                        "managed_average_return": 9.105,
                        "selected_sample_count": 15,
                    }
                ]
            },
        },
    )

    preview = service.research_selection_downshift_preview(signal_date=date(2098, 3, 4), trade_date=date(2098, 3, 5))

    candidates = preview["replacement_research_trial_candidates"]
    assert [item["candidate_key"] for item in candidates] == [trend_key, repair_key]
    repair = candidates[1]
    assert repair["slot_review"]["source"] == "DAILY_PLAN_RESEARCH_SURFACE_GUARDED_CANDIDATE_COMPARISON"
    assert repair["slot_review"]["selected_slot_review"]["gate"] == "PASS"
    assert repair["slot_review"]["selected_slot_review"]["selected_sample_count"] == 15
    assert repair["slot_review"]["selected_slot_review"]["managed_win_rate"] == 80.0
    assert repair["slot_review"]["selected_slot_review"]["worst_mae"] == -11.04
    assert repair["recommended_research_slots"] == 2
    assert repair["requires_left_tail_review"] is False
    assert repair["safe_to_trade"] is False
    assert repair["forward_validation_eligible"] is False
    assert repair["creates_trade_thesis"] is False
    assert repair["places_order"] is False
    assert repair["paper_review_plan"]["counts_as_formal_forward"] is False
    assert "FULL_4_SLOT_RESTORE_NOT_SUPPORTED_WITHOUT_LIVE_OR_WIDER_COMBO_EVIDENCE" in repair["blockers"]


def test_daily_plan_research_selection_preview_exposes_simulated_weak_repair_combo_candidate(
    db, monkeypatch, tmp_path
):
    service = DailyPlanService(db)
    combo_audit = tmp_path / "simulated_combo_slot_impact_validation_20260629.json"
    combo_audit.write_text(
        json.dumps(
            {
                "artifact": "SIMULATED_COMBO_SLOT_IMPACT_VALIDATION_20260629",
                "combo_variants_ranked": [
                    {
                        "name": "weak_repair_filtered_score_max3",
                        "slots": 3,
                        "decision": "SIM_TEST_CANDIDATE",
                        "blockers": [],
                        "trade_metrics": {
                            "samples": 89,
                            "win_rate_20d": 67.4157,
                            "avg_return_20d": 7.4577,
                            "worst_return_20d": -15.2138,
                            "worst_mae_pct": -18.0325,
                        },
                        "slot_summary": {
                            "signal_dates": 45,
                            "years": 8,
                            "avg_slot_fill_rate_pct": 65.9259,
                            "cash_adjusted_date_win_rate": 68.8889,
                            "cash_adjusted_avg_date_return": 4.9165,
                            "cash_adjusted_worst_date_return": -5.0713,
                        },
                    },
                    {
                        "name": "weak_repair_filtered_unlimited_all_signals",
                        "slots": None,
                        "decision": "BORDERLINE_SIM_TEST",
                        "trade_metrics": {
                            "samples": 117,
                            "win_rate_20d": 67.5214,
                            "avg_return_20d": 7.2897,
                            "worst_return_20d": -15.2138,
                            "worst_mae_pct": -18.0325,
                        },
                        "slot_summary": {
                            "signal_dates": 45,
                            "cash_adjusted_worst_date_return": -15.2138,
                        },
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(DailyPlanService, "SIMULATED_COMBO_SLOT_VALIDATION_PATH", combo_audit)
    monkeypatch.setattr(
        DailyPlanService,
        "REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATHS",
        (combo_audit,),
    )
    monkeypatch.setattr(
        service,
        "_daily_plan_research_fallback_candidate_rows",
        lambda **_: {
            "rows": [],
            "route_regime": "WEAK",
            "market_regime": "REPAIR",
            "source_eligible": 0,
            "scanned_symbols": 0,
        },
    )
    monkeypatch.setattr(
        service,
        "_research_selection_maturity_gate",
        lambda **_: {
            "status": "BLOCKING_RESEARCH_SLEEVES",
            "blocked_sleeves": ["DEFENSIVE_REPLACEMENT", "SECTOR_ROUTE"],
            "effective_sleeve_limits": {"DEFENSIVE_REPLACEMENT": 0, "SECTOR_ROUTE": 0, "WEAK_REPAIR": 0},
            "sleeves": [],
        },
    )
    monkeypatch.setattr(service, "_fallback_intraday_actionability", lambda _trade_date, _rows: {})
    monkeypatch.setattr(service, "_strategy_quality_gates", dict)

    preview = service.research_selection_downshift_preview(signal_date=date(2098, 3, 4), trade_date=date(2098, 3, 5))

    combo = preview["replacement_research_trial_candidate"]
    assert combo["status"] == "RESEARCH_TRIAL_SLOT_CANDIDATE"
    assert combo["strategy_key"] == "COMBO_WEAK_REPAIR_FILTERED"
    assert combo["candidate_key"] == "weak_repair_filtered_combo_v1"
    assert combo["candidate_type"] == "SIMULATED_WEAK_REPAIR_FILTERED_COMBO"
    assert combo["recommended_research_slots"] == 3
    assert combo["max_research_slots"] == 10
    assert combo["slot_review"]["source"] == "SIMULATED_COMBO_SLOT_IMPACT_VALIDATION_20260629"
    assert combo["slot_review"]["selected_slot_review"]["gate"] == "SIM_TEST_CANDIDATE"
    assert combo["slot_review"]["selected_slot_review"]["selected_sample_count"] == 89
    assert combo["slot_review"]["selected_slot_review"]["signal_date_count"] == 45
    assert combo["slot_review"]["selected_slot_review"]["unlimited_all_signals_trade_count"] == 117
    assert combo["slot_review"]["selected_slot_review"]["unlimited_all_signals_signal_dates"] == 45
    assert combo["paper_review_plan"]["slot_policy"]["selected_slot_gate"] == "SIM_TEST_CANDIDATE"
    assert combo["safe_to_trade"] is False
    assert combo["forward_validation_eligible"] is False
    assert combo["creates_trade_thesis"] is False
    assert combo["creates_position"] is False
    assert combo["places_order"] is False
    assert combo["paper_review_plan"]["counts_as_formal_forward"] is False
    assert "PAPER_COMBO_REVIEW_REQUIRED" in combo["blockers"]


def test_daily_plan_research_selection_preview_prioritizes_trend_ex_cyclical_combo_package(
    db, monkeypatch, tmp_path
):
    service = DailyPlanService(db)
    primary_path = tmp_path / "trend_ex_cyclical_selected_audit_20260629.json"
    backup_path = tmp_path / "trend_ex_cyclical_concentration_mitigation_20260629.json"
    primary_path.write_text(
        json.dumps(
            {
                "artifact": "TREND_EX_CYCLICAL_SELECTED_AUDIT",
                "decision": "PRIMARY_150_90_PASSES_NUMERIC_GATES_BUT_CONCENTRATION_REVIEW_REQUIRED",
                "primary_config": {"slots": 3, "base_cap": 3, "trend_cap": 2, "mode": "score"},
                "primary_filter": {
                    "min_rps_fast": 78,
                    "min_sector_strength": 0.35,
                    "max_price_position_60": 0.88,
                    "min_smooth_momentum_25d_r2": 0.25,
                },
                "metrics": {
                    "slots": 3,
                    "selected_trades": 150,
                    "signal_dates": 90,
                    "years": 8,
                    "date_win_rate_pct": 64.4444,
                    "average_date_return_pct": 3.9056,
                    "worst_date_return_pct": -5.8701,
                    "trade_win_rate_pct": 61.3333,
                    "average_trade_return_pct": 7.0302,
                    "worst_trade_return_pct": -17.6103,
                    "worst_mae_pct": -21.7522,
                    "selected_by_sleeve": {
                        "TREND_DEEP_GAP": 24,
                        "WEAK_FILTERED": 47,
                        "REPAIR_FILTERED": 51,
                        "TREND_DEEP_MAIN": 15,
                        "TREND_DEEP_EXTRA": 13,
                    },
                },
                "concentration": {
                    "flags": ["MAX_YEAR_SHARE_GE_45", "MANY_DATES_WITH_TWO_TREND"],
                    "unique_symbols": 143,
                    "repeated_symbol_count": 6,
                    "max_symbol_repeat": 3,
                    "max_year_share_pct": 48.6667,
                    "max_quarter_share_pct": 22.0,
                    "max_month_share_pct": 10.6667,
                    "dates_with_two_trend_count": 13,
                    "top_quarters": [{"key": "2025Q3", "count": 33}],
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    backup_path.write_text(
        json.dumps(
            {
                "artifact": "TREND_EX_CYCLICAL_CONCENTRATION_MITIGATION",
                "decision": "TARGET_FOUND_BUT_CONCENTRATION_REMAINS_BLOCKER",
                "search_space": {
                    "by_slots": {
                        "4": {
                            "best": {
                                "filter": {
                                    "min_rps_fast": 85,
                                    "min_sector_strength": 0.42,
                                    "max_price_position_60": 0.88,
                                    "min_smooth_momentum_25d_r2": 0.4,
                                },
                                "config": {"slots": 4, "base_cap": 4, "trend_cap": 2, "mode": "score"},
                                "metrics": {
                                    "slots": 4,
                                    "selected_trades": 157,
                                    "signal_dates": 90,
                                    "years": 8,
                                    "date_win_rate_pct": 63.3333,
                                    "average_date_return_pct": 3.1973,
                                    "worst_date_return_pct": -4.4026,
                                    "trade_win_rate_pct": 64.3312,
                                    "average_trade_return_pct": 7.3314,
                                    "worst_trade_return_pct": -17.6103,
                                    "worst_mae_pct": -21.7522,
                                    "selected_by_sleeve": {
                                        "TREND_DEEP_GAP": 24,
                                        "WEAK_FILTERED": 53,
                                        "REPAIR_FILTERED": 60,
                                        "TREND_DEEP_MAIN": 15,
                                        "TREND_DEEP_EXTRA": 5,
                                    },
                                },
                                "concentration": {
                                    "flags": ["MAX_YEAR_SHARE_GE_45"],
                                    "unique_symbols": 152,
                                    "repeated_symbol_count": 4,
                                    "max_symbol_repeat": 3,
                                    "max_year_share_pct": 45.2229,
                                    "max_quarter_share_pct": 15.9236,
                                    "max_month_share_pct": 10.1911,
                                    "dates_with_two_trend_count": 5,
                                    "top_quarters": [{"key": "2025Q3", "count": 25}],
                                },
                            }
                        }
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(DailyPlanService, "TREND_EX_CYCLICAL_SELECTED_AUDIT_PATH", primary_path)
    monkeypatch.setattr(DailyPlanService, "TREND_EX_CYCLICAL_CONCENTRATION_MITIGATION_PATH", backup_path)
    monkeypatch.setattr(
        DailyPlanService,
        "REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATHS",
        (primary_path, backup_path),
    )
    monkeypatch.setattr(
        service,
        "_daily_plan_research_fallback_candidate_rows",
        lambda **_: {
            "rows": [],
            "route_regime": "WEAK",
            "market_regime": "REPAIR",
            "source_eligible": 0,
            "scanned_symbols": 0,
        },
    )
    monkeypatch.setattr(
        service,
        "_research_selection_maturity_gate",
        lambda **_: {
            "status": "BLOCKING_RESEARCH_SLEEVES",
            "blocked_sleeves": ["DEFENSIVE_REPLACEMENT", "SECTOR_ROUTE"],
            "effective_sleeve_limits": {"DEFENSIVE_REPLACEMENT": 0, "SECTOR_ROUTE": 0, "WEAK_REPAIR": 0},
            "sleeves": [],
        },
    )
    monkeypatch.setattr(service, "_fallback_intraday_actionability", lambda _trade_date, _rows: {})
    monkeypatch.setattr(service, "_strategy_quality_gates", dict)

    preview = service.research_selection_downshift_preview(signal_date=date(2098, 3, 4), trade_date=date(2098, 3, 5))

    candidates = preview["replacement_research_trial_candidates"]
    assert [item["candidate_key"] for item in candidates[:2]] == [
        "trend_ex_cyclical_combo_primary_150_90_v1",
        "trend_ex_cyclical_combo_mitigation_157_90_v1",
    ]
    primary = preview["replacement_research_trial_candidate"]
    assert primary["strategy_key"] == "COMBO_TREND_EX_CYCLICAL_RESEARCH"
    assert primary["launch_scope"] == "RESEARCH_PAPER_ONLY"
    assert primary["recommended_research_slots"] == 3
    assert primary["max_research_slots"] == 3
    assert primary["metrics"]["selected_sample_count"] == 150
    assert primary["metrics"]["signal_date_count"] == 90
    assert primary["metrics"]["average_date_return"] == 3.9056
    assert primary["slot_review"]["selected_slot_review"]["gate"] == "PRIMARY_NUMERIC_PASS_CONCENTRATION_REVIEW"
    assert primary["concentration_warning"]["max_year_share_pct"] == 48.6667
    assert "CONCENTRATION_REVIEW_REQUIRED" in primary["blockers"]
    assert "downgrade_if_max_year_share_stays_ge_45pct_without_new_diversifying_evidence" in primary[
        "failure_conditions"
    ]
    assert primary["safe_to_trade"] is False
    assert primary["forward_validation_eligible"] is False
    assert primary["creates_trade_thesis"] is False
    assert primary["creates_position"] is False
    assert primary["places_order"] is False
    assert primary["paper_review_plan"]["counts_as_formal_forward"] is False
    backup = candidates[1]
    assert backup["recommended_research_slots"] == 4
    assert backup["metrics"]["selected_sample_count"] == 157
    assert backup["slot_review"]["selected_slot_review"]["gate"] == "BACKUP_CONCENTRATION_MITIGATION_REVIEW"
    assert backup["concentration_warning"]["dates_with_two_trend_count"] == 5


def test_compact_daily_plan_research_downshift_preview_keeps_slot_and_source_summary():
    result = {
        "status": "COMPLETED",
        "signal_date": "2098-03-04",
        "trade_date": "2098-03-05",
        "route_regime": "WEAK",
        "market_regime": "REPAIR",
        "source_eligible": 120,
        "scanned_symbols": 20,
        "raw_fallback_candidates": 4,
        "downshifted_candidates": 2,
        "after_maturity_gate_candidates": 2,
        "selected_stock_slots": 2,
        "cash_reserve_slots": 2,
        "target_slots": 4,
        "raw_sleeve_counts": {"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2},
        "after_downshift_sleeve_counts": {"DEFENSIVE_REPLACEMENT": 2},
        "after_maturity_gate_sleeve_counts": {"DEFENSIVE_REPLACEMENT": 2},
        "selected_sleeve_counts": {"DEFENSIVE_REPLACEMENT": 2},
        "research_maturity_gate": {
            "status": "BLOCKING_RESEARCH_SLEEVES",
            "source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
            "start": "2097-12-10",
            "end": "2098-03-02",
            "min_mature_samples": 5,
            "blocked_sleeves": ["SECTOR_ROUTE"],
            "effective_sleeve_limits": {"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 0, "WEAK_REPAIR": 0},
            "sleeves": [
                {
                    "research_sleeve": "SECTOR_ROUTE",
                    "decision_status": "REWORK_REQUIRED",
                    "managed_sample_count": 20,
                    "managed_win_rate": 25.0,
                    "managed_average_return": -3.65,
                    "managed_worst_return": -15.01,
                    "blockers": ["WIN_RATE_TOO_LOW"],
                    "blocked": True,
                }
            ],
        },
        "execution_actionability": {
            "status": "CHECKED",
            "trade_date": "2098-03-05",
            "raw_status_counts": {"MISSED": 1, "TRIGGERABLE": 1, "WAITING": 2},
            "selected_status_counts": {"MISSED": 1, "TRIGGERABLE": 1},
            "selected_missed_count": 1,
            "selected_no_snapshot_count": 0,
            "selected_triggerable_unconfirmed_count": 1,
            "selected_score_penalty_total": 25.0,
            "selected_missed_symbols": [{"symbol": "009956"}],
            "selected_no_snapshot_symbols": [],
            "selected_triggerable_unconfirmed_symbols": [{"symbol": "009957"}],
            "manual_confirmation_required": True,
            "manual_confirmation_note": "可触发仅表示快照价落在计划区间；真实持仓必须由用户填写实际成交后才存在。",
            "snapshot_diagnostics": {
                "status": "DB_ONLY_GAP",
                "reason": "TRADE_DATE_NOT_TODAY",
                "fetch_path": "PREVIEW_DB_ONLY",
                "fetch_possible_today": False,
                "raw_symbol_count": 4,
                "selected_symbol_count": 2,
                "existing_snapshot_count": 0,
                "selected_existing_snapshot_count": 0,
                "missing_snapshot_count": 4,
                "selected_missing_snapshot_count": 2,
                "selected_missing_symbols": ["009956", "009957"],
            },
        },
        "allocation_stability_preview": {
            "status": "PREVIEW_READY",
            "variant": (
                "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait"
            ),
            "preview_only": True,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "sector_path_rule": "sector_first_loss_reclaim_3d_wait",
            "candidate_rows": 4,
            "after_sector_path_rule_rows": 4,
            "selected_stock_slots": 4,
            "cash_reserve_slots": 0,
            "target_slots": 4,
            "selected_sleeve_counts": {"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2},
            "blockers": [],
            "production_delta": {
                "matches_production_selection": False,
                "overlay_only_symbols": ["009958", "009959"],
                "production_only_symbols": [],
                "overlay_symbols_downshifted_by_production": ["009958"],
                "requires_production_gate_change": True,
                "sector_path_diagnostics": {
                    "source": "TEST_SECTOR_PATH_DIAGNOSTIC",
                    "exit_rule": "sector_reclaim_then_trail_8_15",
                    "preview_only": True,
                    "summary": {
                        "overlay_downshifted": {
                            "count": 1,
                            "return_count": 1,
                            "win_rate_pct": 0.0,
                            "average_return_pct": -4.0,
                            "worst_return_pct": -4.0,
                            "average_mae_pct": -6.0,
                            "worst_mae_pct": -6.0,
                        }
                    },
                    "rows": [
                        {
                            "group": "overlay_downshifted",
                            "symbol": "009958",
                            "managed_return": -4.0,
                            "mae_pct": -6.0,
                        }
                    ],
                },
                "note": "long note",
            },
            "selected_symbols": [{"symbol": "009958"}, {"symbol": "009959"}],
            "heavy_rows": [{"symbol": "SHOULD_NOT_APPEAR"}],
        },
        "research_launch_candidate": {
            "status": "PAPER_LAUNCH_CANDIDATE",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "source": "ALLOCATION_STABILITY_PREVIEW",
            "preview_only": True,
            "safe_to_trade": True,
            "forward_validation_eligible": True,
            "creates_trade_thesis": True,
            "creates_position": True,
            "places_order": True,
            "requires_manual_execution": True,
            "selected_stock_slots": 4,
            "cash_reserve_slots": 0,
            "target_slots": 4,
            "selected_sleeve_counts": {"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2},
            "selected_symbols": [{"symbol": "009958"}, {"symbol": "009959"}],
            "blockers": [],
            "production_gate_overridden": True,
            "paper_review_plan": {
                "status": "SCHEDULED",
                "source": "RESEARCH_PAPER_ONLY",
                "signal_date": "2098-03-04",
                "trade_date": "2098-03-05",
                "horizon_days": 20,
                "expected_review_date": "2098-03-24",
                "review_metrics": ["managed_return", "win_rate"],
                "failure_actions": ["replace_blocked_sleeve_if_managed_return_or_win_rate_fails"],
                "creates_outcome": True,
                "counts_as_formal_forward": True,
            },
            "note": "paper",
        },
        "replacement_research_trial_candidate": {
            "status": "RESEARCH_TRIAL_SLOT_CANDIDATE",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "source": "STRATEGY_TRIAL_CANDIDATE_GATE",
            "preview_only": True,
            "safe_to_trade": True,
            "forward_validation_eligible": True,
            "creates_trade_thesis": True,
            "creates_position": True,
            "places_order": True,
            "production_gate_overridden": True,
            "strategy_key": "TREND_PULLBACK",
            "candidate_key": "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos",
            "candidate_type": "CAPITAL_RANKING",
            "evidence_role": "FORWARD_TRIAL",
            "gate_tier": "FORWARD_TRIAL_CANDIDATE",
            "next_action": "RUN_SHADOW_OR_PAPER_FORWARD_VALIDATION",
            "base_rank_mode": "trend_breadth_guard_price_position_smooth_momentum",
            "metrics": {
                "sample_count": 143,
                "selected_sample_count": 20,
                "managed_win_rate": 70.0,
                "managed_average_return": 13.44,
            },
            "slot_review": {
                "source": "TREND_CAPPED_SLOT_LEFT_TAIL_RECENT_REVIEW",
                "selected_slot_review": {
                    "slots": 2,
                    "gate": "CANDIDATE_WITH_LEFT_TAIL_REVIEW",
                    "managed_win_rate": 71.43,
                },
            },
            "recommended_research_slots": 2,
            "max_research_slots": 2,
            "full_slot_restore_supported": True,
            "requires_left_tail_review": True,
            "blockers": ["FULL_4_SLOT_RESTORE_NOT_SUPPORTED_WITHOUT_LIVE_OR_WIDER_COMBO_EVIDENCE"],
            "review_flags": ["LEFT_TAIL_REVIEW_REQUIRED"],
            "paper_review_plan": {
                "status": "SCHEDULED",
                "source": "RESEARCH_PAPER_ONLY",
                "signal_date": "2098-03-04",
                "trade_date": "2098-03-05",
                "horizon_days": 20,
                "expected_review_date": "2098-03-24",
                "slot_policy": {
                    "recommended_research_slots": 2,
                    "selected_slot_gate": "CANDIDATE_WITH_LEFT_TAIL_REVIEW",
                },
                "creates_outcome": True,
                "counts_as_formal_forward": True,
            },
            "note": "replacement",
        },
        "forward_validation": {
            "eligible": False,
            "source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
            "base_source": "HISTORICAL_PLAN_REPLAY",
            "base_eligible": False,
            "note": "long note",
        },
        "downshifted_symbols": [{"symbol": "009958"}],
        "selected_symbols": [{"symbol": "009956"}],
        "note": "preview",
        "large_rows": [{"symbol": "SHOULD_NOT_APPEAR"}],
    }

    compact = compact_daily_plan_research_downshift_preview(result)

    assert compact["downshifted_candidates"] == 2
    assert compact["after_maturity_gate_candidates"] == 2
    assert compact["selected_stock_slots"] == 2
    assert compact["cash_reserve_slots"] == 2
    assert compact["after_maturity_gate_sleeve_counts"] == {"DEFENSIVE_REPLACEMENT": 2}
    assert compact["research_maturity_gate"]["blocked_sleeves"] == ["SECTOR_ROUTE"]
    assert compact["research_maturity_gate"]["sleeves"][0]["managed_sample_count"] == 20
    assert compact["forward_validation"] == {
        "eligible": False,
        "source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
        "base_source": "HISTORICAL_PLAN_REPLAY",
        "base_eligible": False,
    }
    assert compact["allocation_stability_preview"]["selected_stock_slots"] == 4
    assert compact["execution_actionability"]["selected_missed_count"] == 1
    assert compact["execution_actionability"]["selected_missed_symbols"] == [{"symbol": "009956"}]
    assert compact["execution_actionability"]["selected_triggerable_unconfirmed_count"] == 1
    assert compact["execution_actionability"]["selected_triggerable_unconfirmed_symbols"] == [{"symbol": "009957"}]
    assert compact["execution_actionability"]["manual_confirmation_required"] is True
    assert compact["execution_actionability"]["snapshot_diagnostics"] == {
        "status": "DB_ONLY_GAP",
        "reason": "TRADE_DATE_NOT_TODAY",
        "fetch_path": "PREVIEW_DB_ONLY",
        "fetch_possible_today": False,
        "raw_symbol_count": 4,
        "selected_symbol_count": 2,
        "existing_snapshot_count": 0,
        "selected_existing_snapshot_count": 0,
        "missing_snapshot_count": 4,
        "selected_missing_snapshot_count": 2,
        "selected_missing_symbols": ["009956", "009957"],
        "quota_status": None,
        "quota_remaining": None,
        "quota_failure_count": None,
    }
    assert compact["allocation_stability_preview"]["preview_only"] is True
    assert compact["allocation_stability_preview"]["selected_symbols"] == [{"symbol": "009958"}, {"symbol": "009959"}]
    assert compact["research_launch_candidate"] == {
        "status": "PAPER_LAUNCH_CANDIDATE",
        "launch_scope": "RESEARCH_PAPER_ONLY",
        "source": "ALLOCATION_STABILITY_PREVIEW",
        "preview_only": True,
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "requires_manual_execution": True,
        "selected_stock_slots": 4,
        "cash_reserve_slots": 0,
        "target_slots": 4,
        "selected_sleeve_counts": {"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2},
        "selected_symbols": [{"symbol": "009958"}, {"symbol": "009959"}],
        "blockers": [],
        "production_gate_overridden": False,
        "paper_review_plan": {
            "status": "SCHEDULED",
            "source": "RESEARCH_PAPER_ONLY",
            "signal_date": "2098-03-04",
            "trade_date": "2098-03-05",
            "horizon_days": 20,
            "expected_review_date": "2098-03-24",
            "review_metrics": ["managed_return", "win_rate"],
            "failure_actions": ["replace_blocked_sleeve_if_managed_return_or_win_rate_fails"],
            "creates_outcome": False,
            "counts_as_formal_forward": False,
        },
        "note": "paper",
    }
    replacement = compact["replacement_research_trial_candidate"]
    assert replacement["status"] == "RESEARCH_TRIAL_SLOT_CANDIDATE"
    assert replacement["safe_to_trade"] is False
    assert replacement["forward_validation_eligible"] is False
    assert replacement["creates_trade_thesis"] is False
    assert replacement["creates_position"] is False
    assert replacement["places_order"] is False
    assert replacement["production_gate_overridden"] is False
    assert replacement["full_slot_restore_supported"] is False
    assert (
        replacement["candidate_key"]
        == "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos"
    )
    assert replacement["slot_review"]["selected_slot_review"]["slots"] == 2
    assert replacement["recommended_research_slots"] == 2
    assert replacement["paper_review_plan"]["slot_policy"]["selected_slot_gate"] == "CANDIDATE_WITH_LEFT_TAIL_REVIEW"
    assert replacement["paper_review_plan"]["creates_outcome"] is False
    assert replacement["paper_review_plan"]["counts_as_formal_forward"] is False
    assert compact["allocation_stability_preview"]["production_delta"] == {
        "matches_production_selection": False,
        "overlay_only_symbols": ["009958", "009959"],
        "production_only_symbols": [],
        "overlay_symbols_downshifted_by_production": ["009958"],
        "requires_production_gate_change": True,
        "sector_path_diagnostics": {
            "source": "TEST_SECTOR_PATH_DIAGNOSTIC",
            "exit_rule": "sector_reclaim_then_trail_8_15",
            "preview_only": True,
            "summary": {
                "overlay_downshifted": {
                    "count": 1,
                    "return_count": 1,
                    "win_rate_pct": 0.0,
                    "average_return_pct": -4.0,
                    "worst_return_pct": -4.0,
                    "average_mae_pct": -6.0,
                    "worst_mae_pct": -6.0,
                }
            },
            "rows": [
                {
                    "group": "overlay_downshifted",
                    "symbol": "009958",
                    "managed_return": -4.0,
                    "mae_pct": -6.0,
                }
            ],
        },
    }
    assert "heavy_rows" not in compact["allocation_stability_preview"]
    assert "large_rows" not in compact


def test_daily_plan_research_preview_audit_artifact_keeps_provenance_boundary():
    result = {
        "status": "COMPLETED",
        "signal_date": "2098-03-04",
        "trade_date": "2098-03-05",
        "route_regime": "WEAK",
        "market_regime": "CRASH",
        "selected_stock_slots": 1,
        "cash_reserve_slots": 3,
        "target_slots": 4,
        "selected_sleeve_counts": {"DEFENSIVE_REPLACEMENT": 1},
        "execution_actionability": {
            "status": "CHECKED",
            "selected_status_counts": {"TRIGGERABLE": 1},
            "selected_triggerable_unconfirmed_count": 1,
            "selected_triggerable_unconfirmed_symbols": [{"symbol": "009965", "status": "TRIGGERABLE"}],
            "selected_no_snapshot_count": 0,
            "selected_missed_count": 0,
            "manual_confirmation_required": True,
            "manual_confirmation_note": "可触发仅表示快照价落在计划区间；真实持仓必须由用户填写实际成交后才存在。",
            "snapshot_diagnostics": {"status": "SNAPSHOTS_PRESENT"},
        },
        "allocation_stability_preview": {
            "status": "PREVIEW_READY",
            "variant": "test_variant",
            "safe_to_trade": True,
            "forward_validation_eligible": True,
            "blockers": ["CASH_RESERVE_SLOTS_REMAIN"],
            "production_delta": {"requires_production_gate_change": False},
        },
        "research_launch_candidate": {
            "status": "PAPER_LAUNCH_CANDIDATE",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "source": "ALLOCATION_STABILITY_PREVIEW",
            "preview_only": True,
            "safe_to_trade": True,
            "forward_validation_eligible": True,
            "creates_trade_thesis": True,
            "creates_position": True,
            "places_order": True,
            "requires_manual_execution": True,
            "selected_stock_slots": 1,
            "cash_reserve_slots": 3,
            "target_slots": 4,
            "selected_sleeve_counts": {"DEFENSIVE_REPLACEMENT": 1},
            "selected_symbols": [{"symbol": "009965", "name": "审计样本"}],
            "blockers": ["CASH_RESERVE_SLOTS_REMAIN"],
            "production_gate_overridden": True,
            "paper_review_plan": {
                "status": "SCHEDULED",
                "source": "RESEARCH_PAPER_ONLY",
                "signal_date": "2098-03-04",
                "trade_date": "2098-03-05",
                "horizon_days": 20,
                "expected_review_date": "2098-03-24",
                "review_metrics": ["managed_return", "win_rate"],
                "failure_actions": ["replace_blocked_sleeve_if_managed_return_or_win_rate_fails"],
                "creates_outcome": True,
                "counts_as_formal_forward": True,
            },
            "note": "paper",
        },
        "replacement_research_trial_candidate": {
            "status": "RESEARCH_TRIAL_SLOT_CANDIDATE",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "source": "STRATEGY_TRIAL_CANDIDATE_GATE",
            "preview_only": True,
            "safe_to_trade": True,
            "forward_validation_eligible": True,
            "creates_trade_thesis": True,
            "creates_position": True,
            "places_order": True,
            "production_gate_overridden": True,
            "strategy_key": "TREND_PULLBACK",
            "candidate_key": "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos",
            "metrics": {"managed_win_rate": 70.0, "managed_average_return": 13.44},
            "slot_review": {
                "source": "TREND_CAPPED_SLOT_LEFT_TAIL_RECENT_REVIEW",
                "selected_slot_review": {"slots": 2, "gate": "CANDIDATE_WITH_LEFT_TAIL_REVIEW"},
            },
            "recommended_research_slots": 2,
            "max_research_slots": 2,
            "full_slot_restore_supported": True,
            "requires_left_tail_review": True,
            "blockers": ["FULL_4_SLOT_RESTORE_NOT_SUPPORTED_WITHOUT_LIVE_OR_WIDER_COMBO_EVIDENCE"],
            "paper_review_plan": {
                "status": "SCHEDULED",
                "source": "RESEARCH_PAPER_ONLY",
                "signal_date": "2098-03-04",
                "trade_date": "2098-03-05",
                "horizon_days": 20,
                "expected_review_date": "2098-03-24",
                "slot_policy": {"selected_slot_gate": "CANDIDATE_WITH_LEFT_TAIL_REVIEW"},
                "creates_outcome": True,
                "counts_as_formal_forward": True,
            },
        },
        "forward_validation": {
            "eligible": True,
            "source": "DAILY_PLAN_RESEARCH_TRIAL",
            "base_source": "LIVE_DAILY_PLAN",
            "base_eligible": True,
        },
        "selected_symbols": [{"symbol": "009965", "name": "审计样本"}],
    }

    artifact = daily_plan_research_preview_audit_artifact(result)

    assert artifact["artifact_type"] == "DAILY_PLAN_RESEARCH_PREVIEW_EXECUTION_AUDIT"
    assert artifact["selected_stock_slots"] == 1
    assert artifact["execution_actionability"]["selected_triggerable_unconfirmed_count"] == 1
    assert artifact["execution_actionability"]["manual_confirmation_required"] is True
    assert artifact["allocation_stability"]["safe_to_trade"] is False
    assert artifact["allocation_stability"]["forward_validation_eligible"] is False
    assert artifact["research_launch_candidate"]["status"] == "PAPER_LAUNCH_CANDIDATE"
    assert artifact["research_launch_candidate"]["safe_to_trade"] is False
    assert artifact["research_launch_candidate"]["forward_validation_eligible"] is False
    assert artifact["research_launch_candidate"]["creates_trade_thesis"] is False
    assert artifact["research_launch_candidate"]["places_order"] is False
    assert artifact["research_launch_candidate"]["production_gate_overridden"] is False
    assert artifact["research_launch_candidate"]["paper_review_plan"]["creates_outcome"] is False
    assert artifact["research_launch_candidate"]["paper_review_plan"]["counts_as_formal_forward"] is False
    assert artifact["replacement_research_trial_candidate"]["safe_to_trade"] is False
    assert artifact["replacement_research_trial_candidate"]["forward_validation_eligible"] is False
    assert artifact["replacement_research_trial_candidate"]["creates_trade_thesis"] is False
    assert artifact["replacement_research_trial_candidate"]["creates_position"] is False
    assert artifact["replacement_research_trial_candidate"]["places_order"] is False
    assert artifact["replacement_research_trial_candidate"]["production_gate_overridden"] is False
    assert artifact["replacement_research_trial_candidate"]["full_slot_restore_supported"] is False
    assert artifact["replacement_research_trial_candidate"]["slot_review"]["selected_slot_review"]["slots"] == 2
    assert (
        artifact["replacement_research_trial_candidate"]["paper_review_plan"]["slot_policy"][
            "selected_slot_gate"
        ]
        == "CANDIDATE_WITH_LEFT_TAIL_REVIEW"
    )
    assert artifact["replacement_research_trial_candidate"]["paper_review_plan"]["creates_outcome"] is False
    assert artifact["replacement_research_trial_candidate"]["paper_review_plan"]["counts_as_formal_forward"] is False
    assert artifact["forward_validation"]["eligible"] is False
    assert artifact["provenance_boundary"] == {
        "creates_trade_thesis": False,
        "creates_position": False,
        "creates_outcome": False,
        "places_order": False,
        "manual_confirmation_required": True,
        "message": "可触发只表示行情快照落在计划区间；真实持仓必须由用户填写实际成交后才存在。",
    }


def test_daily_plan_research_fallback_expansion_uses_actionable_before_missed(db):
    service = DailyPlanService(db)
    context = replace(service.engine.neutral_context("test"), route_regime="WEAK")

    def make_row(symbol: str, sleeve: str, score: float) -> dict:
        signal = service.engine._signal(
            "SECTOR_ROUTE_RESEARCH" if sleeve == "SECTOR_ROUTE" else "WEAK_SUPPORT_RECLAIM",
            score,
            {"trade_date": "2098-03-04", "close": 10, "research_sleeve": sleeve},
            context,
            [symbol],
            [],
            stop=8.5,
            days=10,
            status="WAITING",
        )
        return {
            "score": score,
            "symbol": SimpleNamespace(symbol=symbol, name=symbol, industry_board=f"行业{symbol}"),
            "signal": signal,
            "gate": {},
            "research_sleeve": sleeve,
        }

    rows = DailyPlanService._diversified_research_fallback_rows(
        [
            make_row("009951", "SECTOR_ROUTE", 95),
            make_row("009952", "WEAK_REPAIR", 90),
            make_row("009953", "SECTOR_ROUTE", 88),
            make_row("009954", "SECTOR_ROUTE", 84),
        ],
        limit=3,
        actionability={
            ("009951", "SECTOR_ROUTE_RESEARCH"): {"status": "WAITING", "score_penalty": 0.0},
            ("009952", "WEAK_SUPPORT_RECLAIM"): {"status": "WAITING", "score_penalty": 0.0},
            ("009953", "SECTOR_ROUTE_RESEARCH"): {"status": "MISSED", "score_penalty": 25.0},
            ("009954", "SECTOR_ROUTE_RESEARCH"): {"status": "WAITING", "score_penalty": 0.0},
        },
    )

    assert [row["symbol"].symbol for row in rows] == ["009951", "009954"]


def test_daily_plan_research_fallback_balances_actionable_sleeves_when_capacity_allows(db):
    service = DailyPlanService(db)
    context = replace(service.engine.neutral_context("test"), route_regime="WEAK")

    def make_row(symbol: str, sleeve: str, score: float, sector: str) -> dict:
        signal = service.engine._signal(
            "SECTOR_ROUTE_RESEARCH" if sleeve == "SECTOR_ROUTE" else "WEAK_SUPPORT_RECLAIM",
            score,
            {"trade_date": "2098-03-04", "close": 10, "research_sleeve": sleeve},
            context,
            [symbol],
            [],
            stop=8.5,
            days=10,
            status="WAITING",
        )
        return {
            "score": score,
            "symbol": SimpleNamespace(symbol=symbol, name=symbol, industry_board=sector),
            "signal": signal,
            "gate": {},
            "research_sleeve": sleeve,
        }

    rows = DailyPlanService._diversified_research_fallback_rows(
        [
            make_row("009961", "SECTOR_ROUTE", 95, "矿物制品"),
            make_row("009962", "WEAK_REPAIR", 93, "证券"),
            make_row("009963", "WEAK_REPAIR", 91, "航空"),
            make_row("009964", "WEAK_REPAIR", 90, "保险"),
            make_row("009965", "SECTOR_ROUTE", 82, "工业机械"),
        ],
        limit=4,
        actionability={
            ("009961", "SECTOR_ROUTE_RESEARCH"): {"status": "WAITING", "score_penalty": 0.0},
            ("009962", "WEAK_SUPPORT_RECLAIM"): {"status": "WAITING", "score_penalty": 0.0},
            ("009963", "WEAK_SUPPORT_RECLAIM"): {"status": "WAITING", "score_penalty": 0.0},
            ("009964", "WEAK_SUPPORT_RECLAIM"): {"status": "WAITING", "score_penalty": 0.0},
            ("009965", "SECTOR_ROUTE_RESEARCH"): {"status": "WAITING", "score_penalty": 0.0},
        },
    )

    assert [row["symbol"].symbol for row in rows] == ["009961", "009965"]


def test_daily_plan_research_fallback_uses_explicit_sleeve_quota_before_global_score(db):
    service = DailyPlanService(db)
    context = replace(service.engine.neutral_context("test"), route_regime="WEAK")

    def make_row(symbol: str, sleeve: str, score: float, sector: str) -> dict:
        strategy_key = {
            "DEFENSIVE_REPLACEMENT": "DEFENSIVE_REPLACEMENT",
            "SECTOR_ROUTE": "SECTOR_ROUTE_RESEARCH",
            "WEAK_REPAIR": "WEAK_SUPPORT_RECLAIM",
        }[sleeve]
        signal = service.engine._signal(
            strategy_key,
            score,
            {"trade_date": "2098-03-04", "close": 10, "research_sleeve": sleeve},
            context,
            [symbol],
            [],
            stop=8.5,
            days=10,
            status="WAITING",
        )
        return {
            "score": score,
            "symbol": SimpleNamespace(symbol=symbol, name=symbol, industry_board=sector),
            "signal": signal,
            "gate": {},
            "research_sleeve": sleeve,
        }

    rows = DailyPlanService._diversified_research_fallback_rows(
        [
            make_row("009981", "WEAK_REPAIR", 99, "证券"),
            make_row("009982", "WEAK_REPAIR", 98, "保险"),
            make_row("009983", "WEAK_REPAIR", 97, "航空"),
            make_row("009984", "SECTOR_ROUTE", 80, "矿物制品"),
            make_row("009985", "SECTOR_ROUTE", 79, "工业机械"),
            make_row("009986", "DEFENSIVE_REPLACEMENT", 70, "公用运输"),
            make_row("009987", "DEFENSIVE_REPLACEMENT", 69, "高速公路"),
        ],
        limit=4,
        actionability={
            ("009981", "WEAK_SUPPORT_RECLAIM"): {"status": "WAITING", "score_penalty": 0.0},
            ("009982", "WEAK_SUPPORT_RECLAIM"): {"status": "WAITING", "score_penalty": 0.0},
            ("009983", "WEAK_SUPPORT_RECLAIM"): {"status": "WAITING", "score_penalty": 0.0},
            ("009984", "SECTOR_ROUTE_RESEARCH"): {"status": "WAITING", "score_penalty": 0.0},
            ("009985", "SECTOR_ROUTE_RESEARCH"): {"status": "WAITING", "score_penalty": 0.0},
            ("009986", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
            ("009987", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
        },
    )

    sleeves = [row["research_sleeve"] for row in rows]
    assert sleeves == ["DEFENSIVE_REPLACEMENT", "DEFENSIVE_REPLACEMENT", "SECTOR_ROUTE", "SECTOR_ROUTE"]


def test_daily_plan_research_fallback_applies_dynamic_defensive_utility_preference(db):
    service = DailyPlanService(db)
    context = replace(service.engine.neutral_context("test"), route_regime="WEAK")

    def make_row(symbol: str, rule_name: str, price_position: float, score: float) -> dict:
        signal = service.engine._signal(
            "DEFENSIVE_REPLACEMENT",
            score,
            {
                "trade_date": "2098-03-04",
                "close": 10,
                "research_sleeve": "DEFENSIVE_REPLACEMENT",
                "defensive_replacement_rule": rule_name,
                "price_position_60": price_position,
            },
            context,
            [symbol],
            [],
            stop=9.2,
            days=10,
            status="WAITING",
        )
        return {
            "score": score,
            "symbol": SimpleNamespace(symbol=symbol, name=symbol, industry_board="公用运输"),
            "signal": signal,
            "gate": {},
            "research_sleeve": "DEFENSIVE_REPLACEMENT",
        }

    rows = DailyPlanService._diversified_research_fallback_rows(
        [
            make_row("009986", "defensive_core_lowvol_rs", 0.55, 92),
            make_row("009987", "defensive_core_lowvol_rs", 0.56, 91),
            make_row("009988", "public_utility_lowvol", 0.50, 80),
            make_row("009989", "public_utility_lowvol", 0.47, 79),
        ],
        limit=2,
        actionability={
            ("009986", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
            ("009987", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
            ("009988", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
            ("009989", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
        },
    )

    assert [row["symbol"].symbol for row in rows] == ["009988", "009989"]
    assert {
        row["signal"].features["dynamic_defensive_source_rule"]
        for row in rows
    } == {"public_utility_lowvol"}


def test_daily_plan_research_fallback_dynamic_defensive_falls_back_when_utility_is_thin(db):
    service = DailyPlanService(db)
    context = replace(service.engine.neutral_context("test"), route_regime="WEAK")

    def make_row(symbol: str, rule_name: str, price_position: float, score: float) -> dict:
        signal = service.engine._signal(
            "DEFENSIVE_REPLACEMENT",
            score,
            {
                "trade_date": "2098-03-04",
                "close": 10,
                "research_sleeve": "DEFENSIVE_REPLACEMENT",
                "defensive_replacement_rule": rule_name,
                "price_position_60": price_position,
            },
            context,
            [symbol],
            [],
            stop=9.2,
            days=10,
            status="WAITING",
        )
        return {
            "score": score,
            "symbol": SimpleNamespace(symbol=symbol, name=symbol, industry_board="公用运输"),
            "signal": signal,
            "gate": {},
            "research_sleeve": "DEFENSIVE_REPLACEMENT",
        }

    rows = DailyPlanService._diversified_research_fallback_rows(
        [
            make_row("009986", "defensive_core_lowvol_rs", 0.55, 82),
            make_row("009987", "defensive_core_lowvol_rs", 0.56, 81),
            make_row("009988", "public_utility_lowvol", 0.50, 99),
            make_row("009989", "public_utility_lowvol", 0.41, 98),
        ],
        limit=2,
        actionability={
            ("009986", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
            ("009987", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
            ("009988", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
            ("009989", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
        },
    )

    assert [row["symbol"].symbol for row in rows] == ["009986", "009987"]
    assert {
        row["signal"].features["dynamic_defensive_source_rule"]
        for row in rows
    } == {"defensive_core_lowvol_rs"}


def test_daily_plan_research_fallback_keeps_cash_slot_when_core_sleeves_are_thin(db):
    service = DailyPlanService(db)
    context = replace(service.engine.neutral_context("test"), route_regime="WEAK")

    def make_row(symbol: str, sleeve: str, score: float) -> dict:
        strategy_key = {
            "DEFENSIVE_REPLACEMENT": "DEFENSIVE_REPLACEMENT",
            "SECTOR_ROUTE": "SECTOR_ROUTE_RESEARCH",
            "WEAK_REPAIR": "WEAK_SUPPORT_RECLAIM",
        }[sleeve]
        signal = service.engine._signal(
            strategy_key,
            score,
            {"trade_date": "2098-03-04", "close": 10, "research_sleeve": sleeve},
            context,
            [symbol],
            [],
            stop=8.5,
            days=10,
            status="WAITING",
        )
        return {
            "score": score,
            "symbol": SimpleNamespace(symbol=symbol, name=symbol, industry_board=f"行业{symbol}"),
            "signal": signal,
            "gate": {},
            "research_sleeve": sleeve,
        }

    rows = DailyPlanService._diversified_research_fallback_rows(
        [
            make_row("009991", "DEFENSIVE_REPLACEMENT", 80),
            make_row("009992", "DEFENSIVE_REPLACEMENT", 79),
            make_row("009993", "SECTOR_ROUTE", 75),
            make_row("009994", "WEAK_REPAIR", 99),
            make_row("009995", "WEAK_REPAIR", 98),
        ],
        limit=4,
        actionability={
            ("009991", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
            ("009992", "DEFENSIVE_REPLACEMENT"): {"status": "WAITING", "score_penalty": 0.0},
            ("009993", "SECTOR_ROUTE_RESEARCH"): {"status": "WAITING", "score_penalty": 0.0},
            ("009994", "WEAK_SUPPORT_RECLAIM"): {"status": "WAITING", "score_penalty": 0.0},
            ("009995", "WEAK_SUPPORT_RECLAIM"): {"status": "WAITING", "score_penalty": 0.0},
        },
    )

    sleeves = Counter(row["research_sleeve"] for row in rows)
    assert dict(sleeves) == {"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 1}
    assert len(rows) == 3


def test_daily_plan_uses_research_fallback_when_regime_combo_has_no_strict_signal(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 5)
    run = DailyPlanRunRecord(
        run_id="research-fallback-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    universe = SimpleNamespace(symbol="009944", name="研究级兜底", industry_board="证券")
    universe_alt = SimpleNamespace(symbol="009945", name="制造兜底", industry_board="工业机械")
    original_execute = service.db.execute

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [universe, universe_alt]))
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    frame = pd.DataFrame(
        {
            "trade_date": [signal_date],
            "open": [10],
            "high": [10.5],
            "low": [9.8],
            "close": [10],
            "volume": [1_000_000],
            "trade_status": ["TRADING"],
            "is_st": [False],
        }
    )
    context = replace(
        service.engine.neutral_context("test"),
        route_regime="WEAK",
        market_breadth_60=0.32,
        rps_fast=63,
        rps_slow=68,
        lowvol_rank=0.62,
        sector_strength=0.58,
        sector_group="金融地产",
    )

    def build(symbol, *_args, **_kwargs):
        local_context = context
        if symbol == "009945":
            local_context = replace(context, rps_fast=61, rps_slow=66, sector_strength=0.56, sector_group="先进制造")
        return SimpleNamespace(frame=frame, strategy_context=local_context)

    monkeypatch.setattr(service.contexts, "build", build)
    monkeypatch.setattr(
        service.market,
        "calculate",
        lambda _date: SimpleNamespace(
            regime="RISK_OFF",
            evidence_json={"selection_route": {"route_regime": "WEAK", "breadth_60": 0.32}},
            breadth=0.22,
            limit_up_count=0,
            limit_down_count=0,
        ),
    )
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "WEAK", "breadth_60": 0.32})
    monkeypatch.setattr(service.news, "selection_adjustments", lambda _symbols: {})
    monkeypatch.setattr(
        service,
        "_prefilter_symbols_for_production",
        lambda symbols, _date, _keys: (
            symbols,
            {
                "enabled": True,
                "source_eligible": len(symbols),
                "kept": len(symbols),
                "strategy_keys": ["WEAK_SUPPORT_RECLAIM"],
            },
        ),
    )
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "WEAK_SUPPORT_RECLAIM": {
                "strategy_status": "ACTIVE",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "shadow_gate": "PASSED",
                "capital_gate_status": "CAPITAL_SAMPLE_PENDING",
                "recent_capital_gate_status": "CAPITAL_SAMPLE_PENDING",
            }
        },
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [])

    service._scan(run, signal_date)

    rows = db.scalars(select(TradeThesisRecord).where(TradeThesisRecord.symbol.in_(["009944", "009945"]))).all()
    assert run.summary_json["scan"]["market_research_only"] is True
    assert run.summary_json["scan"]["research_fallback_used"] is True
    assert run.summary_json["scan"]["research_fallback_sector_count"] == 2
    assert run.summary_json["scan"]["selected"] == 2
    assert run.summary_json["scan"]["research_sleeve_counts"] == {
        "DEFENSIVE_REPLACEMENT": 1,
        "SECTOR_ROUTE": 1,
    }
    assert {row.sector for row in rows} == {"证券", "工业机械"}
    assert {row.strategy_key for row in rows} == {"DEFENSIVE_REPLACEMENT", "SECTOR_ROUTE_RESEARCH"}
    defensive = next(row for row in rows if row.strategy_key == "DEFENSIVE_REPLACEMENT")
    assert defensive.features_json["research_sleeve"] == "DEFENSIVE_REPLACEMENT"
    assert defensive.features_json["defensive_replacement_rule"] == "defensive_core_lowvol_rs"
    assert defensive.features_json["managed_replay_sample_count"] == 44
    for row in rows:
        assert row.origin == "DAILY_PLAN"
        assert row.features_json["recommendation_tier"] == "RESEARCH_TRIAL"
        assert row.features_json["fallback_research_signal"] is True
        assert row.features_json["forward_validation_eligible"] is False


def test_daily_plan_research_fallback_does_not_force_missed_sleeve_balance(db):
    service = DailyPlanService(db)
    context = replace(service.engine.neutral_context("test"), route_regime="WEAK")

    def make_row(symbol: str, sleeve: str, score: float, sector: str) -> dict:
        signal = service.engine._signal(
            "SECTOR_ROUTE_RESEARCH" if sleeve == "SECTOR_ROUTE" else "WEAK_SUPPORT_RECLAIM",
            score,
            {"trade_date": "2098-03-04", "close": 10, "research_sleeve": sleeve},
            context,
            [symbol],
            [],
            stop=8.5,
            days=10,
            status="WAITING",
        )
        return {
            "score": score,
            "symbol": SimpleNamespace(symbol=symbol, name=symbol, industry_board=sector),
            "signal": signal,
            "gate": {},
            "research_sleeve": sleeve,
        }

    actionability = {
        ("009971", "SECTOR_ROUTE_RESEARCH"): {"status": "WAITING", "score_penalty": 0.0},
        ("009972", "WEAK_SUPPORT_RECLAIM"): {"status": "WAITING", "score_penalty": 0.0},
        ("009973", "WEAK_SUPPORT_RECLAIM"): {"status": "WAITING", "score_penalty": 0.0},
        ("009974", "WEAK_SUPPORT_RECLAIM"): {"status": "WAITING", "score_penalty": 0.0},
        ("009975", "SECTOR_ROUTE_RESEARCH"): {"status": "MISSED", "score_penalty": 25.0},
    }
    rows = DailyPlanService._diversified_research_fallback_rows(
        [
            make_row("009971", "SECTOR_ROUTE", 95, "矿物制品"),
            make_row("009972", "WEAK_REPAIR", 93, "证券"),
            make_row("009973", "WEAK_REPAIR", 91, "航空"),
            make_row("009974", "WEAK_REPAIR", 90, "保险"),
            make_row("009975", "SECTOR_ROUTE", 88, "工业机械"),
        ],
        limit=4,
        actionability=actionability,
        sleeve_limits={"SECTOR_ROUTE": 1, "WEAK_REPAIR": 0},
    )

    selected_symbols = [row["symbol"].symbol for row in rows]
    assert "009971" in selected_symbols
    assert "009975" not in selected_symbols
    assert all(
        actionability[row["symbol"].symbol, row["signal"].strategy_key]["status"] != "MISSED"
        for row in rows
    )


def test_daily_plan_scan_explains_route_mismatch_for_production_strategy(db):
    service = DailyPlanService(db)
    route = {"route_regime": "WEAK", "breadth_60": 0.35}

    assert service._route_blocks_production_strategies("WEAK", {"TREND_PULLBACK"}) is True
    explanation = service._strategy_scan_explanation(
        3181,
        0,
        0,
        route=route,
        route_blocked=True,
        production_strategy_keys={"TREND_PULLBACK"},
    )

    assert explanation["stage"] == "SELECTION_ROUTE"
    assert explanation["primary_reason"] == "生产策略路由不匹配"
    assert explanation["metrics"]["production_strategy_keys"] == ["TREND_PULLBACK"]


def test_daily_plan_scan_surfaces_route_mismatch_in_summary(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 18)
    run = SimpleNamespace(
        run_id="route-mismatch-summary-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    monkeypatch.setattr(
        service.market,
        "calculate",
        lambda _date: SimpleNamespace(
            regime="NEUTRAL",
            score=50,
            evidence_json={
                "selection_route": {
                    "route_regime": "WEAK",
                    "breadth_60": 0.35,
                    "lookback_trade_date": "2097-12-18",
                }
            },
        ),
    )
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "WEAK"})
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "TREND_PULLBACK": {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
            }
        },
    )
    monkeypatch.setattr(service, "seed_strategies", lambda: None)
    monkeypatch.setattr(
        service.db,
        "execute",
        lambda *_args, **_kwargs: SimpleNamespace(scalars=lambda: SimpleNamespace(all=list)),
    )

    service._scan(run, signal_date)

    scan = run.summary_json["scan"]
    assert scan["route_regime"] == "WEAK"
    assert scan["route_blocked"] is True
    assert scan["block_stage"] == "SELECTION_ROUTE"
    assert scan["primary_reason"] == "生产策略路由不匹配"
    assert scan["production_strategy_keys"] == ["TREND_PULLBACK"]
    assert scan["strategy_combo"]["route_blocked"] is True
    assert scan["strategy_combo"]["sleeves"][0]["role"] == "TREND"


def test_daily_plan_route_mismatch_skips_context_build(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 19)
    run = SimpleNamespace(run_id="route-mismatch-fast-run", trade_date=signal_date, summary_json={})
    monkeypatch.setattr(service, "seed_strategies", lambda: None)
    monkeypatch.setattr(
        service.market,
        "calculate",
        lambda _date: SimpleNamespace(
            regime="NEUTRAL",
            score=50,
            evidence_json={"selection_route": {"route_regime": "REPAIR", "breadth_60": 0.50}},
        ),
    )
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "REPAIR", "breadth_60": 0.50})
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "TREND_PULLBACK": {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
            }
        },
    )
    monkeypatch.setattr(service, "_research_recommendation_strategy_keys", lambda *_args, **_kwargs: set())
    monkeypatch.setattr(service, "_route_blocks_production_strategies", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("context build should be skipped")
        ),
    )

    service._scan(run, signal_date)

    assert run.summary_json["scan"]["route_blocked"] is True
    assert run.summary_json["scan"]["matched"] == 0
    assert run.summary_json["scan"]["prefilter"]["reason"] == "SELECTION_ROUTE_BLOCKED"
