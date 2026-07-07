from datetime import date, timedelta

import pytest
from sqlalchemy import delete

from app.db.models import StrategyResearchSampleRecord
from app.services.daily_plan_service import DailyPlanService
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.strategy_engine import StrategyEngine


@pytest.fixture(autouse=True)
def isolated_sample_factor_tables(db):
    engine = StrategyEngine()
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key.in_(["WEAK_SUPPORT_RECLAIM", "TREND_PULLBACK"]),
        )
    )
    db.flush()


def weak_strategy_context() -> dict:
    return {
        "route_regime": "WEAK",
        "market_breadth_60": 0.36,
        "lowvol_rank": 0.7,
        "rps_fast": 80,
        "rps_slow": 80,
    }


def test_sample_factor_audit_filters_current_config_and_buckets_signal_factors(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "TREND_PULLBACK"
    samples = [
        *[(0.20, 88, 8.0, date(2098, 1, 5 + index)) for index in range(8)],
        *[(0.22, 88, 6.0, date(2098, 4, 5 + index)) for index in range(8)],
        *[(0.20, 92, 9.0, date(2098, 7, 5 + index)) for index in range(8)],
        (0.24, 72, 30.0, date(2098, 7, 5)),
        (0.50, 95, -12.0, date(2098, 8, 5)),
    ]
    for index, (lowvol_rank, rps_fast, return_20d, signal_date) in enumerate(samples):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"sample-factor-audit-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="HOT",
                filter_version=engine.VERSION,
                market_breadth_60=0.8,
                symbol=f"88960{index}",
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=31),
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
                    "strategy_context": {
                        "route_regime": "HOT",
                        "sector_group": "科技成长",
                        "lowvol_rank": lowvol_rank,
                        "rps_fast": rps_fast,
                        "rps_slow": 88,
                        "market_breadth_60": 0.8,
                    },
                },
            )
        )
    db.flush()

    result = ResearchWorkspaceService(db).sample_factor_audit(
        anchor_start=date(2098, 1, 1),
        minimum_samples=1,
    )
    row = next(item for item in result["results"] if item["strategy_key"] == key)
    factor_map = {item["factor"]: item for item in row["factor_segments"]}
    rps_buckets = {item["bucket"]: item for item in factor_map["rps_fast"]["buckets"]}

    assert result["experiment_family"] == "SAMPLE_FACTOR_AUDIT"
    assert row["raw_sample_count"] == 26
    assert row["current_config_sample_count"] == 25
    assert row["filtered_out_by_current_config"] == 1
    assert row["metrics"]["managed_sample_count"] == 25
    assert rps_buckets["70..80"]["metrics"]["managed_average_return"] == 30.0
    assert rps_buckets["80..90"]["period_slices"]["status"] == "FACTOR_STABILITY_PASSED"
    assert rps_buckets["80..90"]["period_slices"]["included_period_count"] == 2
    assert rps_buckets["80..90"]["period_slices"]["passed_period_count"] == 2
    assert rps_buckets["90..inf"]["sample_count"] == 8
    assert rps_buckets["90..inf"]["period_slices"]["status"] == "FACTOR_STABILITY_SAMPLE_PENDING"
    assert 0 < row["capital_replay"]["selected_sample_count"] <= row["current_config_sample_count"]


def test_sample_factor_audit_reports_weak_factor_combinations(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "WEAK_SUPPORT_RECLAIM"
    samples = [
        *[(date(2098, 1, 5 + index), 0.60, 75, 0.42, 4.0) for index in range(8)],
        *[(date(2098, 4, 5 + index), 0.62, 76, 0.44, 3.0) for index in range(8)],
        (date(2098, 5, 20), 0.60, 75, 0.72, 2.0),
    ]
    for index, (signal_date, lowvol_rank, rps_slow, sector_strength, return_20d) in enumerate(samples):
        context = {
            **weak_strategy_context(),
            "lowvol_rank": lowvol_rank,
            "rps_fast": 66,
            "rps_slow": rps_slow,
            "sector_strength": sector_strength,
        }
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"weak-factor-combo-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=0.36,
                symbol=f"88970{index}",
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=31),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=return_20d,
                mfe_pct=max(return_20d, 0),
                mae_pct=min(return_20d, 0),
                score=82,
                details_json={
                    "managed_return": return_20d,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                    "strategy_config_hash": engine.strategy_config_hash(key),
                    "strategy_context": context,
                },
            )
        )
    db.add(
        StrategyResearchSampleRecord(
            sample_id="weak-factor-combo-old-config",
            strategy_key=key,
            strategy_version=engine.VERSION,
            strategy_family=key,
            route_regime="WEAK",
            filter_version=engine.VERSION,
            market_breadth_60=0.36,
            symbol="889799",
            signal_date=date(2098, 6, 1),
            mature_date=date(2098, 7, 2),
            source_type="HISTORICAL_REPLAY",
            reference_price=10,
            return_20d=20.0,
            mfe_pct=20.0,
            mae_pct=0.0,
            score=95,
            details_json={
                "managed_return": 20.0,
                "managed_exit_reason": "TAKE_PROFIT",
                "managed_holding_days": 8,
                "strategy_config_hash": "old-config",
                "strategy_context": {
                    **weak_strategy_context(),
                    "lowvol_rank": 0.60,
                    "rps_fast": 66,
                    "rps_slow": 75,
                    "sector_strength": 0.42,
                },
            },
        )
    )
    db.flush()

    result = ResearchWorkspaceService(db).sample_factor_audit(
        anchor_start=date(2098, 1, 1),
        minimum_samples=1,
    )
    row = next(item for item in result["results"] if item["strategy_key"] == key)
    factor_map = {item["factor"]: item for item in row["factor_segments"]}
    sector_buckets = {item["bucket"]: item for item in factor_map["sector_strength"]["buckets"]}
    combinations = {item["key"]: item for item in row["factor_combinations"]}

    assert row["raw_sample_count"] == 18
    assert row["current_config_sample_count"] == 17
    assert combinations["weak_rps_slow_70_80"]["sample_count"] == 17
    assert combinations["weak_lowvol_55_70"]["sample_count"] == 17
    assert combinations["weak_sector_strength_35_50"]["sample_count"] == 16
    assert combinations["weak_rpsslow_70_90_lowvol_55_70"]["sample_count"] == 17
    assert combinations["weak_rpsslow_ge70_lowvol_55_70_sector_35_50"]["sample_count"] == 16
    gate = combinations["weak_rpsslow_ge70_lowvol_55_70_sector_35_50"]["research_gate"]
    assert gate["status"] == "RESEARCH_ONLY"
    assert "CAPITAL_SAMPLE_PENDING" in gate["hard_blockers"]
    assert "COMBO_SAMPLE_PENDING" in gate["blockers"]
    assert "REPLACEMENT_SAMPLE_PENDING" in gate["blockers"]
    assert (
        combinations["weak_rpsslow_ge70_lowvol_55_70_sector_35_50"]["period_slices"]["status"]
        == "FACTOR_STABILITY_PASSED"
    )
    assert (
        combinations["weak_rpsslow_ge70_lowvol_55_70_sector_35_50"]["recent_anchor_coverage"]["status"]
        == "RECENT_ANCHOR_SAMPLE_PENDING"
    )
    assert (
        combinations["weak_rpsslow_ge70_lowvol_55_70_sector_35_50"]["recent_anchor_coverage"]["coverage_rate"]
        == pytest.approx(66.66666666666666)
    )
    assert (
        sector_buckets["0.35..0.5"]["recent_anchor_coverage"]["recent_sample_count"]
        == 2
    )
    assert combinations["weak_rpsslow_ge70_lowvol_55_70_sector_35_50"]["capital_replay"][
        "selected_sample_count"
    ] > 0


def test_sample_factor_combo_research_gate_marks_expand_priority(db):
    service = ResearchWorkspaceService(db)

    gate = service._sample_factor_combo_research_gate(
        sample_count=26,
        anchor_count=14,
        symbol_count=26,
        metrics={
            "win_rate_20d": 73.0,
            "average_return_20d": 5.6,
            "managed_win_rate": 69.2,
            "managed_average_return": 3.7,
        },
        period_slices={"status": "FACTOR_STABILITY_PASSED"},
        recent_anchor_coverage={"status": "RECENT_ANCHOR_SAMPLE_PENDING"},
        capital_gate={"status": "PASSED"},
        replacement_gate={"status": "REPLACEMENT_SAMPLE_PENDING"},
    )

    assert gate["status"] == "EXPAND_PRIORITY"
    assert gate["gate_tier"] == "EXPANSION_CANDIDATE"
    assert gate["next_action"] == "EXPAND_REPLACEMENT_AND_RECENT_ANCHOR_SAMPLES"
    assert gate["hard_blockers"] == []
    assert gate["expansion_blockers"] == [
        "COMBO_SAMPLE_PENDING",
        "COMBO_SYMBOL_PENDING",
        "RECENT_ANCHOR_SAMPLE_PENDING",
        "REPLACEMENT_SAMPLE_PENDING",
    ]


def test_sample_factor_combo_research_gate_tiers_recent_coverage_with_extended_window(db):
    service = ResearchWorkspaceService(db)

    gate = service._sample_factor_combo_research_gate(
        sample_count=61,
        anchor_count=14,
        symbol_count=31,
        metrics={
            "average_return_20d": 5.6,
            "managed_win_rate": 69.2,
            "managed_average_return": 3.7,
        },
        period_slices={"status": "FACTOR_STABILITY_PASSED"},
        recent_anchor_coverage={
            "status": "RECENT_ANCHOR_FAILED",
            "coverage_status": "RECENT_COVERAGE_FAILED",
            "quality_status": "RECENT_QUALITY_SAMPLE_PENDING",
            "extended_windows": [{"anchor_count": 6, "status": "RECENT_EXTENDED_PASSED"}],
        },
        capital_gate={"status": "PASSED"},
        replacement_gate={"status": "REPLACEMENT_SAMPLE_PENDING"},
        regime_slices={"status": "REGIME_STABILITY_PASSED"},
    )

    assert gate["status"] == "EXPAND_PRIORITY"
    assert gate["gate_tier"] == "EXPANSION_CANDIDATE"
    assert gate["next_action"] == "EXPAND_REPLACEMENT_AND_RECENT_ANCHOR_SAMPLES"
    assert gate["hard_blockers"] == []
    assert "RECENT_ANCHOR_COVERAGE_PENDING" in gate["expansion_blockers"]
    assert gate["regime_stability"] == "REGIME_STABILITY_PASSED"
    assert gate["recent_anchor_resolution"]["status"] == "EXTENDED_WINDOW_EXPAND_PRIORITY"
    assert gate["recent_anchor_resolution"]["extended_anchor_count"] == 6


def test_sample_factor_combo_research_gate_keeps_recent_quality_failure_hard(db):
    service = ResearchWorkspaceService(db)

    gate = service._sample_factor_combo_research_gate(
        sample_count=61,
        anchor_count=14,
        symbol_count=31,
        metrics={
            "average_return_20d": 5.6,
            "managed_win_rate": 69.2,
            "managed_average_return": 3.7,
        },
        period_slices={"status": "FACTOR_STABILITY_PASSED"},
        recent_anchor_coverage={
            "status": "RECENT_ANCHOR_FAILED",
            "coverage_status": "RECENT_COVERAGE_PASSED",
            "quality_status": "RECENT_QUALITY_FAILED",
            "extended_windows": [{"anchor_count": 6, "status": "RECENT_EXTENDED_PASSED"}],
        },
        capital_gate={"status": "PASSED"},
        replacement_gate={"status": "PASSED"},
    )

    assert gate["status"] == "RESEARCH_ONLY"
    assert gate["gate_tier"] == "STABILITY_REWORK_REQUIRED"
    assert gate["next_action"] == "RECHECK_MARKET_STATE_STABILITY_AND_ROUTE_FILTERS"
    assert "RECENT_ANCHOR_FAILED" in gate["hard_blockers"]


def test_sample_factor_combo_research_gate_blocks_low_quality(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "WEAK_SUPPORT_RECLAIM"
    for index in range(16):
        signal_date = date(2098, 1, 5 + index) if index < 8 else date(2098, 4, 5 + index)
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"weak-factor-combo-low-quality-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=0.36,
                symbol=f"88980{index}",
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=31),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=-2.0,
                mfe_pct=0.0,
                mae_pct=-2.0,
                score=82,
                details_json={
                    "managed_return": -2.0,
                    "managed_exit_reason": "STOP_LOSS",
                    "managed_holding_days": 8,
                    "strategy_config_hash": engine.strategy_config_hash(key),
                    "strategy_context": {
                        **weak_strategy_context(),
                        "lowvol_rank": 0.60,
                        "rps_fast": 66,
                        "rps_slow": 75,
                        "sector_strength": 0.42,
                    },
                },
            )
        )
    db.flush()

    result = ResearchWorkspaceService(db).sample_factor_audit(
        anchor_start=date(2098, 1, 1),
        minimum_samples=1,
    )
    row = next(item for item in result["results"] if item["strategy_key"] == key)
    combinations = {item["key"]: item for item in row["factor_combinations"]}
    gate = combinations["weak_rpsslow_ge70_lowvol_55_70_sector_35_50"]["research_gate"]

    assert gate["status"] == "RESEARCH_ONLY"
    assert gate["gate_tier"] == "QUALITY_REJECTED"
    assert "MANAGED_WIN_GATE_FAILED" in gate["hard_blockers"]
    assert "MANAGED_RETURN_GATE_FAILED" in gate["hard_blockers"]
