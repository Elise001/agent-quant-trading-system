from datetime import date, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest
from sqlalchemy import delete

from app.db.models import DailyBarRecord, StrategyResearchSampleRecord
from app.services.daily_plan_service import DailyPlanService
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.strategy_engine import StrategyEngine
from app.services.strategy_research_service import StrategyResearchService

EXIT_REPLACEMENT_SYMBOLS = [
    "889310",
    "889311",
    "889320",
    "889321",
    "889330",
    "889331",
    "889332",
    "889333",
    "889334",
    "889335",
    "889336",
    "889400",
    "889401",
    "889402",
    "889403",
]


@pytest.fixture(autouse=True)
def isolated_exit_replacement_tables(db):
    engine = StrategyEngine()
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key.in_(["WEAK_SUPPORT_RECLAIM", "TREND_PULLBACK"]),
        )
    )
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol.in_(EXIT_REPLACEMENT_SYMBOLS)))
    db.flush()


def weak_strategy_context() -> dict:
    return {
        "route_regime": "WEAK",
        "market_breadth_60": 0.36,
        "lowvol_rank": 0.7,
        "rps_fast": 80,
        "rps_slow": 80,
    }


def test_strategy_research_sample_rejection_reason_tracks_limit_up_entry(db):
    service = StrategyResearchService(db)
    signal = SimpleNamespace(
        reference_price=10,
        stop_loss=9,
        take_profit_1=12,
        take_profit_2=14,
        max_holding_days=15,
        strategy_key="TREND_PULLBACK",
        score=90,
        reasons=[],
        counter_evidence=[],
        features={"trade_date": date(2026, 1, 1), "history_bars": 320, "strategy_context": {}},
    )
    dates = [date(2026, 1, 2) + timedelta(days=index) for index in range(20)]
    future = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [11.0] + [10.0] * 19,
            "high": [11.0] * 20,
            "low": [9.8] * 20,
            "close": [10.2] * 20,
            "volume": [1_000_000] * 20,
            "trade_status": ["TRADING"] * 20,
            "is_st": [False] * 20,
        }
    )

    assert service._sample_rejection_reason(signal, future) == "LIMIT_UP_ENTRY"
    assert service._sample("600000", signal, future, 319) is None


def test_strategy_research_shadow_exit_variants_cut_losing_time_exit(db):
    service = StrategyResearchService(db)
    dates = [date(2026, 1, 2) + timedelta(days=index) for index in range(15)]
    future = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.0] * 15,
            "high": [10.2] * 15,
            "low": [9.8, 9.7, 9.6, 9.3, 9.1, 9.0, 8.9, 8.8, 8.7, 8.6, 8.5, 8.4, 8.3, 8.2, 8.1],
            "close": [10.0, 9.8, 9.7, 9.4, 9.2, 9.1, 9.0, 8.9, 8.8, 8.7, 8.6, 8.5, 8.4, 8.3, 8.2],
            "volume": [1_000_000] * 15,
            "trade_status": ["TRADING"] * 15,
            "is_st": [False] * 15,
        }
    )
    sample = {
        "reference_price": 10.0,
        "managed_exit": {
            "first_hit": None,
            "exit_reason": "TIME_EXIT",
            "exit_date": dates[-1],
            "holding_days": 15,
            "exit_price": 8.2,
            "return_pct": service._net_return(10.0, 8.2),
        },
    }

    variants = service._shadow_exit_variants(sample, future)

    assert variants["loss_cut_5d"]["exit_reason"] == "LOSS_CUT_5D"
    assert variants["loss_cut_5d"]["holding_days"] == 5
    assert variants["loss_cut_5d"]["saved_holding_days"] == 10
    assert variants["loss_cut_5d"]["return_delta"] > 0
    assert variants["break_5d_low"]["exit_reason"] == "BREAK_5D_LOW"
    assert variants["loss3_break_5d_low"]["exit_reason"] == "LOSS3_BREAK_5D_LOW"
    assert variants["loss3_break_5d_low"]["holding_days"] == 6


def test_strategy_research_combo_shadow_exit_keeps_small_loss_recovery(db):
    service = StrategyResearchService(db)
    dates = [date(2026, 1, 2) + timedelta(days=index) for index in range(15)]
    future = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.0] * 15,
            "high": [10.2] * 15,
            "low": [9.8, 9.7, 9.6, 9.5, 9.4, 9.45, 9.5, 9.7, 9.9, 10.1, 10.2, 10.3, 10.4, 10.5, 10.6],
            "close": [10.0, 9.8, 9.7, 9.6, 9.5, 9.55, 9.7, 9.9, 10.0, 10.1, 10.2, 10.3, 10.4, 10.5, 10.6],
            "volume": [1_000_000] * 15,
            "trade_status": ["TRADING"] * 15,
            "is_st": [False] * 15,
        }
    )
    managed_return = service._net_return(10.0, 10.6)
    sample = {
        "reference_price": 10.0,
        "managed_exit": {
            "first_hit": None,
            "exit_reason": "TIME_EXIT",
            "exit_date": dates[-1],
            "holding_days": 15,
            "exit_price": 10.6,
            "return_pct": managed_return,
        },
    }

    variants = service._shadow_exit_variants(sample, future)

    assert variants["loss_cut_5d"]["exit_reason"] == "LOSS_CUT_5D"
    assert variants["loss3_break_5d_low"]["exit_reason"] == "TIME_EXIT"
    assert variants["loss3_break_5d_low"]["return_pct"] == managed_return


def test_strategy_research_shadow_filter_summary_drops_negative_signal_date(db):
    service = StrategyResearchService(db)
    samples = [
        {
            "signal_date": date(2025, 7, 21),
            "sector": "汽车配件",
            "strategy_context": {"sector_group": "先进制造", "route_regime": "HOT", "lowvol_rank": 0.33},
            "managed_exit": {"return_pct": 3.0, "holding_days": 15},
        },
        {
            "signal_date": date(2025, 8, 20),
            "sector": "汽车配件",
            "strategy_context": {"sector_group": "先进制造", "route_regime": "HOT", "lowvol_rank": 0.10},
            "managed_exit": {"return_pct": -14.0, "holding_days": 15},
        },
    ]

    summary = service._shadow_filter_summary(samples)
    date_filter = summary["signal_date"]["drop_negative_groups"][0]

    assert date_filter["dropped_value"] == "2025-08-20"
    assert date_filter["dropped_sample_count"] == 1
    assert date_filter["kept"]["sample_count"] == 1
    assert date_filter["kept"]["managed_average_return"] == 3.0
    lowvol_filter = summary["lowvol_rank_thresholds"]["0.3"]
    assert lowvol_filter["kept_sample_count"] == 1
    assert lowvol_filter["dropped_sample_count"] == 1
    assert lowvol_filter["kept"]["managed_average_return"] == 3.0

    combo = summary["combo_filters"]["sector_group_lowvol_bucket"]["groups"]
    assert combo["先进制造|0_30_0_35"]["sample_count"] == 1
    assert combo["先进制造|lt_0_15"]["managed_average_return"] == -14.0


def test_strategy_research_shadow_filter_summary_keeps_combo_lowvol_buckets_separate(db):
    service = StrategyResearchService(db)
    samples = [
        {
            "symbol": "002837",
            "signal_date": date(2025, 7, 21),
            "sector": "专用机械",
            "strategy_context": {"sector_group": "先进制造", "route_regime": "HOT", "lowvol_rank": 0.16},
            "managed_exit": {"return_pct": 34.0, "holding_days": 12},
        },
        {
            "symbol": "600760",
            "signal_date": date(2025, 7, 21),
            "sector": "航空",
            "strategy_context": {"sector_group": "先进制造", "route_regime": "HOT", "lowvol_rank": 0.158},
            "managed_exit": {"return_pct": -4.0, "holding_days": 15},
        },
        {
            "symbol": "600105",
            "signal_date": date(2025, 7, 21),
            "sector": "通信设备",
            "strategy_context": {"sector_group": "科技成长", "route_regime": "HOT", "lowvol_rank": 0.294},
            "managed_exit": {"return_pct": -2.0, "holding_days": 15},
        },
    ]

    summary = service._shadow_filter_summary(samples)

    sector_lowvol = summary["combo_filters"]["sector_group_lowvol_bucket"]["groups"]
    assert sector_lowvol["先进制造|0_15_0_20"]["sample_count"] == 2
    assert sector_lowvol["先进制造|0_15_0_20"]["managed_average_return"] == 15.0
    assert sector_lowvol["科技成长|0_25_0_30"]["managed_average_return"] == -2.0

    prefix_lowvol = summary["combo_filters"]["symbol_prefix_lowvol_bucket"]["groups"]
    assert prefix_lowvol["002|0_15_0_20"]["managed_average_return"] == 34.0
    assert prefix_lowvol["600|0_15_0_20"]["managed_average_return"] == -4.0


def test_strategy_research_weak_exit_filter_experiment_reports_combo_and_decision(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "WEAK_SUPPORT_RECLAIM"
    config_hash = engine.strategy_config_hash(key)
    signal_date = date(2098, 1, 5)
    for index, (symbol, rps_slow, managed_return) in enumerate([("889310", 82.0, -9.0), ("889311", 68.0, 4.0)]):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"weak-exit-filter-{symbol}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=0.36,
                symbol=symbol,
                signal_date=signal_date + timedelta(days=index),
                mature_date=signal_date + timedelta(days=35 + index),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=managed_return,
                mfe_pct=max(managed_return, 1),
                mae_pct=min(managed_return, -1),
                score=88 - index,
                details_json={
                    "managed_exit": {
                        "exit_date": str(signal_date + timedelta(days=30 + index)),
                        "first_hit": None,
                        "exit_price": 10 * (1 + managed_return / 100),
                        "return_pct": managed_return,
                        "exit_reason": "TIME_EXIT",
                        "holding_days": 20,
                    },
                    "managed_return": managed_return,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                    "strategy_config_hash": config_hash,
                    "strategy_context": {
                        **weak_strategy_context(),
                        "lowvol_rank": 0.6,
                        "rps_fast": 80,
                        "rps_slow": rps_slow,
                        "sector_group": "先进制造",
                    },
                },
            )
        )
        for day in range(1, 22):
            trade_date = signal_date + timedelta(days=index + day)
            close = 9.4 if symbol == "889310" and day == 10 else 9.1 if symbol == "889310" and day >= 11 else 10.4
            low = 9.2 if symbol == "889310" and day == 10 else 8.9 if symbol == "889310" and day >= 11 else 10.2
            db.add(
                DailyBarRecord(
                    symbol=symbol,
                    trade_date=trade_date,
                    open=close,
                    high=close * 1.01,
                    low=low,
                    close=close,
                    volume=100_000,
                    amount=close * 100_000,
                    source="TEST",
                    trade_status="TRADING",
                    quality_status="VALID",
                    qfq_open=close,
                    qfq_high=close * 1.01,
                    qfq_low=low,
                    qfq_close=close,
                )
            )
    db.flush()

    result = StrategyResearchService(db).experiment_weak_exit_filter(anchor_start=date(2098, 1, 1))
    by_name = {item["name"]: item for item in result["experiments"]}

    assert result["experiment_family"] == "WEAK_EXIT_FILTER"
    assert by_name["baseline_current_config"]["sample_count"] == 2
    assert by_name["lowvol_045_075_rpsslow_80"]["sample_count"] == 1
    assert by_name["lowvol_045_075_rpsslow_80_loss5_break_5d_low"]["exit_reasons"][
        "LOSS5_BREAK_5D_LOW"
    ] == 1
    assert by_name["lowvol_045_075_rpsslow_80_loss5_break_5d_low"]["managed_average_return"] > -9.0
    capital = by_name["lowvol_045_075_rpsslow_80_loss5_break_5d_low"]["capital_replay"]
    assert capital["selected_sample_count"] == 1
    assert capital["rank_mode"] == "weak_default"
    assert capital["execution_mode"] == "hold_until_exit"
    assert capital["selected_metrics"]["managed_average_return"] > -9.0
    assert capital["opportunity_cost"]["status"] == "OPPORTUNITY_COST_SAMPLE_PENDING"
    assert "executed_replacement_quality" in capital
    assert capital["skipped_alpha"]["skipped_sample_count"] == 0
    assert "top_high_return_skipped" in capital["skipped_alpha"]
    variants = by_name["lowvol_045_075_rpsslow_80_loss5_break_5d_low"]["capital_replay_variants"]
    assert {item["rank_mode"] for item in variants} >= {"weak_default", "rps_slow_priority", "return_capture"}
    assert {
        item["execution_mode"] for item in variants
    } >= {
        "hold_until_exit",
        "replace_high_confidence",
        "replace_high_confidence_strict",
        "replace_cyclical_candidate_bucket",
        "replace_cyclical_capacity_bucket",
    }
    assert any(
        item["execution_mode"] == "replace_cyclical_capacity_bucket"
        and (item["max_positions"], item["daily_limit"]) == (6, 2)
        for item in variants
    )
    assert "skipped_alpha" in variants[0]
    assert "top_high_return_skipped" not in variants[0]["skipped_alpha"]
    best_capital = by_name["lowvol_045_075_rpsslow_80_loss5_break_5d_low"]["best_capital_replay"]
    assert best_capital["rank_mode"] in {item["rank_mode"] for item in variants}
    gate = by_name["lowvol_045_075_rpsslow_80_loss5_break_5d_low"]["research_gate"]
    assert gate["status"] == "RESEARCH_ONLY"
    assert "FILTER_SAMPLE_PENDING" in gate["blockers"]
    assert "CAPITAL_SAMPLE_PENDING" in gate["blockers"]
    assert "REPLACEMENT_SAMPLE_PENDING" in gate["blockers"]
    assert result["decision"]["status"] == "RESEARCH_ONLY"
    assert "FILTER_SAMPLE_PENDING" in result["decision"]["blockers"]
    assert "CAPITAL_SAMPLE_PENDING" in result["decision"]["blockers"]
    assert "REPLACEMENT_SAMPLE_PENDING" in result["decision"]["blockers"]


def test_strategy_research_trend_exit_replace_reports_release_and_replacement(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "TREND_PULLBACK"
    config_hash = engine.strategy_config_hash(key)
    base_date = date(2098, 1, 5)
    sample_specs = [
        ("889330", base_date, 82.0, 74.0, 0.30, -6.0, "TIME_EXIT", 82.0),
        ("889331", base_date, 83.0, 75.0, 0.31, -4.0, "TIME_EXIT", 81.0),
        ("889332", base_date, 84.0, 76.0, 0.32, -3.0, "TIME_EXIT", 80.0),
        ("889333", base_date + timedelta(days=1), 81.0, 73.0, 0.30, -5.0, "TIME_EXIT", 79.0),
        ("889334", base_date + timedelta(days=1), 80.0, 72.0, 0.29, -2.0, "TIME_EXIT", 78.0),
        ("889335", base_date + timedelta(days=12), 96.0, 92.0, 0.22, 8.0, "TAKE_PROFIT_1", 94.0),
        ("889336", base_date + timedelta(days=16), 95.0, 91.0, 0.24, 7.0, "TAKE_PROFIT_1", 93.0),
    ]
    for index, (
        symbol,
        signal_date,
        rps_fast,
        rps_slow,
        lowvol_rank,
        managed_return,
        exit_reason,
        score,
    ) in enumerate(sample_specs):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"trend-exit-replace-{symbol}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="HOT",
                filter_version=engine.VERSION,
                market_breadth_60=0.82,
                symbol=symbol,
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=35),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=managed_return,
                mfe_pct=max(managed_return, 2),
                mae_pct=min(managed_return, -2),
                score=score,
                details_json={
                    "managed_exit": {
                        "exit_date": str(signal_date + timedelta(days=20)),
                        "first_hit": None,
                        "exit_price": 10 * (1 + managed_return / 100),
                        "return_pct": managed_return,
                        "exit_reason": exit_reason,
                        "holding_days": 20 if exit_reason == "TIME_EXIT" else 12,
                    },
                    "managed_return": managed_return,
                    "managed_exit_reason": exit_reason,
                    "managed_holding_days": 20 if exit_reason == "TIME_EXIT" else 12,
                    "strategy_config_hash": config_hash,
                    "strategy_context": {
                        "route_regime": "HOT",
                        "sector_group": "科技成长",
                        "sector_state": "ROTATION",
                        "regime": "NEUTRAL",
                        "lowvol_rank": lowvol_rank,
                        "rps_fast": rps_fast,
                        "rps_slow": rps_slow,
                        "sector_strength": 0.62,
                        "market_breadth_60": 0.82,
                    },
                },
            )
        )
        for day in range(18):
            close = 10 * (1 + managed_return / 100 * min(day, 12) / 12)
            trade_date = signal_date + timedelta(days=day)
            db.add(
                DailyBarRecord(
                    symbol=symbol,
                    trade_date=trade_date,
                    open=close,
                    high=close * 1.01,
                    low=close * 0.99,
                    close=close,
                    volume=100_000 + index,
                    amount=close * 100_000,
                    source="TEST",
                    trade_status="TRADING",
                    quality_status="VALID",
                    qfq_open=close,
                    qfq_high=close * 1.01,
                    qfq_low=close * 0.99,
                    qfq_close=close,
                )
            )
    db.flush()

    service = StrategyResearchService(db)
    result = service.experiment_trend_exit_replace(anchor_start=date(2098, 1, 1))
    experiments = {item["name"]: item for item in result["experiments"]}

    assert result["experiment_family"] == "TREND_EXIT_REPLACE"
    assert result["sample_count"] == 7
    early = experiments["early_review_time_loss"]["capital_replay"]
    replace = experiments["replace_time_loss_with_stronger_candidate"]["capital_replay"]
    replace_losing = experiments["replace_losing_holding_candidate"]["capital_replay"]
    replace_deep_loss = experiments["replace_deep_loss_mature_holding_candidate"]["capital_replay"]
    replace_visible = experiments["replace_visible_quality_advantage"]["capital_replay"]
    replace_mild_fast = experiments["replace_mild_fast_delta_bucket"]["capital_replay"]
    assert early["early_release_quality"]["event_count"] >= 1
    assert replace["executed_replacement_quality"]["event_count"] >= 1
    assert replace["executed_replacement_quality"]["replacement_comparable_event_count"] >= 1
    assert replace_losing["executed_replacement_quality"]["event_count"] >= 1
    assert replace_deep_loss["executed_replacement_quality"]["event_count"] >= 1
    assert replace_visible["executed_replacement_quality"]["event_count"] >= 1
    assert replace_visible["executed_replacement_quality"]["replacement_comparable_event_count"] >= 1
    assert replace_mild_fast["execution_mode"] == "replace_mild_fast_delta_bucket"
    assert replace["selected_sample_count"] >= experiments["hold_until_exit"]["capital_replay"]["selected_sample_count"]
    assert experiments["replace_time_loss_with_stronger_candidate"]["research_gate"]["status"] == "RESEARCH_ONLY"
    assert result["decision"]["status"] == "RESEARCH_ONLY"


def test_weak_exit_filter_replacement_quality_reports_helpful_events(db):
    service = StrategyResearchService(db)
    candidate = StrategyResearchSampleRecord(
        sample_id="weak-exit-filter-replacement-candidate",
        strategy_key="WEAK_SUPPORT_RECLAIM",
        strategy_version="2026.10",
        strategy_family="WEAK_SUPPORT_RECLAIM",
        route_regime="WEAK",
        filter_version="2026.10",
        symbol="889320",
        signal_date=date(2098, 2, 1),
        mature_date=date(2098, 3, 1),
        source_type="HISTORICAL_REPLAY",
        reference_price=10,
        return_20d=8,
        mfe_pct=10,
        mae_pct=-2,
        score=91,
        details_json={
            "strategy_context": {
                "route_regime": "WEAK",
                "sector_group": "先进制造",
                "lowvol_rank": 0.58,
                "rps_slow": 88,
            }
        },
    )
    held = {
        "sample_id": "weak-exit-filter-replacement-held",
        "symbol": "889321",
        "signal_date": date(2098, 1, 25),
        "exit_date": date(2098, 2, 15),
        "score": 80,
        "reference_price": 10,
        "managed_return": -3.0,
        "exit_reason": "STOP_LOSS",
        "holding_days": 8,
        "strategy_context": {"sector_group": "科技成长", "lowvol_rank": 0.72},
    }
    db.add(
        DailyBarRecord(
            symbol="889321",
            trade_date=date(2098, 2, 1),
            open=9.5,
            high=9.6,
            low=9.4,
            close=9.5,
            volume=100_000,
            amount=950_000,
            source="TEST",
            trade_status="TRADING",
            quality_status="VALID",
            qfq_open=9.5,
            qfq_high=9.6,
            qfq_low=9.4,
            qfq_close=9.5,
        )
    )
    db.flush()

    event = service._weak_exit_filter_replacement_event(
        candidate,
        {"return_pct": 7.0, "exit_reason": "TAKE_PROFIT_1", "holding_days": 12},
        held,
    )
    quality = service._weak_exit_filter_replacement_quality([event])

    assert event["advantage"] == 10.0
    assert event["against_replacement_return"] == pytest.approx(-5.0)
    assert event["replacement_advantage"] == pytest.approx(12.0)
    assert event["candidate_strategy_context"]["sector_group"] == "先进制造"
    assert event["against_strategy_context"]["lowvol_rank"] == 0.72
    assert quality["replace_helpful_count"] == 1
    assert quality["replacement_helpful_count"] == 1
    assert quality["average_replacement_advantage"] == pytest.approx(12.0)
    assert quality["top_helpful"][0]["candidate_symbol"] == "889320"
    splits = quality["visible_feature_splits"]
    assert splits["minimum_events"] == 1
    assert any(
        item["dimension"] == "candidate_sector_group" and item["key"] == "先进制造"
        for item in splits["top_positive"]
    )
    assert any(
        item["dimension"] == "sector_group_pair" and item["key"] == "科技成长->先进制造"
        for item in splits["top_positive"]
    )
    assert any(
        item["dimension"] == "lowvol_delta_bucket" and item["key"] == "-3_3"
        for item in splits["top_positive"]
    )

    compact_quality = service._weak_exit_filter_replacement_quality([event], include_examples=False)
    assert compact_quality["replace_helpful_count"] == 1
    assert "top_helpful" not in compact_quality
    assert compact_quality["visible_feature_splits"]["top_positive"]
    assert quality["replace_helpful_rate"] == 100
    assert quality["average_advantage"] == 10.0


def test_strategy_research_filters_trend_samples_by_current_research_rule(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "TREND_PULLBACK"
    contexts = [
        {"route_regime": "HOT", "sector_group": "科技成长", "lowvol_rank": 0.3, "rps_fast": 80, "rps_slow": 80},
        {"route_regime": "HOT", "sector_group": "科技成长", "lowvol_rank": 0.5, "rps_fast": 80, "rps_slow": 80},
        {"route_regime": "HOT", "sector_group": "消费服务", "lowvol_rank": 0.3, "rps_fast": 80, "rps_slow": 80},
        {"route_regime": "HOT", "sector_group": "科技成长", "lowvol_rank": 0.3, "rps_fast": 69.9, "rps_slow": 80},
    ]
    for index, context in enumerate(contexts):
        return_20d = 8.0 if index == 0 else -6.0
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"trend-current-rule-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="HOT",
                filter_version=engine.VERSION,
                market_breadth_60=0.8,
                symbol=f"88940{index}",
                signal_date=date(2098, 1, 5 + index),
                mature_date=date(2098, 2, 5 + index),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=return_20d,
                mfe_pct=max(return_20d, 0),
                mae_pct=min(return_20d, 0),
                score=85,
                details_json={
                    "managed_return": return_20d,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                    "strategy_config_hash": engine.strategy_config_hash(key),
                    "strategy_context": context,
                },
            )
        )
    db.flush()

    row = next(item for item in ResearchWorkspaceService(db).strategy_research() if item["strategy_key"] == key)

    assert row["replay_sample_count"] == 1
    assert row["average_return_20d"] == 8.0
    assert row["replay_metrics"]["managed_average_return"] == 8.0
