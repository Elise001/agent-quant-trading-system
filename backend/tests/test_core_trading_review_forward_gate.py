from datetime import date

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
def isolated_forward_gate_tables(db):
    db.execute(delete(RecommendationOutcomeRecord))
    db.execute(delete(TradeThesisRecord))
    db.execute(delete(StrategyResearchSampleRecord))
    db.execute(delete(StrategyVersionRecord))
    db.flush()


def thesis(
    thesis_id: str,
    symbol: str = "009901",
    sector: str = "测试板块",
    strategy_key: str = "TREND_PULLBACK",
) -> TradeThesisRecord:
    return TradeThesisRecord(
        thesis_id=thesis_id,
        symbol=symbol,
        name="测试股票",
        sector=sector,
        origin="DAILY_PLAN",
        strategy_key=strategy_key,
        strategy_version="test",
        signal_date=date(2098, 1, 2),
        status="TRIGGERABLE",
        score=80,
        reference_price=10,
        entry_low=9.8,
        entry_high=10.2,
        stop_loss=9.2,
        take_profit_1=11,
        take_profit_2=12,
        max_holding_days=20,
        valid_until=date(2098, 1, 10),
        reasons_json=[],
        counter_evidence_json=[],
        features_json={},
    )


def test_review_syncs_forward_gate_pending_to_current_strategy_versions(db):
    DailyPlanService(db).seed_strategies()

    result = ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == "TREND_PULLBACK",
            StrategyVersionRecord.version == StrategyEngine().VERSION,
        )
    )

    assert result["updated"] >= 1
    assert version is not None
    assert version.backtest_json["forward_gate"]["status"] == "FORWARD_SAMPLE_PENDING"


def test_review_syncs_forward_gate_to_manual_review_when_forward_quality_passes(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    strategy_key = "FORWARD_PASS_STRATEGY"
    db.add(
        StrategyVersionRecord(
            strategy_key=strategy_key,
            version=engine_version,
            name="前向通过测试策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={},
            source_note="test",
            effective_from=date(2090, 1, 1),
        )
    )
    for index in range(20):
        item = thesis(f"forward-quality-{index}", symbol=f"55{index:04d}")
        item.strategy_key = strategy_key
        item.strategy_version = engine_version
        item.strategy_family = strategy_key
        item.route_regime = "WEAK"
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=3,
                mfe_pct=6,
                mae_pct=-2,
                maturity_status="MATURE",
                details_json={"managed_return": 2.5},
            )
        )
    paper = thesis("forward-quality-paper", symbol="559999")
    paper.origin = "PAPER_OBSERVATION"
    paper.status = "PAPER_BLOCKED"
    paper.strategy_key = strategy_key
    paper.strategy_version = engine_version
    paper.strategy_family = strategy_key
    paper.route_regime = "WEAK"
    db.add(paper)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=paper.thesis_id,
            return_20d=4,
            mfe_pct=7,
            mae_pct=-1,
            maturity_status="MATURE",
            details_json={"managed_return": 3.5},
        )
    )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine_version,
        )
    )

    assert version.backtest_json["forward_gate"]["status"] == "MANUAL_REVIEW_REQUIRED"
    assert version.backtest_json["forward_gate"]["mature"] >= 20
    assert version.backtest_json["forward_gate"]["official_mature"] >= 20
    assert version.backtest_json["forward_gate"]["official_win_rate_20d"] == 100
    assert version.backtest_json["forward_gate"]["official_managed_win_rate"] == 100
    assert version.backtest_json["forward_gate"]["official_managed_average_return"] == 2.5
    breakdown = version.backtest_json["forward_gate"]["origin_breakdown"]
    assert breakdown["DAILY_PLAN"]["mature"] >= 20
    assert breakdown["DAILY_PLAN"]["managed_win_rate"] == 100
    assert breakdown["PAPER_OBSERVATION"]["mature"] >= 1
    assert breakdown["PAPER_OBSERVATION"]["average_return_20d"] == 4
    assert breakdown["PAPER_OBSERVATION"]["managed_average_return"] == 3.5


def test_review_forward_gate_rejects_good_20d_when_managed_path_fails(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    strategy_key = "FORWARD_PATH_FAIL_STRATEGY"
    db.add(
        StrategyVersionRecord(
            strategy_key=strategy_key,
            version=engine_version,
            name="前向路径失败测试策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={},
            source_note="test",
            effective_from=date(2090, 1, 1),
        )
    )
    for index in range(20):
        item = thesis(f"forward-managed-fail-{index}", symbol=f"56{index:04d}")
        item.strategy_key = strategy_key
        item.strategy_version = engine_version
        item.strategy_family = strategy_key
        item.route_regime = "WEAK"
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=5,
                mfe_pct=8,
                mae_pct=-3,
                maturity_status="MATURE",
                details_json={"managed_return": -1.0},
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine_version,
        )
    )

    gate = version.backtest_json["forward_gate"]
    assert gate["status"] == "FORWARD_QUALITY_FAILED"
    assert gate["official_win_rate_20d"] == 100
    assert gate["official_managed_win_rate"] == 0
    assert gate["official_managed_average_return"] == -1


def test_review_forward_gate_accepts_managed_path_when_20d_window_fails(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    strategy_key = "FORWARD_PATH_PASS_STRATEGY"
    db.add(
        StrategyVersionRecord(
            strategy_key=strategy_key,
            version=engine_version,
            name="前向路径优先测试策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={},
            source_note="test",
            effective_from=date(2090, 1, 1),
        )
    )
    for index in range(20):
        item = thesis(f"forward-path-first-{index}", symbol=f"58{index:04d}")
        item.strategy_key = strategy_key
        item.strategy_version = engine_version
        item.strategy_family = strategy_key
        item.route_regime = "WEAK"
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=-3,
                mfe_pct=8,
                mae_pct=-4,
                maturity_status="MATURE",
                details_json={"managed_return": 2.0, "managed_exit_reason": "TAKE_PROFIT_1"},
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine_version,
        )
    )

    gate = version.backtest_json["forward_gate"]
    assert gate["status"] == "MANUAL_REVIEW_REQUIRED"
    assert gate["official_win_rate_20d"] == 0
    assert gate["official_average_return_20d"] == -3
    assert gate["official_managed_win_rate"] == 100
    assert gate["official_managed_average_return"] == 2


def test_review_sync_paper_samples_do_not_unlock_forward_gate(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    strategy_key = "FORWARD_PAPER_ONLY_STRATEGY"
    db.add(
        StrategyVersionRecord(
            strategy_key=strategy_key,
            version=engine_version,
            name="纸面前向测试策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={},
            source_note="test",
            effective_from=date(2090, 1, 1),
        )
    )
    for index in range(20):
        item = thesis(f"forward-paper-only-{index}", symbol=f"57{index:04d}")
        item.origin = "PAPER_OBSERVATION"
        item.status = "PAPER_BLOCKED"
        item.strategy_key = strategy_key
        item.strategy_version = engine_version
        item.strategy_family = strategy_key
        item.route_regime = "WEAK"
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=8,
                mfe_pct=10,
                mae_pct=-2,
                maturity_status="MATURE",
                details_json={},
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine_version,
        )
    )

    assert version.backtest_json["forward_gate"]["status"] == "FORWARD_SAMPLE_PENDING"
    assert version.backtest_json["forward_gate"]["mature"] >= 20
    assert version.backtest_json["forward_gate"]["official_mature"] == 0
    assert version.backtest_json["forward_gate"]["origin_breakdown"]["PAPER_OBSERVATION"]["mature"] >= 20


def test_review_forward_gate_records_pending_official_samples(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    strategy_key = "FORWARD_PENDING_OFFICIAL_STRATEGY"
    db.add(
        StrategyVersionRecord(
            strategy_key=strategy_key,
            version=engine_version,
            name="在途前向测试策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={},
            source_note="test",
            effective_from=date(2090, 1, 1),
        )
    )
    item = thesis("forward-pending-official-sample", symbol="579990")
    item.strategy_key = strategy_key
    item.strategy_version = engine_version
    item.strategy_family = strategy_key
    item.route_regime = "WEAK"
    item.origin = "DAILY_PLAN"
    item.status = "TRIGGERABLE"
    item.signal_date = date(2090, 1, 1)
    item.max_holding_days = 20
    item.features_json = {
        "forward_validation_eligible": True,
        "strategy_config_hash": "custom-forward-test",
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_1d=1.0,
            mfe_pct=2.0,
            mae_pct=-1.0,
            maturity_status="PENDING",
            details_json={
                "managed_return": 1.0,
                "managed_exit_reason": "PENDING",
                "managed_holding_days": 1,
            },
        )
    )
    db.flush()

    ReviewService(db).sync_forward_gate()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine_version,
        )
    )
    gate = version.backtest_json["forward_gate"]

    assert gate["status"] == "FORWARD_SAMPLE_PENDING"
    assert gate["official_managed_mature"] is None
    assert gate["pending_official_forward"]["count"] == 1
    assert gate["pending_official_forward"]["positive"] == 1
    assert gate["pending_official_forward"]["samples"][0]["state"] == "PATH_POSITIVE"


def test_review_sync_historical_daily_plan_samples_do_not_unlock_forward_gate(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    strategy_key = "FORWARD_HISTORICAL_REPLAY_STRATEGY"
    db.add(
        StrategyVersionRecord(
            strategy_key=strategy_key,
            version=engine_version,
            name="历史补跑前向测试策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={},
            source_note="test",
            effective_from=date(2090, 1, 1),
        )
    )
    for index in range(20):
        item = thesis(f"forward-historical-replay-{index}", symbol=f"59{index:04d}")
        item.strategy_key = strategy_key
        item.strategy_version = engine_version
        item.strategy_family = strategy_key
        item.features_json = {
            **(item.features_json or {}),
            "forward_validation_eligible": False,
            "forward_validation_source": "HISTORICAL_PLAN_REPLAY",
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=8,
                mfe_pct=10,
                mae_pct=-2,
                maturity_status="MATURE",
                details_json={"managed_return": 6},
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine_version,
        )
    )

    gate = version.backtest_json["forward_gate"]
    assert gate["status"] == "FORWARD_SAMPLE_PENDING"
    assert gate["mature"] == 20
    assert gate["official_mature"] == 0
    assert gate["official_managed_mature"] == 0
    assert gate["origin_breakdown"]["DAILY_PLAN"]["managed_average_return"] == 6


def test_review_sync_ignores_legacy_strategy_hash_forward_samples(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    strategy_key = "TREND_PULLBACK"
    db.execute(
        delete(RecommendationOutcomeRecord).where(
            RecommendationOutcomeRecord.thesis_id.in_(
                select(TradeThesisRecord.thesis_id).where(
                    TradeThesisRecord.strategy_key == strategy_key,
                    TradeThesisRecord.strategy_version == engine_version,
                )
            )
        )
    )
    db.execute(
        delete(TradeThesisRecord).where(
            TradeThesisRecord.strategy_key == strategy_key,
            TradeThesisRecord.strategy_version == engine_version,
        )
    )
    for index in range(20):
        item = thesis(f"legacy-forward-hash-{index}", symbol=f"88{index:04d}", strategy_key=strategy_key)
        item.strategy_version = engine_version
        item.strategy_family = strategy_key
        item.origin = "DAILY_PLAN"
        item.status = "WAITING"
        item.features_json = {
            "forward_validation_eligible": True,
            "forward_validation_source": "LIVE_DAILY_PLAN",
            "strategy_config_hash": "legacy-strategy-hash",
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=8,
                mfe_pct=10,
                mae_pct=-2,
                maturity_status="MATURE",
                details_json={"managed_return": 6, "managed_exit_reason": "TAKE_PROFIT_1"},
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine_version,
        )
    )

    gate = version.backtest_json["forward_gate"]
    assert gate["status"] == "FORWARD_SAMPLE_PENDING"
    assert gate["official_managed_mature"] in {None, 0}
