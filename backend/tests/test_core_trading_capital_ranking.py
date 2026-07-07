from datetime import date, timedelta

import pytest
from sqlalchemy import delete

from app.db.models import StrategyResearchSampleRecord
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.strategy_engine import StrategyEngine


@pytest.fixture(autouse=True)
def isolated_capital_ranking_tables(db):
    engine = StrategyEngine()
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key.in_(["WEAK_SUPPORT_RECLAIM", "TREND_PULLBACK"]),
        )
    )
    db.flush()


def capital_sample(
    sample_id,
    strategy_key,
    version,
    symbol,
    signal_date,
    managed_return,
    score,
    *,
    route_regime="HOT",
    config_hash=None,
    context=None,
    holding_days=20,
):
    details = {
        "managed_return": managed_return,
        "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
        "managed_holding_days": holding_days,
    }
    if config_hash:
        details["strategy_config_hash"] = config_hash
    if context:
        details["strategy_context"] = context
    return StrategyResearchSampleRecord(
        sample_id=sample_id,
        strategy_key=strategy_key,
        strategy_version=version,
        strategy_family=strategy_key,
        route_regime=route_regime,
        filter_version=version,
        symbol=symbol,
        signal_date=signal_date,
        mature_date=signal_date + timedelta(days=30),
        source_type="HISTORICAL_REPLAY",
        reference_price=10,
        return_20d=managed_return,
        mfe_pct=max(managed_return, 0),
        mae_pct=min(managed_return, 0),
        score=score,
        details_json=details,
    )


def test_capital_ranking_experiment_compares_signal_visible_rank_modes(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    config_hash = StrategyEngine().strategy_config_hash("WEAK_SUPPORT_RECLAIM")
    rows = []
    for day_index in range(8):
        signal_date = date(2098, 1, 1) + timedelta(days=day_index * 21)
        for slot in range(6):
            defensive_candidate = slot >= 3
            managed_return = 5 if defensive_candidate else -2
            rows.append(
                capital_sample(
                    f"capital-rank-experiment-{day_index}-{slot}",
                    "WEAK_SUPPORT_RECLAIM",
                    version,
                    f"872{day_index}{slot:02d}",
                    signal_date,
                    managed_return,
                    100 - slot,
                    route_regime="WEAK",
                    config_hash=config_hash,
                    context={
                        "route_regime": "WEAK",
                        "market_breadth_60": 0.36,
                        "sector_strength": 0.8 if defensive_candidate else 0.2,
                        "lowvol_rank": 0.45 if defensive_candidate else 0.85,
                        "price_position_60": 0.3 if defensive_candidate else 0.65,
                        "rps_fast": 70 if defensive_candidate else 56,
                        "rps_slow": 80 if defensive_candidate else 61,
                    },
                )
            )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 1, 1), recent_start=date(2098, 1, 1))
    weak_results = {
        item["rank_mode"]: item for item in result["results"] if item["scope"] == "WEAK_SUPPORT_RECLAIM"
    }

    assert result["experiment_family"] == "CAPITAL_RANKING"
    assert set(result["rank_modes"]) >= {
        "baseline_score",
        "defensive_lowvol",
        "route_aware",
        "trend_breadth_guard",
        "trend_mid_sector_lowvol",
    }
    assert weak_results["baseline_score"]["capital_replay"]["opportunity_cost"]["status"] == "OPPORTUNITY_COST_HIGH"
    assert weak_results["defensive_lowvol"]["capital_replay"]["selected_metrics"]["managed_average_return"] == 5.0
    assert (
        weak_results["defensive_lowvol"]["capital_replay"]["opportunity_cost"]["status"]
        == "OPPORTUNITY_COST_ACCEPTABLE"
    )
    assert weak_results["defensive_lowvol"]["period_slices"]["status"] == "RANKING_STABILITY_PASSED"
    assert weak_results["defensive_lowvol"]["regime_slices"]["status"] == "RANKING_REGIME_STABILITY_FAILED"
    assert weak_results["defensive_lowvol"]["capacity_sensitivity"]["status"] in {
        "BASE_CAPITAL_ACCEPTABLE",
        "OPPORTUNITY_COST_RELIEVED_BY_CAPACITY",
    }
    assert "_selected_rows" not in weak_results["defensive_lowvol"]["capital_replay"]
    assert "_events" not in weak_results["defensive_lowvol"]["capital_replay"]["replacement_quality"]


def test_capital_ranking_experiment_reports_trend_quality_filter_variants(db):
    service = ResearchWorkspaceService(db)
    engine = StrategyEngine()
    version = engine.VERSION
    config_hash = engine.strategy_config_hash("TREND_PULLBACK")
    rows = []
    for day_index in range(5):
        signal_date = date(2098, 4, 1) + timedelta(days=day_index * 21)
        for slot in range(4):
            quality_candidate = slot >= 2
            rows.append(
                capital_sample(
                    f"trend-quality-filter-{day_index}-{slot}",
                    "TREND_PULLBACK",
                    version,
                    f"301{day_index}{slot:02d}",
                    signal_date,
                    8 if quality_candidate else -3,
                    95 - slot,
                    config_hash=config_hash,
                    context={
                        "route_regime": "HOT",
                        "market_breadth_60": 0.76 if quality_candidate else 0.66,
                        "market_breadth_60_delta_3d": 0.02,
                        "recent_risk_off_count_3d": 0,
                        "sector_strength": 0.45 if quality_candidate else 0.72,
                        "lowvol_rank": 0.20 if quality_candidate else 0.36,
                        "price_position_60": 0.5,
                        "rps_fast": 88,
                        "rps_slow": 82,
                        "sector_group": "科技成长",
                    },
                    holding_days=12 if quality_candidate else 20,
                )
            )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 4, 1), recent_start=date(2098, 4, 1))
    trend_results = {
        item["rank_mode"]: item for item in result["results"] if item["scope"] == "TREND_PULLBACK"
    }

    assert "trend_breadth_guard_filter_breadth_ge074" in result["rank_modes"]
    filtered = trend_results["trend_breadth_guard_filter_combined_quality"]
    assert filtered["base_rank_mode"] == "trend_breadth_guard"
    assert filtered["unfiltered_sample_count"] == len(rows)
    assert filtered["sample_count"] == 10
    assert filtered["filter_spec"]["include"]
    assert filtered["capital_replay"]["selected_metrics"]["managed_average_return"] == 8.0
    assert filtered["regime_slices"]["status"] == "RANKING_REGIME_STABILITY_SAMPLE_PENDING"
    breadth_filtered = trend_results["trend_breadth_guard_filter_breadth_ge074"]
    assert breadth_filtered["research_gate"]["status"] == "EXPAND_PRIORITY"
    assert breadth_filtered["research_gate"]["gate_tier"] == "EXPANSION_CANDIDATE"
    assert "RANKING_PERIOD_SAMPLE_PENDING" in breadth_filtered["research_gate"]["expansion_blockers"]
    assert breadth_filtered["filter_coverage"]["missing_required_context_count"] == 0
    assert "market_momentum_slices" in breadth_filtered
    assert breadth_filtered["market_momentum_slices"]["recent_risk_off_count_3d"][0]["bucket"] == "riskoff3_0"
    assert "trend_breadth_guard_filter_breadth_ge074_avoid_3d_riskoff2" in result["rank_modes"]
    assert "trend_breadth_guard_price_position_penalty" in result["rank_modes"]
    assert "trend_breadth_guard_filter_breadth_ge074_price_position_penalty" in result["rank_modes"]
    assert "trend_breadth_guard_price_position_smooth_momentum" in result["rank_modes"]
    assert "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum" in result["rank_modes"]
    assert "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowvol_spike" in result["rank_modes"]
    assert "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos" in result[
        "rank_modes"
    ]
    assert "trend_breadth_guard_price_position_smooth_volume_guard" in result["rank_modes"]
    assert "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_volume_guard" in result["rank_modes"]


def test_trend_price_position_penalty_rank_improves_capital_selection(db):
    service = ResearchWorkspaceService(db)
    engine = StrategyEngine()
    version = engine.VERSION
    config_hash = engine.strategy_config_hash("TREND_PULLBACK")
    rows = []
    for day_index in range(6):
        signal_date = date(2098, 7, 1) + timedelta(days=day_index * 21)
        daily_samples = [
            ("overheated_a", -4, 0.99, 98, 96, 98),
            ("overheated_b", -4, 0.98, 97, 95, 97),
            ("overheated_c", -4, 0.97, 96, 94, 96),
            ("balanced_a", 8, 0.82, 90, 86, 95),
            ("balanced_b", 8, 0.81, 89, 85, 94),
            ("balanced_c", 8, 0.80, 88, 84, 93),
        ]
        for slot, (label, managed_return, price_position, rps_fast, rps_slow, score) in enumerate(daily_samples):
            rows.append(
                capital_sample(
                    f"trend-price-penalty-{day_index}-{label}",
                    "TREND_PULLBACK",
                    version,
                    f"302{day_index}{slot:02d}",
                    signal_date,
                    managed_return,
                    score,
                    config_hash=config_hash,
                    context={
                        "route_regime": "HOT",
                        "market_breadth_60": 0.78,
                        "market_breadth_60_delta_3d": 0.01,
                        "recent_risk_off_count_3d": 0,
                        "sector_strength": 0.48,
                        "lowvol_rank": 0.22,
                        "price_position_60": price_position,
                        "rps_fast": rps_fast,
                        "rps_slow": rps_slow,
                        "drawdown_60": -0.08,
                        "sector_group": "科技成长",
                    },
                    holding_days=12 if managed_return > 0 else 6,
                )
            )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 7, 1), recent_start=date(2098, 7, 1))
    trend_results = {
        item["rank_mode"]: item for item in result["results"] if item["scope"] == "TREND_PULLBACK"
    }

    base = trend_results["trend_breadth_guard_filter_breadth_ge074"]
    penalty = trend_results["trend_breadth_guard_filter_breadth_ge074_price_position_penalty"]

    assert penalty["base_rank_mode"] == "trend_breadth_guard_price_position_penalty"
    assert base["capital_replay"]["selected_metrics"]["managed_average_return"] == -4.0
    assert penalty["capital_replay"]["selected_metrics"]["managed_average_return"] == 8.0
    assert (
        penalty["capital_replay"]["selected_metrics"]["managed_win_rate"]
        > base["capital_replay"]["selected_metrics"]["managed_win_rate"]
    )
    assert penalty["capital_gate"]["status"] == "PASSED"


def test_trend_smooth_momentum_rank_improves_capital_selection(db):
    service = ResearchWorkspaceService(db)
    engine = StrategyEngine()
    version = engine.VERSION
    config_hash = engine.strategy_config_hash("TREND_PULLBACK")
    rows = []
    for day_index in range(6):
        signal_date = date(2098, 8, 1) + timedelta(days=day_index * 21)
        daily_samples = [
            ("choppy_a", -5, -20, 0.18, 99, 99, 99),
            ("choppy_b", -5, -15, 0.22, 98, 98, 98),
            ("choppy_c", -5, -10, 0.25, 97, 97, 97),
            ("smooth_a", 9, 90, 0.82, 89, 86, 94),
            ("smooth_b", 9, 82, 0.78, 88, 85, 93),
            ("smooth_c", 9, 74, 0.72, 87, 84, 92),
        ]
        for slot, (label, managed_return, momentum_score, momentum_r2, rps_fast, rps_slow, score) in enumerate(
            daily_samples
        ):
            rows.append(
                capital_sample(
                    f"trend-smooth-momentum-{day_index}-{label}",
                    "TREND_PULLBACK",
                    version,
                    f"303{day_index}{slot:02d}",
                    signal_date,
                    managed_return,
                    score,
                    config_hash=config_hash,
                    context={
                        "route_regime": "HOT",
                        "market_breadth_60": 0.78,
                        "market_breadth_60_delta_3d": 0.01,
                        "recent_risk_off_count_3d": 0,
                        "sector_strength": 0.48,
                        "lowvol_rank": 0.22,
                        "price_position_60": 0.82,
                        "rps_fast": rps_fast,
                        "rps_slow": rps_slow,
                        "drawdown_60": -0.08,
                        "smooth_momentum_25d_score": momentum_score,
                        "smooth_momentum_25d_r2": momentum_r2,
                        "sector_group": "科技成长",
                    },
                    holding_days=12 if managed_return > 0 else 6,
                )
            )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 8, 1), recent_start=date(2098, 8, 1))
    trend_results = {
        item["rank_mode"]: item for item in result["results"] if item["scope"] == "TREND_PULLBACK"
    }

    base = trend_results["trend_breadth_guard_filter_breadth_ge074"]
    smooth = trend_results["trend_breadth_guard_filter_breadth_ge074_smooth_momentum"]

    combo = trend_results["trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum"]

    assert "trend_breadth_guard_smooth_momentum" in result["rank_modes"]
    assert "trend_breadth_guard_price_position_smooth_momentum" in result["rank_modes"]
    assert smooth["base_rank_mode"] == "trend_breadth_guard_smooth_momentum"
    assert combo["base_rank_mode"] == "trend_breadth_guard_price_position_smooth_momentum"
    assert base["capital_replay"]["selected_metrics"]["managed_average_return"] == -5.0
    assert smooth["capital_replay"]["selected_metrics"]["managed_average_return"] == 9.0
    assert combo["capital_replay"]["selected_metrics"]["managed_average_return"] == 9.0
    assert smooth["capital_gate"]["status"] == "PASSED"
    assert combo["capital_gate"]["status"] == "PASSED"


def test_trend_volume_guard_rank_improves_capital_selection(db):
    service = ResearchWorkspaceService(db)
    engine = StrategyEngine()
    version = engine.VERSION
    config_hash = engine.strategy_config_hash("TREND_PULLBACK")
    rows = []
    for day_index in range(6):
        signal_date = date(2098, 9, 1) + timedelta(days=day_index * 21)
        daily_samples = [
            ("volume_spike_a", -6, 2.4, 2.2, 99, 99, 99),
            ("volume_spike_b", -6, 2.2, 2.0, 98, 98, 98),
            ("volume_spike_c", -6, 2.0, 1.9, 97, 97, 97),
            ("normal_a", 10, 1.1, 1.0, 91, 88, 94),
            ("normal_b", 10, 1.0, 0.9, 90, 87, 93),
            ("normal_c", 10, 0.9, 0.8, 89, 86, 92),
        ]
        for slot, (label, managed_return, volume_ratio, dry_volume_ratio, rps_fast, rps_slow, score) in enumerate(
            daily_samples
        ):
            rows.append(
                capital_sample(
                    f"trend-volume-guard-{day_index}-{label}",
                    "TREND_PULLBACK",
                    version,
                    f"304{day_index}{slot:02d}",
                    signal_date,
                    managed_return,
                    score,
                    config_hash=config_hash,
                    context={
                        "route_regime": "HOT",
                        "market_breadth_60": 0.78,
                        "market_breadth_60_delta_3d": 0.01,
                        "recent_risk_off_count_3d": 0,
                        "sector_strength": 0.48,
                        "lowvol_rank": 0.22,
                        "price_position_60": 0.82,
                        "rps_fast": rps_fast,
                        "rps_slow": rps_slow,
                        "drawdown_60": -0.08,
                        "smooth_momentum_25d_score": 80,
                        "smooth_momentum_25d_r2": 0.75,
                        "volume_ratio": volume_ratio,
                        "dry_volume_ratio": dry_volume_ratio,
                        "sector_group": "科技成长",
                    },
                    holding_days=12 if managed_return > 0 else 6,
                )
            )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 9, 1), recent_start=date(2098, 9, 1))
    trend_results = {
        item["rank_mode"]: item for item in result["results"] if item["scope"] == "TREND_PULLBACK"
    }

    base = trend_results["trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum"]
    volume_guard = trend_results["trend_breadth_guard_filter_breadth_ge074_price_position_smooth_volume_guard"]

    assert volume_guard["base_rank_mode"] == "trend_breadth_guard_price_position_smooth_volume_guard"
    assert base["capital_replay"]["selected_metrics"]["managed_average_return"] == -6.0
    assert volume_guard["capital_replay"]["selected_metrics"]["managed_average_return"] == 10.0
    assert volume_guard["capital_replay"]["selected_metrics"]["managed_win_rate"] > base["capital_replay"][
        "selected_metrics"
    ]["managed_win_rate"]
    assert volume_guard["capital_gate"]["status"] == "PASSED"


def test_trend_lowvol_volume_spike_filter_improves_capital_selection(db):
    service = ResearchWorkspaceService(db)
    engine = StrategyEngine()
    version = engine.VERSION
    config_hash = engine.strategy_config_hash("TREND_PULLBACK")
    rows = []
    for day_index in range(6):
        signal_date = date(2098, 10, 1) + timedelta(days=day_index * 21)
        daily_samples = [
            ("lowvol_spike", -7, 0.10, 2.2, 99, 99, 99),
            ("normal_a", 11, 0.20, 1.1, 91, 88, 94),
            ("normal_b", 9, 0.24, 1.0, 90, 87, 93),
        ]
        for slot, (label, managed_return, lowvol_rank, volume_ratio, rps_fast, rps_slow, score) in enumerate(
            daily_samples
        ):
            rows.append(
                capital_sample(
                    f"trend-lowvol-spike-{day_index}-{label}",
                    "TREND_PULLBACK",
                    version,
                    f"305{day_index}{slot:02d}",
                    signal_date,
                    managed_return,
                    score,
                    config_hash=config_hash,
                    context={
                        "route_regime": "HOT",
                        "market_breadth_60": 0.78,
                        "market_breadth_60_delta_3d": 0.01,
                        "recent_risk_off_count_3d": 0,
                        "sector_strength": 0.48,
                        "lowvol_rank": lowvol_rank,
                        "price_position_60": 0.82,
                        "rps_fast": rps_fast,
                        "rps_slow": rps_slow,
                        "drawdown_60": -0.08,
                        "smooth_momentum_25d_score": 80,
                        "smooth_momentum_25d_r2": 0.75,
                        "volume_ratio": volume_ratio,
                        "dry_volume_ratio": 1.0,
                        "sector_group": "先进制造",
                    },
                    holding_days=12 if managed_return > 0 else 6,
                )
            )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 10, 1), recent_start=date(2098, 10, 1))
    trend_results = {
        item["rank_mode"]: item for item in result["results"] if item["scope"] == "TREND_PULLBACK"
    }

    base = trend_results["trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum"]
    filtered = trend_results["trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowvol_spike"]

    assert filtered["base_rank_mode"] == "trend_breadth_guard_price_position_smooth_momentum"
    assert filtered["sample_count"] == 12
    assert filtered["filter_spec"]["exclude_all"] == [
        [
            {"factor": "lowvol_rank", "max": 0.12},
            {"factor": "volume_ratio", "min": 2.0},
        ]
    ]
    assert base["capital_replay"]["selected_metrics"]["managed_average_return"] == pytest.approx(4.3333333333)
    assert filtered["capital_replay"]["selected_metrics"]["managed_average_return"] == pytest.approx(10.0)
    assert filtered["capital_replay"]["selected_metrics"]["managed_average_return"] > base["capital_replay"][
        "selected_metrics"
    ]["managed_average_return"]
    assert filtered["capital_replay"]["selected_metrics"]["managed_win_rate"] > base["capital_replay"][
        "selected_metrics"
    ]["managed_win_rate"]
    assert filtered["capital_gate"]["status"] == "PASSED"


def test_trend_lowr2_highpos_filter_improves_capital_selection(db):
    service = ResearchWorkspaceService(db)
    engine = StrategyEngine()
    version = engine.VERSION
    config_hash = engine.strategy_config_hash("TREND_PULLBACK")
    rows = []
    for day_index in range(6):
        signal_date = date(2098, 11, 1) + timedelta(days=day_index * 21)
        daily_samples = [
            ("lowr2_highpos", -8, 0.42, 0.88, 30, 99),
            ("quality_a", 14, 0.72, 0.80, 84, 95),
            ("quality_b", 10, 0.68, 0.79, 78, 94),
        ]
        for slot, (label, managed_return, smooth_r2, price_position, smooth_score, score) in enumerate(
            daily_samples
        ):
            rows.append(
                capital_sample(
                    f"trend-lowr2-highpos-{day_index}-{label}",
                    "TREND_PULLBACK",
                    version,
                    f"306{day_index}{slot:02d}",
                    signal_date,
                    managed_return,
                    score,
                    config_hash=config_hash,
                    context={
                        "route_regime": "HOT",
                        "market_breadth_60": 0.78,
                        "market_breadth_60_delta_3d": 0.01,
                        "recent_risk_off_count_3d": 0,
                        "sector_strength": 0.48,
                        "lowvol_rank": 0.22,
                        "price_position_60": price_position,
                        "rps_fast": 92,
                        "rps_slow": 88,
                        "drawdown_60": -0.08,
                        "smooth_momentum_25d_score": smooth_score,
                        "smooth_momentum_25d_r2": smooth_r2,
                        "volume_ratio": 1.0,
                        "dry_volume_ratio": 1.0,
                        "sector_group": "先进制造",
                    },
                    holding_days=12 if managed_return > 0 else 6,
                )
            )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 11, 1), recent_start=date(2098, 11, 1))
    trend_results = {
        item["rank_mode"]: item for item in result["results"] if item["scope"] == "TREND_PULLBACK"
    }

    base = trend_results["trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum"]
    filtered = trend_results[
        "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos"
    ]

    assert filtered["base_rank_mode"] == "trend_breadth_guard_price_position_smooth_momentum"
    assert filtered["sample_count"] == 12
    assert filtered["filter_spec"]["exclude_all"] == [
        [
            {"factor": "smooth_momentum_25d_r2", "max": 0.50},
            {"factor": "price_position_60", "min": 0.82},
        ]
    ]
    assert filtered["capital_replay"]["selected_metrics"]["managed_average_return"] == pytest.approx(12.0)
    assert filtered["capital_replay"]["selected_metrics"]["managed_average_return"] > base["capital_replay"][
        "selected_metrics"
    ]["managed_average_return"]
    assert filtered["capital_replay"]["selected_metrics"]["managed_win_rate"] > base["capital_replay"][
        "selected_metrics"
    ]["managed_win_rate"]
    assert filtered["capital_gate"]["status"] == "PASSED"


def test_capital_filter_supports_exclude_all_conjunction(db):
    spec = {
        "include": [{"factor": "market_breadth_60", "min": 0.74}],
        "exclude_all": [
            [
                {"factor": "sector_strength", "min": 0.50},
                {"factor": "volume_ratio", "min": 2.0},
            ]
        ],
    }

    assert not ResearchWorkspaceService._context_matches_filter_spec(
        {
            "market_breadth_60": 0.78,
            "sector_strength": 0.60,
            "volume_ratio": 2.10,
        },
        spec,
    )
    assert ResearchWorkspaceService._context_matches_filter_spec(
        {
            "market_breadth_60": 0.78,
            "sector_strength": 0.60,
            "volume_ratio": 1.60,
        },
        spec,
    )


def test_capital_filter_supports_string_categories(db):
    spec = {
        "include": [
            {"factor": "market_breadth_60", "min": 0.74},
            {"factor": "sector_group", "in": ["先进制造", "科技成长"]},
        ],
        "exclude": [{"factor": "sector_group", "equals": "周期资源"}],
    }

    assert ResearchWorkspaceService._context_matches_filter_spec(
        {"market_breadth_60": 0.78, "sector_group": "先进制造"},
        spec,
    )
    assert not ResearchWorkspaceService._context_matches_filter_spec(
        {"market_breadth_60": 0.78, "sector_group": "周期资源"},
        spec,
    )


def test_capital_capacity_sensitivity_detects_capacity_constraint(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    rows = []
    for day_index in range(4):
        signal_date = date(2098, 1, 1) + timedelta(days=day_index * 21)
        for slot in range(5):
            managed_return = -4 if slot < 2 else 6
            rows.append(
                capital_sample(
                    f"capacity-sensitivity-{day_index}-{slot}",
                    "TREND_PULLBACK",
                    version,
                    f"875{day_index}{slot:02d}",
                    signal_date,
                    managed_return,
                    100 - slot,
                )
            )
    db.add_all(rows)
    db.flush()

    sensitivity = service._capital_capacity_sensitivity(rows, rank_mode="baseline_score", scope="TREND_PULLBACK")
    variants = {item["key"]: item for item in sensitivity["variants"]}

    assert variants["base_5x3"]["capital_gate"] == "CAPITAL_QUALITY_FAILED"
    assert variants["more_daily_5x5"]["capital_gate"] == "PASSED"
    assert sensitivity["status"] == "CAPACITY_CONSTRAINT_LIKELY"
    assert sensitivity["pass_variant_count"] >= 1


def test_capital_ranking_experiment_rejects_period_instability(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    config_hash = StrategyEngine().strategy_config_hash("WEAK_SUPPORT_RECLAIM")
    rows = []
    for day_index in range(4):
        signal_date = date(2098, 1, 1) + timedelta(days=day_index * 7)
        for slot in range(6):
            high_score_bad = slot < 3
            managed_return = -2 if high_score_bad else 5
            rows.append(
                capital_sample(
                    f"capital-rank-period-fail-a-{day_index}-{slot}",
                    "WEAK_SUPPORT_RECLAIM",
                    version,
                    f"873{day_index}{slot:02d}",
                    signal_date,
                    managed_return,
                    100 - slot,
                    route_regime="WEAK",
                    config_hash=config_hash,
                    context={
                        "route_regime": "WEAK",
                        "market_breadth_60": 0.36,
                        "sector_strength": 0.5,
                        "lowvol_rank": 0.7,
                        "price_position_60": 0.6,
                        "rps_fast": 56,
                        "rps_slow": 61,
                    },
                )
            )
    for day_index in range(4):
        signal_date = date(2098, 4, 1) + timedelta(days=day_index * 7)
        rows.extend(
            capital_sample(
                f"capital-rank-period-pass-b-{day_index}-{slot}",
                "WEAK_SUPPORT_RECLAIM",
                version,
                f"874{day_index}{slot:02d}",
                signal_date,
                6,
                100 - slot,
                route_regime="WEAK",
                config_hash=config_hash,
                context={
                    "route_regime": "WEAK",
                    "market_breadth_60": 0.36,
                    "sector_strength": 0.5,
                    "lowvol_rank": 0.7,
                    "price_position_60": 0.6,
                    "rps_fast": 56,
                    "rps_slow": 61,
                },
            )
            for slot in range(6)
        )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 1, 1), recent_start=date(2098, 1, 1))
    baseline = next(
        item for item in result["results"]
        if item["scope"] == "WEAK_SUPPORT_RECLAIM" and item["rank_mode"] == "baseline_score"
    )

    assert baseline["capital_gate"]["status"] == "PASSED"
    assert baseline["period_slices"]["included_period_count"] == 2
    assert baseline["period_slices"]["positive_opportunity_cost_period_count"] == 1
    assert baseline["period_slices"]["status"] == "RANKING_STABILITY_FAILED"
