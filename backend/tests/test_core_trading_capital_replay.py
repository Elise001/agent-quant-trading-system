from datetime import date, timedelta

import pytest
from sqlalchemy import delete

from app.db.models import StrategyResearchSampleRecord
from app.services.daily_plan_service import DailyPlanService
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.strategy_engine import StrategyEngine


@pytest.fixture(autouse=True)
def isolated_capital_replay_tables(db):
    engine = StrategyEngine()
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key.in_(["WEAK_SUPPORT_RECLAIM", "TREND_PULLBACK"]),
        )
    )
    db.flush()


def test_strategy_research_reports_capital_constrained_replay(db):
    DailyPlanService(db).seed_strategies()
    version = StrategyEngine().VERSION
    signal_date = date(2098, 1, 5)
    rows = [
        *[
            ("WEAK_SUPPORT_RECLAIM", f"880{i:03d}", 100 - i, 5, 4, signal_date + timedelta(days=31 * i))
            for i in range(1, 14)
        ],
        *[
            ("TREND_PULLBACK", f"881{i:03d}", 80 - i, -3, -2, signal_date + timedelta(days=31 * (i + 20)))
            for i in range(1, 14)
        ],
    ]
    for index, (strategy, symbol, score, return_20d, managed_return, sample_date) in enumerate(rows):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"capital-replay-{index}",
                strategy_key=strategy,
                strategy_version=version,
                strategy_family=strategy,
                route_regime="WEAK" if strategy == "WEAK_SUPPORT_RECLAIM" else "HOT",
                filter_version=version,
                symbol=symbol,
                signal_date=sample_date,
                mature_date=sample_date + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=return_20d,
                mfe_pct=abs(return_20d),
                mae_pct=-2,
                score=score,
                details_json={
                    "managed_return": managed_return,
                    "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                    "managed_holding_days": 5,
                    "strategy_config_hash": StrategyEngine().strategy_config_hash(strategy),
                    "strategy_context": {
                        "route_regime": "WEAK" if strategy == "WEAK_SUPPORT_RECLAIM" else "HOT",
                        "market_breadth_60": 0.36 if strategy == "WEAK_SUPPORT_RECLAIM" else 0.75,
                        "sector_group": "科技成长",
                        "lowvol_rank": 0.7 if strategy == "WEAK_SUPPORT_RECLAIM" else 0.3,
                        "rps_fast": 80,
                        "rps_slow": 80,
                    },
                },
            )
        )
    db.flush()

    by_key = {item["strategy_key"]: item for item in ResearchWorkspaceService(db).strategy_research()}
    weak_capital = by_key["WEAK_SUPPORT_RECLAIM"]["capital_replay"]
    trend_capital = by_key["TREND_PULLBACK"]["capital_replay"]

    assert by_key["WEAK_SUPPORT_RECLAIM"]["capital_gate"]["status"] == "PASSED"
    assert by_key["TREND_PULLBACK"]["capital_gate"]["status"] == "CAPITAL_QUALITY_FAILED"
    assert by_key["WEAK_SUPPORT_RECLAIM"]["recent_capital_gate"]["status"] == "PASSED"
    assert by_key["WEAK_SUPPORT_RECLAIM"]["recent_capital_start_date"] == date(2025, 1, 1)
    assert weak_capital["max_positions"] == 5
    assert weak_capital["daily_limit"] == 3
    assert weak_capital["managed_position_replay"]["exit_source"] == "MANAGED_EXIT_PATH"
    assert "replacement_quality" in weak_capital
    assert by_key["WEAK_SUPPORT_RECLAIM"]["replacement_gate"]["status"] == "REPLACEMENT_SAMPLE_PENDING"
    assert weak_capital["selected_sample_count"] >= 2
    assert weak_capital["selected_metrics"]["average_return_20d"] > 0
    assert trend_capital["selected_sample_count"] >= 1
    assert trend_capital["selected_metrics"]["average_return_20d"] < 0


def test_capital_replay_uses_managed_exit_to_release_positions(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    rows = []
    for index in range(6):
        signal_date = date(2098, 1, 1) + timedelta(days=index // 3)
        rows.append(
            StrategyResearchSampleRecord(
                sample_id=f"managed-capital-release-{index}",
                strategy_key="WEAK_SUPPORT_RECLAIM",
                strategy_version=version,
                strategy_family="WEAK_SUPPORT_RECLAIM",
                route_regime="WEAK",
                filter_version=version,
                symbol=f"870{index:03d}",
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=2,
                mfe_pct=4,
                mae_pct=-1,
                score=90 - index,
                details_json={
                    "managed_return": 2,
                    "managed_exit_reason": "TAKE_PROFIT_1",
                    "managed_holding_days": 1,
                },
            )
        )
    db.add_all(rows)
    db.flush()

    result = service._capital_replay_metrics(rows)["WEAK_SUPPORT_RECLAIM", version]

    assert result["selected_sample_count"] == 5
    assert result["managed_position_replay"]["selected_sample_count"] == 6
    assert result["managed_position_replay"]["selected_metrics"]["managed_sample_count"] == 6


def test_capital_replay_reports_replacement_quality_when_capacity_is_full(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    rows = []
    specs = [
        ("870100", date(2098, 1, 1), 95, -5),
        ("870101", date(2098, 1, 1), 94, -4),
        ("870102", date(2098, 1, 1), 93, -3),
        ("870103", date(2098, 1, 2), 92, -2),
        ("870104", date(2098, 1, 2), 91, -1),
        ("870199", date(2098, 1, 2), 80, 8),
    ]
    for index, (symbol, signal_date, score, managed_return) in enumerate(specs):
        is_candidate = symbol == "870199"
        rows.append(
            StrategyResearchSampleRecord(
                sample_id=f"replacement-quality-{index}",
                strategy_key="WEAK_SUPPORT_RECLAIM",
                strategy_version=version,
                strategy_family="WEAK_SUPPORT_RECLAIM",
                route_regime="WEAK",
                filter_version=version,
                symbol=symbol,
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=managed_return,
                mfe_pct=abs(managed_return),
                mae_pct=-2,
                score=score,
                details_json={
                    "managed_return": managed_return,
                    "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                    "managed_holding_days": 20,
                    "strategy_context": {
                        "route_regime": "WEAK",
                        "sector_group": "医药健康" if is_candidate else "先进制造",
                        "sector_strength": 0.42 if is_candidate else 0.62,
                        "lowvol_rank": 0.58 if is_candidate else 0.82,
                        "rps_slow": 76 if is_candidate else 68,
                    },
                },
            )
        )
    db.add_all(rows)
    db.flush()

    result = service._capital_replay_metrics(rows)["WEAK_SUPPORT_RECLAIM", version]
    quality = result["replacement_quality"]
    matrix = result["replacement_matrix_quality"]

    assert result["managed_position_replay"]["selected_sample_count"] == 5
    assert result["managed_position_replay"]["skipped_sample_count"] == 1
    assert quality["event_count"] == 1
    assert quality["replace_helpful_count"] == 1
    assert quality["replace_helpful_rate"] == 100
    assert quality["average_advantage"] == 13
    assert quality["top_helpful"][0]["candidate_symbol"] == "870199"
    assert quality["top_helpful"][0]["against_symbol"] == "870100"
    assert quality["top_helpful"][0]["candidate_sample_id"] == "replacement-quality-5"
    assert quality["top_helpful"][0]["candidate_strategy_context"]["sector_group"] == "医药健康"
    assert quality["top_helpful"][0]["candidate_strategy_context"]["lowvol_rank"] == 0.58
    assert quality["top_helpful"][0]["against_sample_id"] == "replacement-quality-0"
    assert quality["top_helpful"][0]["against_signal_date"] == "2098-01-01"
    assert quality["top_helpful"][0]["against_exit_date"] == "2098-01-21"
    assert quality["top_helpful"][0]["against_managed_exit_reason"] == "STOP_LOSS"
    assert quality["top_helpful"][0]["against_strategy_context"]["sector_group"] == "先进制造"
    assert quality["top_helpful"][0]["against_strategy_context"]["lowvol_rank"] == 0.82
    assert quality["source_breakdown"]["MANAGED_CAPITAL_REPLAY"]["event_count"] == 1
    assert quality["skip_reason_breakdown"] == {"CAPACITY_FULL": 1}
    assert matrix["event_count"] == 6
    assert matrix["comparable_event_count"] == 6
    assert matrix["source_breakdown"]["MANAGED_CAPITAL_REPLAY"]["event_count"] == 1
    assert matrix["source_breakdown"]["MANAGED_CAPITAL_REPLAY_MATRIX"]["event_count"] == 5
    assert matrix["top_helpful"][0]["comparison_role"] == "WEAKEST_HELD"
    assert matrix["profile_breakdown"]["AGAINST_LOSING"]["comparable_event_count"] == 6
    assert matrix["profile_breakdown"]["AGAINST_HOLD_DAYS_GE_15"]["comparable_event_count"] == 6
    assert matrix["profile_breakdown"]["AGAINST_RPS_SLOW_LT_70"]["replace_helpful_rate"] == 100


def test_capital_replay_counts_daily_limit_replacement_opportunities(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    rows = []
    specs = [
        ("870200", date(2098, 1, 1), 95, -5),
        ("870201", date(2098, 1, 1), 94, -4),
        ("870202", date(2098, 1, 1), 93, -3),
        ("870203", date(2098, 1, 1), 92, 8),
    ]
    for index, (symbol, signal_date, score, managed_return) in enumerate(specs):
        rows.append(
            StrategyResearchSampleRecord(
                sample_id=f"replacement-daily-limit-{index}",
                strategy_key="WEAK_SUPPORT_RECLAIM",
                strategy_version=version,
                strategy_family="WEAK_SUPPORT_RECLAIM",
                route_regime="WEAK",
                filter_version=version,
                symbol=symbol,
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=managed_return,
                mfe_pct=abs(managed_return),
                mae_pct=-2,
                score=score,
                details_json={
                    "managed_return": managed_return,
                    "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                    "managed_holding_days": 20,
                    "strategy_context": {"route_regime": "WEAK", "rps_slow": 76, "lowvol_rank": 0.6},
                },
            )
        )
    db.add_all(rows)
    db.flush()

    result = service._capital_replay_metrics(rows)["WEAK_SUPPORT_RECLAIM", version]
    quality = result["replacement_quality"]
    matrix = result["replacement_matrix_quality"]

    assert result["managed_position_replay"]["selected_sample_count"] == 3
    assert result["managed_position_replay"]["skipped_sample_count"] == 1
    assert quality["event_count"] == 1
    assert quality["top_helpful"][0]["skip_reason"] == "DAILY_LIMIT"
    assert quality["top_helpful"][0]["source"] == "MANAGED_CAPITAL_REPLAY"
    assert quality["top_helpful"][0]["candidate_symbol"] == "870203"
    assert quality["top_helpful"][0]["against_symbol"] == "870200"
    assert quality["average_advantage"] == 13
    assert quality["skip_reason_breakdown"] == {"DAILY_LIMIT": 1}
    assert matrix["event_count"] == 4
    assert matrix["source_breakdown"]["MANAGED_CAPITAL_REPLAY"]["event_count"] == 1
    assert matrix["source_breakdown"]["MANAGED_CAPITAL_REPLAY_MATRIX"]["event_count"] == 3
    assert matrix["replace_helpful_rate"] == 100
    assert matrix["profile_breakdown"]["AGAINST_LOSING"]["comparable_event_count"] == 4
    assert "CANDIDATE_RPS_ADVANTAGE_GE_10" not in matrix["profile_breakdown"]


def test_capital_replay_ranking_does_not_use_future_return(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    rows = []
    specs = [
        ("870300", 100, -9),
        ("870301", 99, 8),
        ("870302", 98, 7),
        ("870303", 97, 6),
    ]
    for index, (symbol, score, return_20d) in enumerate(specs):
        rows.append(
            StrategyResearchSampleRecord(
                sample_id=f"no-lookahead-capital-{index}",
                strategy_key="WEAK_SUPPORT_RECLAIM",
                strategy_version=version,
                strategy_family="WEAK_SUPPORT_RECLAIM",
                route_regime="WEAK",
                filter_version=version,
                symbol=symbol,
                signal_date=date(2098, 1, 1),
                mature_date=date(2098, 2, 1),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=return_20d,
                mfe_pct=max(return_20d, 0),
                mae_pct=min(return_20d, 0),
                score=score,
                details_json={
                    "managed_return": return_20d,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                },
            )
        )
    db.add_all(rows)
    db.flush()

    result = service._capital_replay_metrics(rows)["WEAK_SUPPORT_RECLAIM", version]

    assert result["selected_sample_count"] == 3
    assert result["selected_metrics"]["managed_average_return"] == 2.0
    assert result["skipped_metrics"]["managed_average_return"] == 6.0


def test_capital_replay_reports_opportunity_cost_when_skipped_samples_outperform(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    rows = []
    for day_index in range(4):
        signal_date = date(2098, 1, 1) + timedelta(days=day_index * 21)
        for slot in range(6):
            selected_by_score = slot < 3
            managed_return = -1 if selected_by_score else 4
            rows.append(
                StrategyResearchSampleRecord(
                    sample_id=f"opportunity-cost-{day_index}-{slot}",
                    strategy_key="WEAK_SUPPORT_RECLAIM",
                    strategy_version=version,
                    strategy_family="WEAK_SUPPORT_RECLAIM",
                    route_regime="WEAK",
                    filter_version=version,
                    symbol=f"871{day_index}{slot:02d}",
                    signal_date=signal_date,
                    mature_date=signal_date + timedelta(days=30),
                    source_type="HISTORICAL_REPLAY",
                    reference_price=10,
                    return_20d=managed_return,
                    mfe_pct=max(managed_return, 0),
                    mae_pct=min(managed_return, 0),
                    score=100 - slot,
                    details_json={
                        "managed_return": managed_return,
                        "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                        "managed_holding_days": 20,
                    },
                )
            )
    db.add_all(rows)
    db.flush()

    result = service._capital_replay_metrics(rows)["WEAK_SUPPORT_RECLAIM", version]
    opportunity_cost = result["opportunity_cost"]
    managed_opportunity_cost = result["managed_position_replay"]["opportunity_cost"]

    assert result["selected_sample_count"] == 12
    assert result["skipped_sample_count"] == 12
    assert opportunity_cost["status"] == "OPPORTUNITY_COST_HIGH"
    assert opportunity_cost["selected_managed_average_return"] == -1.0
    assert opportunity_cost["skipped_managed_average_return"] == 4.0
    assert opportunity_cost["managed_average_return_gap"] == 5.0
    assert opportunity_cost["managed_win_rate_gap"] == 100.0
    assert managed_opportunity_cost["status"] == "OPPORTUNITY_COST_HIGH"
    diagnostics = result["opportunity_feature_diagnostics"]
    assert diagnostics["selected_loser_count"] == 12
    assert diagnostics["skipped_winner_count"] == 0


def test_capital_replay_reports_opportunity_feature_diagnostics(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    rows = []
    for slot in range(6):
        selected_by_score = slot < 3
        signal_date = date(2098, 1, 1)
        rows.append(
            StrategyResearchSampleRecord(
                sample_id=f"opportunity-feature-{slot}",
                strategy_key="TREND_PULLBACK",
                strategy_version=version,
                strategy_family="TREND_PULLBACK",
                route_regime="HOT",
                filter_version=version,
                symbol=f"876{slot:03d}",
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=31),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=-3 if selected_by_score else 8,
                mfe_pct=8,
                mae_pct=-3,
                score=100 - slot,
                details_json={
                    "managed_return": -3 if selected_by_score else 8,
                    "managed_exit_reason": "STOP_LOSS" if selected_by_score else "TAKE_PROFIT_1",
                    "managed_holding_days": 20,
                    "strategy_context": {
                        "route_regime": "HOT",
                        "rps_fast": 62 if selected_by_score else 91,
                        "rps_slow": 64 if selected_by_score else 93,
                        "lowvol_rank": 0.75 if selected_by_score else 0.18,
                        "market_breadth_60": 0.65,
                        "sector_strength": 0.42 if selected_by_score else 0.72,
                        "sector_group": "科技成长" if selected_by_score else "先进制造",
                        "sector_state": "RETREAT" if selected_by_score else "ADVANCING",
                    },
                },
            )
        )
    db.add_all(rows)
    db.flush()

    result = service._capital_replay_metrics(rows)["TREND_PULLBACK", version]
    diagnostics = result["opportunity_feature_diagnostics"]
    factor_diffs = {item["factor"]: item for item in diagnostics["factor_diffs"]}
    category_diffs = {item["category"]: item for item in diagnostics["category_diffs"]}

    assert diagnostics["selected_loser_count"] == 3
    assert diagnostics["skipped_winner_count"] == 3
    assert factor_diffs["rps_fast"]["average_gap"] == 29
    assert factor_diffs["lowvol_rank"]["average_gap"] == pytest.approx(-0.57)
    assert category_diffs["sector_group"]["max_share_gap_category"] in {"先进制造", "科技成长"}
    assert abs(category_diffs["sector_group"]["max_share_gap"]) == 100
    assert diagnostics["skipped_winner_examples"][0]["managed_return"] == 8
    assert diagnostics["selected_loser_examples"][0]["managed_return"] == -3


def test_opportunity_focus_period_diagnostics_breaks_down_period_structure(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    selected_losers = [
        StrategyResearchSampleRecord(
            sample_id=f"focus-period-selected-{index}",
            strategy_key="TREND_PULLBACK",
            strategy_version=version,
            strategy_family="TREND_PULLBACK",
            route_regime="HOT",
            filter_version=version,
            symbol=f"877{index:03d}",
            signal_date=date(2098, 1, 1),
            mature_date=date(2098, 2, 1),
            source_type="HISTORICAL_REPLAY",
            reference_price=10,
            return_20d=-3,
            mfe_pct=2,
            mae_pct=-5,
            score=90,
            details_json={
                "managed_return": -3,
                "managed_exit_reason": "STOP_LOSS",
                "managed_holding_days": 18,
                "strategy_context": {"sector_group": "科技成长", "sector_state": "RETREAT", "regime": "NEUTRAL"},
            },
        )
        for index in range(3)
    ]
    skipped_winners = [
        StrategyResearchSampleRecord(
            sample_id=f"focus-period-skipped-{index}",
            strategy_key="TREND_PULLBACK",
            strategy_version=version,
            strategy_family="TREND_PULLBACK",
            route_regime="HOT",
            filter_version=version,
            symbol=f"878{index:03d}",
            signal_date=date(2098, 7, 1),
            mature_date=date(2098, 8, 1),
            source_type="HISTORICAL_REPLAY",
            reference_price=10,
            return_20d=8,
            mfe_pct=10,
            mae_pct=-1,
            score=82,
            details_json={
                "managed_return": 8,
                "managed_exit_reason": "TAKE_PROFIT_1",
                "managed_holding_days": 9,
                "strategy_context": {"sector_group": "先进制造", "sector_state": "ADVANCING", "regime": "RISK_ON"},
            },
        )
        for index in range(4)
    ]

    category_diffs = service._opportunity_category_diffs(selected_losers, skipped_winners)
    focus = service._opportunity_focus_period_diagnostics(selected_losers, skipped_winners, category_diffs)

    assert focus["period"] in {"2098Q1", "2098Q3"}
    if focus["period"] == "2098Q3":
        assert focus["selected_loser_count"] == 0
        assert focus["skipped_winner_count"] == 4
        assert focus["skipped_exit_breakdown"]["TAKE_PROFIT_1"]["count"] == 4
        assert focus["skipped_average_holding_days"] == 9
        assert focus["category_diffs"][0]["max_share_gap_category"] in {"先进制造", "ADVANCING", "RISK_ON"}
    else:
        assert focus["selected_loser_count"] == 3
        assert focus["skipped_winner_count"] == 0
        assert focus["selected_exit_breakdown"]["STOP_LOSS"]["count"] == 3
        assert focus["selected_average_holding_days"] == 18
