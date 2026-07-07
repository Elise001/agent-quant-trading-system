from datetime import date, timedelta

import pytest
from sqlalchemy import delete, select

from app.db.models import (
    RecommendationOutcomeRecord,
    StrategyResearchSampleRecord,
    StrategyVersionRecord,
    TradeThesisRecord,
)
from app.services.daily_plan_service import DailyPlanService
from app.services.review_service import ReviewService
from app.services.strategy_engine import StrategyEngine


@pytest.fixture(autouse=True)
def isolated_walk_forward_gate_tables(db):
    db.execute(delete(RecommendationOutcomeRecord))
    db.execute(delete(TradeThesisRecord))
    db.execute(delete(StrategyResearchSampleRecord))
    db.execute(delete(StrategyVersionRecord))
    db.flush()


def hot_strategy_context() -> dict:
    return {
        "route_regime": "HOT",
        "market_breadth_60": 0.8,
        "sector_group": "科技成长",
        "lowvol_rank": 0.3,
        "rps_fast": 80,
        "rps_slow": 80,
    }


def weak_strategy_context() -> dict:
    return {
        "route_regime": "WEAK",
        "market_breadth_60": 0.36,
        "lowvol_rank": 0.7,
        "rps_fast": 80,
        "rps_slow": 80,
    }


def test_review_syncs_walk_forward_gate_from_recent_replay_samples(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    anchors = [date(2090, 1, 1), date(2090, 2, 1), date(2090, 3, 1)]
    for index in range(60):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"walk-forward-pass-{index}",
                strategy_key="TREND_PULLBACK",
                strategy_version=engine_version,
                strategy_family="TREND_PULLBACK",
                route_regime="HOT",
                filter_version=engine_version,
                symbol=f"44{index:04d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=2,
                mfe_pct=5,
                mae_pct=-2,
                score=70,
                details_json={
                    "managed_return": 1.5,
                    "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"),
                    "strategy_context": hot_strategy_context(),
                },
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == "TREND_PULLBACK",
            StrategyVersionRecord.version == engine_version,
        )
    )

    assert version.backtest_json["walk_forward_gate"]["status"] == "MANUAL_REVIEW_REQUIRED"
    assert version.backtest_json["walk_forward_gate"]["sample_count"] >= 60
    assert version.backtest_json["walk_forward_gate"]["managed_sample_count"] >= 60
    assert version.backtest_json["walk_forward_gate"]["managed_win_rate"] == 100


def test_walk_forward_gate_expands_recent_anchors_until_minimum_samples(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    anchors = [date(2090, month, 1) for month in range(1, 7)]
    for index in range(60):
        anchor = anchors[index // 10]
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"walk-forward-expanded-{index}",
                strategy_key="TREND_PULLBACK",
                strategy_version=engine_version,
                strategy_family="TREND_PULLBACK",
                route_regime="HOT",
                filter_version=engine_version,
                symbol=f"43{index:04d}",
                signal_date=anchor,
                mature_date=anchor + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=2,
                mfe_pct=5,
                mae_pct=-2,
                score=70,
                details_json={
                    "managed_return": 1.5,
                    "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"),
                    "strategy_context": hot_strategy_context(),
                },
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == "TREND_PULLBACK",
            StrategyVersionRecord.version == engine_version,
        )
    )

    gate = version.backtest_json["walk_forward_gate"]
    assert gate["status"] == "MANUAL_REVIEW_REQUIRED"
    assert gate["recent_anchor_count"] == 6
    assert gate["recent_anchors"] == [anchor.isoformat() for anchor in anchors]
    assert gate["managed_sample_count"] == 60


def test_walk_forward_gate_rejects_good_20d_when_managed_path_fails(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    anchors = [date(2191, 1, 1), date(2191, 2, 1), date(2191, 3, 1)]
    for index in range(60):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"walk-forward-managed-fail-{index}",
                strategy_key="TREND_PULLBACK",
                strategy_version=engine_version,
                strategy_family="TREND_PULLBACK",
                route_regime="HOT",
                filter_version=engine_version,
                symbol=f"45{index:04d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=3,
                mfe_pct=6,
                mae_pct=-2,
                score=70,
                details_json={
                    "managed_return": -1.0,
                    "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"),
                    "strategy_context": hot_strategy_context(),
                },
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == "TREND_PULLBACK",
            StrategyVersionRecord.version == engine_version,
        )
    )

    gate = version.backtest_json["walk_forward_gate"]
    assert gate["status"] == "WALK_FORWARD_QUALITY_FAILED"
    assert gate["win_rate_20d"] == 100
    assert gate["managed_win_rate"] == 0
    assert gate["managed_average_return"] == -1


def test_walk_forward_gate_accepts_managed_path_when_20d_window_fails(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    anchors = [date(2192, 1, 1), date(2192, 2, 1), date(2192, 3, 1)]
    for index in range(60):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"walk-forward-path-first-{index}",
                strategy_key="TREND_PULLBACK",
                strategy_version=engine_version,
                strategy_family="TREND_PULLBACK",
                route_regime="HOT",
                filter_version=engine_version,
                symbol=f"46{index:04d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=-2,
                mfe_pct=6,
                mae_pct=-3,
                score=70,
                details_json={
                    "managed_return": 1.5,
                    "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"),
                    "strategy_context": hot_strategy_context(),
                },
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == "TREND_PULLBACK",
            StrategyVersionRecord.version == engine_version,
        )
    )

    gate = version.backtest_json["walk_forward_gate"]
    assert gate["status"] == "MANUAL_REVIEW_REQUIRED"
    assert gate["win_rate_20d"] == 0
    assert gate["average_return_20d"] == -2
    assert gate["managed_win_rate"] == 100
    assert gate["managed_average_return"] == 1.5


def test_walk_forward_gate_filters_replay_samples_by_current_strategy_rule(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "WEAK_SUPPORT_RECLAIM"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    anchors = [date(2193, 1, 1), date(2193, 2, 1), date(2193, 3, 1)]
    for index in range(60):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"walk-forward-current-rule-weak-pass-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=0.36,
                symbol=f"47{index:04d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=2,
                mfe_pct=5,
                mae_pct=-2,
                score=70,
                details_json={
                    "managed_return": 1.5,
                    "strategy_config_hash": engine.strategy_config_hash(key),
                    "strategy_context": weak_strategy_context(),
                },
            )
        )
    polluted_context = {**weak_strategy_context(), "rps_fast": 10}
    for index in range(20):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"walk-forward-current-rule-weak-polluted-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=0.36,
                symbol=f"48{index:04d}",
                signal_date=date(2193, 4, 1),
                mature_date=date(2193, 5, 1),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=-9,
                mfe_pct=1,
                mae_pct=-10,
                score=60,
                details_json={
                    "managed_return": -9,
                    "strategy_config_hash": engine.strategy_config_hash(key),
                    "strategy_context": polluted_context,
                },
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == key,
            StrategyVersionRecord.version == engine.VERSION,
        )
    )

    gate = version.backtest_json["walk_forward_gate"]
    assert gate["status"] == "MANUAL_REVIEW_REQUIRED"
    assert gate["managed_sample_count"] == 60
    assert gate["managed_win_rate"] == 100
    assert gate["average_return_20d"] == 2
