from collections import Counter
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pytest

from app.db.models import DailyPlanRunRecord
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
    assert {row["signal"].features["dynamic_defensive_source_rule"] for row in rows} == {"public_utility_lowvol"}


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
    assert {row["signal"].features["dynamic_defensive_source_rule"] for row in rows} == {"defensive_core_lowvol_rs"}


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
    assert all(actionability[row["symbol"].symbol, row["signal"].strategy_key]["status"] != "MISSED" for row in rows)
