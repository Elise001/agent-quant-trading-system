import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.db.models import RecommendationOutcomeRecord, StrategyResearchSampleRecord, TradeThesisRecord
from app.scripts.backfill_research_data import main as backfill_research_data_main
from app.services.daily_plan_service import DailyPlanService
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.strategy_engine import StrategyEngine
from tests.core_trading_helpers import thesis

STRICT_QUALITY_CONTEXT = {
    "rps_fast": 88.0,
    "sector_strength": 0.51,
    "price_position_60": 0.82,
    "smooth_momentum_25d_r2": 0.42,
}

DEFENDED_SOURCE_CONTEXT = {
    "signal_year": 2026,
    "route_regime": "HOT",
    "sector_group": "科技成长",
    "rps_fast": 88.0,
    "sector_strength": 0.51,
    "price_position_60": 0.82,
    "smooth_momentum_25d_r2": 0.42,
    "dry_volume_ratio": 1.20,
}

REPAIR_SPLIT_GUARDED_DECISION = (
    "REPAIR_SPLIT_COMPACT_REPLAY_PAPER_CANDIDATE_READY_FOR_GUARDED_SPEC_IMPLEMENTATION_NOT_TRIAL"
)


def trial_match(candidate_key, context):
    return ResearchWorkspaceService.trial_candidate_filter_match("TREND_PULLBACK", candidate_key, context)


def trend_signal(context, *, trade_date=None):
    features = {"strategy_context": context}
    if trade_date:
        features["trade_date"] = trade_date
    return SimpleNamespace(strategy_key="TREND_PULLBACK", score=91.0, features=features)


def write_json(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def strict_quality_guard_audit():
    return {
        "artifact": "REPLACEMENT_EVENT_STRICT_QUALITY_GUARD_COVERAGE_LEFT_TAIL_AUDIT",
        "candidate_key": "replacement_event_strict_quality_guard_v1",
        "decision": "STRICT_QUALITY_GUARD_COVERAGE_LEFT_TAIL_AUDIT_PASSED",
        "coverage": {"selected_sample_count": 12, "signal_date_count": 11, "symbol_count": 12},
        "selected_metrics": {
            "managed_win_rate": 66.67,
            "managed_average_return": 15.30,
            "managed_worst_return": -8.12,
            "win_rate_20d": 66.67,
            "average_return_20d": 15.21,
            "worst_mae": -11.12,
        },
        "replacement_quality": {
            "comparable_event_count": 16,
            "replace_helpful_rate": 87.5,
            "average_advantage": 14.96,
            "harmful_event_rate": 12.5,
        },
        "checks": {"selected_samples_gte10": True, "managed_win_gte60": True, "events_gte10": True},
        "blockers": [],
        "boundaries": {
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "production_gate_overridden": False,
            "full_slot_restore_supported": False,
        },
    }


def repair_split_compact_payload():
    return {
        "decision": "REPAIR_SPLIT_COMPACT_REPLAY_PAPER_CANDIDATE_READY_FOR_GUARDED_SPEC_IMPLEMENTATION_NOT_TRIAL",
        "metrics": {
            "sample_count": 31,
            "symbol_count": 27,
            "signal_date_count": 17,
            "managed_win_rate": 70.97,
            "managed_average_return": 6.15,
            "managed_worst_return": -8.76,
            "return_20d_win_rate": 77.42,
            "average_return_20d": 12.23,
            "average_mae_pct": -4.93,
            "worst_mae_pct": -10.12,
            "average_mfe_pct": 11.16,
        },
        "positive_context_metrics": {
            "sample_count": 27,
            "symbol_count": 23,
            "signal_date_count": 16,
            "managed_win_rate": 77.78,
            "managed_average_return": 7.37,
            "managed_worst_return": -8.76,
            "average_mae_pct": -4.64,
            "worst_mae_pct": -10.12,
        },
        "blockers": [],
        "boundaries": {"safe_to_trade": False, "forward_validation_eligible": False},
    }


def repair_split_explicit_payload():
    return {
        "decision": "REPAIR_SPLIT_EXPLICIT_PAPER_REPLAY_PATH_READY_FOR_EXPAND_SAMPLE_REVIEW_NOT_TRIAL",
        "coverage_decision": "REPAIR_SPLIT_GUARDED_COVERAGE_READY_FOR_EXPLICIT_PAPER_REPLAY_PATH",
        "selected_metrics": {
            "sample_count": 20,
            "symbol_count": 17,
            "signal_date_count": 12,
            "managed_win_rate": 85.0,
            "managed_average_return": 9.14,
            "managed_worst_return": -8.76,
            "return_20d_win_rate": 85.0,
            "average_return_20d": 17.02,
            "average_mae_pct": -4.27,
            "worst_mae_pct": -10.12,
        },
        "replay_coverage": {
            "source_rows": 31,
            "selected_rows": 20,
            "duplicate_identity_count": 0,
            "risk_coverage_missing_count": 0,
        },
        "gates": {
            "source_decision_ok": True,
            "guarded_coverage_ready": True,
            "sample_gte_20": True,
            "symbol_gte_15": True,
            "signal_dates_gte_10": True,
            "win_gte_70": True,
            "average_gte_6": True,
            "worst_gt_minus10": True,
            "worst_mae_gte_minus13": True,
            "duplicate_identity_count_zero": True,
            "identity_complete": True,
            "risk_coverage_complete": True,
            "no_base_repair_contamination": True,
            "no_database_write": True,
        },
        "blockers": [],
        "eligible_for_trial": False,
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "writes_database": False,
    }


def repair_split_rpsfast_payload():
    return {
        "decision": "REPAIR_SPLIT_RPSFAST_GTE90_EXCLUSION_REPLAY_READY_FOR_GUARDED_SPEC",
        "candidate_key": "repair_strong_lowvol_split_reclaim_v1_exclude_rpsfast_gte90_candidate",
        "provenance": "Historical Daily Plan PAPER_OBSERVATION replay; not production or formal-forward.",
        "kept_metrics": {
            "sample_count": 23,
            "signal_date_count": 9,
            "symbol_count": 19,
            "win_rate": 82.61,
            "average_return": 9.02,
            "worst_return": -7.0,
            "average_mae": -4.22,
            "worst_mae": -12.5,
            "average_mfe": 25.56,
        },
        "kept_gate": {
            "sample_gte_20": True,
            "signal_dates_gte_8": True,
            "win_gte_70": True,
            "avg_return_gte_6": True,
            "worst_return_gt_minus10": True,
            "worst_mae_gte_minus13": True,
        },
        "excluded_metrics": {"sample_count": 2, "worst_mae": -15.12},
        "blockers": [],
    }


def repair_signal(context, *, score=91.0):
    return SimpleNamespace(
        strategy_key="REPAIR_STRONG_LOWVOL_RECLAIM",
        score=score,
        features={"strategy_context": context},
    )


def test_replacement_event_strict_quality_guard_filter_spec_matches_replay_context(db):
    matched = trial_match("replacement_event_strict_quality_guard_v1", STRICT_QUALITY_CONTEXT)
    high_position = trial_match(
        "replacement_event_strict_quality_guard_v1",
        {**STRICT_QUALITY_CONTEXT, "price_position_60": 0.91},
    )
    low_smooth = trial_match(
        "replacement_event_strict_quality_guard_v1",
        {**STRICT_QUALITY_CONTEXT, "smooth_momentum_25d_r2": 0.12},
    )

    assert matched is not None
    assert matched["candidate_type"] == "REPLACEMENT_EVENT_STRICT_QUALITY_GUARD"
    assert matched["base_rank_mode"] == "route_aware"
    assert matched["matched"] is True
    assert high_position is not None
    assert high_position["matched"] is False
    assert low_smooth is not None
    assert low_smooth["matched"] is False


def test_replacement_event_defended_non2025_source_filter_spec_matches_replay_context(db):
    matched = trial_match("replacement_event_defended_non2025_source_v1", DEFENDED_SOURCE_CONTEXT)
    year_2025 = trial_match(
        "replacement_event_defended_non2025_source_v1",
        {**DEFENDED_SOURCE_CONTEXT, "signal_year": 2025},
    )
    cyclical = trial_match(
        "replacement_event_defended_non2025_source_v1",
        {**DEFENDED_SOURCE_CONTEXT, "sector_group": "周期资源"},
    )
    dry_volume = trial_match(
        "replacement_event_defended_non2025_source_v1",
        {**DEFENDED_SOURCE_CONTEXT, "dry_volume_ratio": 1.50},
    )

    assert matched is not None
    assert matched["candidate_type"] == "REPLACEMENT_EVENT_DEFENDED_SOURCE"
    assert matched["base_rank_mode"] == "route_aware"
    assert matched["matched"] is True
    assert year_2025 is not None
    assert year_2025["matched"] is False
    assert cyclical is not None
    assert cyclical["matched"] is False
    assert dry_volume is not None
    assert dry_volume["matched"] is False


def test_daily_plan_matches_replacement_event_defended_source_with_signal_date_year(db):
    service = DailyPlanService(db)
    gate = {
        "trial_candidates": [
            {
                "candidate_key": "replacement_event_defended_non2025_source_v1",
                "candidate_type": "REPLACEMENT_EVENT_DEFENDED_SOURCE",
                "label": "TREND defended non-2025 replacement-event source",
                "evidence_role": "EXPAND_SAMPLE",
                "status": "DEFENDED_SOURCE_REGISTERED_READY_FOR_TARGETED_PAPER_REPLAY",
                "gate_tier": "DEFENDED_REPLACEMENT_EVENT_SAMPLE_GENERATION",
            }
        ]
    }
    signal = trend_signal(
        {key: value for key, value in DEFENDED_SOURCE_CONTEXT.items() if key != "signal_year"},
        trade_date="2026-02-27",
    )

    matches = service._trial_candidate_matches(signal, gate)

    assert len(matches) == 1
    assert matches[0]["candidate_key"] == "replacement_event_defended_non2025_source_v1"
    assert matches[0]["candidate_type"] == "REPLACEMENT_EVENT_DEFENDED_SOURCE"
    assert matches[0]["filter"]["include"][0] == {"factor": "signal_year", "not_equals": 2025}


def test_strategy_research_exposes_defended_replacement_event_candidate_from_readiness_artifact(
    db, monkeypatch, tmp_path
):
    artifact = tmp_path / "defended_source_readiness.json"
    artifact.write_text(
        json.dumps(
            {
                "decision": {
                    "status": "DEFENDED_SOURCE_REGISTERED_READY_FOR_TARGETED_PAPER_REPLAY",
                    "primary_action": "RUN_TARGETED_OFFLINE_SELECTED_PAPER_REPLAY_FOR_OFFLINE_ONLY_ROWS",
                },
                "strategy_key": "TREND_PULLBACK",
                "candidate_key": "replacement_event_defended_non2025_source_v1",
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
                "full_slot_restore_supported": False,
                "coverage_diagnostic": {
                    "offline": {
                        "selected_sample_count": 3,
                        "metrics": {"symbol_count": 3, "signal_date_count": 3},
                    },
                    "coverage": {
                        "offline_only_metrics": {
                            "managed_win_rate": 100.0,
                            "managed_average_return": 20.1393,
                            "win_rate_20d": 100.0,
                            "average_return_20d": 13.3444,
                            "worst_mae_pct": -5.2521,
                        }
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(ResearchWorkspaceService, "REPLACEMENT_EVENT_DEFENDED_SOURCE_READINESS_PATH", artifact)

    trend = ResearchWorkspaceService(db)._with_artifact_backed_guarded_candidates({})["TREND_PULLBACK"]
    candidate = next(
        row for row in trend if row["candidate_key"] == "replacement_event_defended_non2025_source_v1"
    )

    assert candidate["evidence_role"] == "EXPAND_SAMPLE"
    assert candidate["candidate_type"] == "REPLACEMENT_EVENT_DEFENDED_SOURCE"
    assert candidate["managed_win_rate"] == 100.0
    assert candidate["managed_average_return"] == 20.1393
    assert candidate["safe_to_trade"] is False
    assert candidate["forward_validation_eligible"] is False
    assert "TREND_PULLBACK" in DailyPlanService._trial_candidate_strategy_keys(
        {"TREND_PULLBACK": {"trial_candidates": [candidate]}}
    )


def test_daily_plan_matches_replacement_event_strict_quality_guard_candidate(db):
    service = DailyPlanService(db)
    gate = {
        "trial_candidates": [
            {
                "candidate_key": "replacement_event_strict_quality_guard_v1",
                "candidate_type": "REPLACEMENT_EVENT_STRICT_QUALITY_GUARD",
                "label": "TREND replacement-event strict quality guard",
                "evidence_role": "EXPAND_SAMPLE",
                "status": "PAPER_REPLACEMENT_EVENT_AUDIT_PASSED",
                "gate_tier": "REPLACEMENT_EVENT_REVIEW_CANDIDATE",
                "managed_win_rate": 66.67,
                "managed_average_return": 15.30,
            }
        ]
    }
    signal = trend_signal(STRICT_QUALITY_CONTEXT)

    matches = service._trial_candidate_matches(signal, gate)

    assert len(matches) == 1
    assert matches[0]["candidate_key"] == "replacement_event_strict_quality_guard_v1"
    assert matches[0]["candidate_type"] == "REPLACEMENT_EVENT_STRICT_QUALITY_GUARD"
    assert matches[0]["filter"]["include"] == [
        {"factor": "rps_fast", "min": 85.0},
        {"factor": "sector_strength", "min": 0.45},
        {"factor": "price_position_60", "max": 0.88},
        {"factor": "smooth_momentum_25d_r2", "min": 0.20},
    ]


def test_capital_ranking_research_gate_marks_forward_trial_with_context_repair(db):
    service = ResearchWorkspaceService(db)

    gate = service._capital_ranking_research_gate(
        sample_count=169,
        capital_replay={
            "selected_metrics": {
                "managed_win_rate": 59.09,
                "managed_average_return": 7.83,
            },
            "opportunity_cost": {"status": "OPPORTUNITY_COST_ACCEPTABLE"},
        },
        capital_gate={"status": "PASSED"},
        recent_capital_gate={"status": "PASSED"},
        replacement_gate={"status": "PASSED"},
        period_slices={"status": "RANKING_STABILITY_SAMPLE_PENDING"},
        regime_slices={"status": "RANKING_REGIME_STABILITY_PASSED"},
        filter_coverage={
            "filter_key": "trend_breadth_guard_filter_breadth_ge074",
            "missing_required_context_count": 92,
        },
    )

    assert gate["status"] == "FORWARD_TRIAL_PRIORITY"
    assert gate["gate_tier"] == "FORWARD_TRIAL_CANDIDATE"
    assert gate["next_action"] == "REPAIR_CONTEXT_AND_RUN_SHADOW_FORWARD_VALIDATION"
    assert gate["hard_blockers"] == []
    assert "RANKING_PERIOD_SAMPLE_PENDING" in gate["expansion_blockers"]
    assert gate["data_blockers"] == ["CONTEXT_REPAIR_REQUIRED"]


def test_strategy_research_trial_candidate_from_capital_ranking(db):
    service = ResearchWorkspaceService(db)

    candidate = service._trial_candidate_from_capital_ranking(
        {
            "rank_mode": "trend_breadth_guard_filter_breadth_ge074",
            "base_rank_mode": "trend_breadth_guard",
            "sample_count": 169,
            "capital_replay": {
                "selected_sample_count": 22,
                "selected_metrics": {
                    "win_rate_20d": 59.09,
                    "average_return_20d": 6.07,
                    "managed_win_rate": 59.09,
                    "managed_average_return": 7.83,
                },
                "opportunity_cost": {"status": "OPPORTUNITY_COST_ACCEPTABLE"},
            },
            "capital_gate": {"status": "PASSED"},
            "recent_capital_gate": {"status": "PASSED"},
            "replacement_gate": {"status": "PASSED"},
            "period_slices": {"status": "RANKING_STABILITY_SAMPLE_PENDING"},
            "regime_slices": {"status": "RANKING_REGIME_STABILITY_PASSED"},
            "filter_spec": {
                "description": "TREND 只保留市场宽度不低于 0.74 的信号日样本",
            },
            "filter_coverage": {"missing_required_context_count": 0},
            "research_gate": {
                "status": "FORWARD_TRIAL_PRIORITY",
                "gate_tier": "FORWARD_TRIAL_CANDIDATE",
                "next_action": "RUN_SHADOW_OR_PAPER_FORWARD_VALIDATION",
                "hard_blockers": [],
                "expansion_blockers": ["RANKING_PERIOD_SAMPLE_PENDING"],
                "data_blockers": [],
                "requires_forward_trial_before_promotion": True,
            },
        }
    )

    assert candidate["evidence_role"] == "FORWARD_TRIAL"
    assert candidate["candidate_type"] == "CAPITAL_RANK_FILTER"
    assert candidate["base_rank_mode"] == "trend_breadth_guard"
    assert candidate["managed_average_return"] == 7.83
    assert candidate["capital_gate"] == "PASSED"
    assert candidate["requires_forward_trial_before_promotion"] is True


def test_strategy_research_summary_exposes_trial_candidates_for_daily_plan_gates(db, monkeypatch):
    DailyPlanService(db).seed_strategies()
    service = ResearchWorkspaceService(db)
    candidate_key = "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos"
    monkeypatch.setattr(
        service,
        "_strategy_trial_candidates",
        lambda _rows: {
            "TREND_PULLBACK": [
                {
                    "candidate_key": candidate_key,
                    "base_rank_mode": "trend_breadth_guard_price_position_smooth_momentum",
                    "candidate_type": "CAPITAL_RANK_FILTER",
                    "evidence_role": "FORWARD_TRIAL",
                    "status": "FORWARD_TRIAL_PRIORITY",
                    "gate_tier": "FORWARD_TRIAL_CANDIDATE",
                    "managed_win_rate": 70.0,
                    "managed_average_return": 13.44,
                    "requires_forward_trial_before_promotion": True,
                }
            ]
        },
    )

    trend = next(row for row in service.strategy_research_summary() if row["strategy_key"] == "TREND_PULLBACK")

    candidate = next(row for row in trend["trial_candidates"] if row["candidate_key"] == candidate_key)

    assert trend["summary_mode"] is True
    assert candidate["evidence_role"] == "FORWARD_TRIAL"
    assert candidate["requires_forward_trial_before_promotion"] is True


def test_strategy_research_exposes_trial_candidates_without_breaking_rows(db):
    DailyPlanService(db).seed_strategies()
    rows = ResearchWorkspaceService(db).strategy_research()

    assert rows
    assert all("trial_candidates" in item for item in rows)


def test_strategy_research_attaches_historical_trial_replay_to_trial_candidates(db, monkeypatch):
    DailyPlanService(db).seed_strategies()
    service = ResearchWorkspaceService(db)
    candidate_key = "trend_breadth_guard_filter_breadth_ge074"
    item = thesis("trial-candidate-replay-visible", "009977")
    item.origin = "PAPER_OBSERVATION"
    item.status = "PAPER_BLOCKED"
    item.strategy_key = "TREND_PULLBACK"
    item.strategy_version = StrategyEngine().VERSION
    item.signal_date = date(2098, 4, 8)
    item.features_json = {
        "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"),
        "paper_observation": {
            "historical_trial_replay": True,
            "trial_candidates": [{"candidate_key": candidate_key}],
        },
        "forward_validation_eligible": False,
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=8,
            maturity_status="MATURE",
            details_json={"managed_return": 6, "managed_exit_reason": "TIME_EXIT"},
        )
    )
    monkeypatch.setattr(
        service,
        "_strategy_trial_candidates",
        lambda _rows: {
            "TREND_PULLBACK": [
                {
                    "candidate_key": candidate_key,
                    "evidence_role": "FORWARD_TRIAL",
                    "managed_win_rate": 59.09,
                    "managed_average_return": 7.83,
                }
            ]
        },
    )

    trend = next(row for row in service.strategy_research() if row["strategy_key"] == "TREND_PULLBACK")
    candidate = next(row for row in trend["trial_candidates"] if row["candidate_key"] == candidate_key)

    replay = candidate["historical_trial_replay"]
    assert replay["sample_count"] >= 1
    assert item.signal_date in replay["signal_dates"]
    assert replay["mature_count"] >= 1
    assert replay["managed_win_rate"] is not None
    assert replay["managed_average_return"] is not None
    assert replay["average_return_20d"] is not None
    assert replay["forward_validation_eligible"] is False
    assert trend["official_forward_sample_count"] == 0


def test_strategy_research_does_not_backfill_rank_specific_replay_from_filter_only_match(db, monkeypatch):
    DailyPlanService(db).seed_strategies()
    service = ResearchWorkspaceService(db)
    old_key = "trend_breadth_guard_filter_breadth_ge074"
    rank_key = "trend_breadth_guard_filter_breadth_ge074_price_position_penalty"
    item = thesis("trial-candidate-rank-specific", "009978")
    item.origin = "PAPER_OBSERVATION"
    item.status = "PAPER_BLOCKED"
    item.strategy_key = "TREND_PULLBACK"
    item.strategy_version = StrategyEngine().VERSION
    item.signal_date = date(2098, 4, 9)
    item.features_json = {
        "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"),
        "strategy_context": {
            "route_regime": "HOT",
            "market_breadth_60": 0.80,
            "price_position_60": 0.82,
            "sector_group": "科技成长",
        },
        "paper_observation": {
            "historical_trial_replay": True,
            "trial_candidates": [{"candidate_key": old_key}],
        },
        "forward_validation_eligible": False,
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=8,
            maturity_status="MATURE",
            details_json={"managed_return": 6, "managed_exit_reason": "TIME_EXIT"},
        )
    )
    monkeypatch.setattr(
        service,
        "_strategy_trial_candidates",
        lambda _rows: {
            "TREND_PULLBACK": [
                {
                    "candidate_key": rank_key,
                    "base_rank_mode": "trend_breadth_guard_price_position_penalty",
                    "evidence_role": "FORWARD_TRIAL",
                    "managed_win_rate": 63.64,
                    "managed_average_return": 10.33,
                },
                {
                    "candidate_key": old_key,
                    "base_rank_mode": "trend_breadth_guard",
                    "evidence_role": "FORWARD_TRIAL",
                    "managed_win_rate": 59.09,
                    "managed_average_return": 7.83,
                },
            ]
        },
    )

    trend = next(row for row in service.strategy_research() if row["strategy_key"] == "TREND_PULLBACK")
    old_candidate = next(row for row in trend["trial_candidates"] if row["candidate_key"] == old_key)
    rank_candidate = next(row for row in trend["trial_candidates"] if row["candidate_key"] == rank_key)

    assert old_candidate["historical_trial_replay"]["sample_count"] >= 1
    rank_replay = rank_candidate.get("historical_trial_replay") or {}
    assert item.signal_date not in set(rank_replay.get("signal_dates") or [])


def test_trial_candidate_coverage_diagnostic_compares_offline_and_paper_paths(db):
    service = ResearchWorkspaceService(db)
    engine_service = StrategyEngine()
    candidate_key = "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum"
    signal_date = date(2098, 4, 12)

    def research_sample(sample_id: str, symbol: str, managed_return: float) -> StrategyResearchSampleRecord:
        return StrategyResearchSampleRecord(
            sample_id=sample_id,
            strategy_key="TREND_PULLBACK",
            strategy_version=engine_service.VERSION,
            strategy_family="TREND_PULLBACK",
            route_regime="HOT",
            filter_version=engine_service.VERSION,
            market_breadth_60=0.80,
            symbol=symbol,
            signal_date=signal_date,
            mature_date=signal_date + timedelta(days=20),
            source_type="HISTORICAL_REPLAY",
            reference_price=10,
            return_20d=managed_return,
            score=100,
            details_json={
                "strategy_config_hash": engine_service.strategy_config_hash("TREND_PULLBACK"),
                "managed_return": managed_return,
                "managed_exit_reason": "TIME_EXIT",
                "managed_holding_days": 20,
                "strategy_context": {
                    "route_regime": "HOT",
                    "market_breadth_60": 0.80,
                    "sector_group": "科技成长",
                    "rps_fast": 90,
                    "rps_slow": 88,
                    "lowvol_rank": 0.25,
                    "price_position_60": 0.70,
                    "smooth_momentum_25d_score": 50,
                    "smooth_momentum_25d_r2": 0.80,
                },
            },
        )

    db.add_all(
        [
            research_sample("coverage-offline-overlap", "009981", 8),
            research_sample("coverage-offline-only", "009982", 6),
        ]
    )
    for thesis_id, symbol, managed_return in [
        ("coverage-paper-overlap", "009981", 8),
        ("coverage-paper-only", "009983", -4),
    ]:
        item = thesis(thesis_id, symbol)
        item.origin = "PAPER_OBSERVATION"
        item.status = "PAPER_BLOCKED"
        item.strategy_key = "TREND_PULLBACK"
        item.strategy_version = engine_service.VERSION
        item.signal_date = signal_date
        item.features_json = {
            "strategy_config_hash": engine_service.strategy_config_hash("TREND_PULLBACK"),
            "strategy_context": {
                "route_regime": "HOT",
                "market_breadth_60": 0.80,
                "sector_group": "科技成长",
                "rps_fast": 90,
                "rps_slow": 88,
                "lowvol_rank": 0.25,
                "price_position_60": 0.70,
                "smooth_momentum_25d_score": 50,
                "smooth_momentum_25d_r2": 0.80,
            },
            "paper_observation": {
                "historical_trial_replay": True,
                "trial_candidates": [{"candidate_key": candidate_key}],
            },
            "forward_validation_eligible": False,
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=managed_return,
                maturity_status="MATURE",
                details_json={"managed_return": managed_return, "managed_exit_reason": "TIME_EXIT"},
            )
        )
    db.flush()

    result = service.trial_candidate_coverage_diagnostic(
        "TREND_PULLBACK",
        candidate_key,
        anchor_start=date(2098, 1, 1),
    )

    assert result["offline"]["selected_sample_count"] == 2
    assert result["paper"]["sample_count"] == 2
    assert result["coverage"]["overlap_count"] == 1
    assert result["coverage"]["offline_only_count"] == 1
    assert result["coverage"]["paper_only_count"] == 1
    assert result["coverage"]["offline_selected_coverage_rate"] == 50.0
    assert result["coverage"]["paper_only_metrics"]["managed_average_return"] == -4
    assert result["examples"]["offline_only"][0]["symbol"] == "009982"
    assert result["examples"]["paper_only"][0]["symbol"] == "009983"


def test_strategy_research_trial_replay_filter_uses_root_features(db, monkeypatch):
    service = ResearchWorkspaceService(db)
    old_key = "trend_breadth_guard_filter_breadth_ge074"
    avoid_key = "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowvol_spike"
    item = thesis("trial-candidate-root-feature-filter", "009979")
    item.origin = "PAPER_OBSERVATION"
    item.status = "PAPER_BLOCKED"
    item.strategy_key = "TREND_PULLBACK"
    item.strategy_version = StrategyEngine().VERSION
    item.signal_date = date(2098, 4, 10)
    item.features_json = {
        "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"),
        "strategy_context": {
            "route_regime": "HOT",
            "market_breadth_60": 0.80,
            "market_breadth_60_delta_3d": 0.01,
            "recent_risk_off_count_3d": 0,
            "lowvol_rank": 0.10,
            "sector_group": "科技成长",
        },
        "volume_ratio": 2.2,
        "paper_observation": {
            "historical_trial_replay": True,
            "trial_candidates": [{"candidate_key": old_key}],
        },
        "forward_validation_eligible": False,
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=-5,
            maturity_status="MATURE",
            details_json={"managed_return": -4, "managed_exit_reason": "TIME_EXIT"},
        )
    )
    rows = db.execute(
        select(TradeThesisRecord, RecommendationOutcomeRecord).join(
            RecommendationOutcomeRecord,
            RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id,
        )
    ).all()
    replay = service._trial_candidate_replay_outcomes(rows)

    assert replay["TREND_PULLBACK", old_key]["sample_count"] >= 1
    avoid_replay = replay.get(("TREND_PULLBACK", avoid_key)) or {}
    assert item.signal_date not in set(avoid_replay.get("signal_dates") or [])


def test_strategy_research_rechecks_current_exclusions_for_recorded_trial_candidate(db, monkeypatch):
    service = ResearchWorkspaceService(db)
    avoid_key = "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowvol_spike"
    item = thesis("recorded-trial-current-exclusion", "009980")
    item.origin = "PAPER_OBSERVATION"
    item.status = "PAPER_BLOCKED"
    item.strategy_key = "TREND_PULLBACK"
    item.strategy_version = StrategyEngine().VERSION
    item.signal_date = date(2098, 4, 11)
    item.features_json = {
        "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"),
        "strategy_context": {
            "route_regime": "HOT",
            "market_breadth_60": 0.80,
            "market_breadth_60_delta_3d": 0.01,
            "recent_risk_off_count_3d": 0,
            "lowvol_rank": 0.10,
            "sector_group": "科技成长",
        },
        "volume_ratio": 2.2,
        "paper_observation": {
            "historical_trial_replay": True,
            "trial_candidates": [{"candidate_key": avoid_key}],
        },
        "forward_validation_eligible": False,
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=-5,
            maturity_status="MATURE",
            details_json={"managed_return": -4, "managed_exit_reason": "TIME_EXIT"},
        )
    )
    rows = db.execute(
        select(TradeThesisRecord, RecommendationOutcomeRecord).join(
            RecommendationOutcomeRecord,
            RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id,
        )
    ).all()
    replay = service._trial_candidate_replay_outcomes(rows)

    avoid_replay = replay.get(("TREND_PULLBACK", avoid_key)) or {}
    assert item.signal_date not in set(avoid_replay.get("signal_dates") or [])


def test_strategy_research_recomputes_trial_replay_diagnostics_for_current_exclusion(db, monkeypatch):
    service = ResearchWorkspaceService(db)
    avoid_key = "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos"
    item = thesis("recorded-trial-recomputed-diagnostic", "009981")
    item.origin = "PAPER_OBSERVATION"
    item.status = "PAPER_BLOCKED"
    item.strategy_key = "TREND_PULLBACK"
    item.strategy_version = StrategyEngine().VERSION
    item.signal_date = date(2098, 4, 12)
    item.features_json = {
        "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"),
        "strategy_context": {
            "route_regime": "HOT",
            "market_breadth_60": 0.80,
            "market_breadth_60_delta_3d": 0.01,
            "recent_risk_off_count_3d": 0,
            "sector_group": "科技成长",
        },
        "price_position_60": 0.88,
        "paper_observation": {
            "historical_trial_replay": True,
            "trial_candidates": [{"candidate_key": avoid_key}],
        },
        "forward_validation_eligible": False,
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=-5,
            maturity_status="MATURE",
            details_json={"managed_return": -4, "managed_exit_reason": "TIME_EXIT"},
        )
    )
    monkeypatch.setattr(
        service,
        "_trial_replay_signal_diagnostics",
        lambda _symbol, _signal_date: {
            "smooth_momentum_25d_r2": 0.40,
            "smooth_momentum_25d_score": 20.0,
        },
    )

    rows = db.execute(
        select(TradeThesisRecord, RecommendationOutcomeRecord).join(
            RecommendationOutcomeRecord,
            RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id,
        )
    ).all()
    replay = service._trial_candidate_replay_outcomes(rows)

    avoid_replay = replay.get(("TREND_PULLBACK", avoid_key)) or {}
    assert item.signal_date not in set(avoid_replay.get("signal_dates") or [])


def test_artifact_backed_candidates_do_not_auto_expose_rejected_base_repair_trial_candidate(db, tmp_path, monkeypatch):
    missing = tmp_path / "missing.json"
    monkeypatch.setattr(ResearchWorkspaceService, "REPAIR_SPLIT_COMPACT_REPLAY_PATH", missing)
    monkeypatch.setattr(ResearchWorkspaceService, "REPAIR_SPLIT_RPSFAST_EXCLUSION_REPLAY_PATH", missing)
    monkeypatch.setattr(ResearchWorkspaceService, "DAILY_PLAN_GUARDED_CANDIDATE_COMPARISON_PATH", missing)

    candidates = ResearchWorkspaceService(db)._with_artifact_backed_guarded_candidates({})

    assert candidates.get("REPAIR_STRONG_LOWVOL_RECLAIM") is None


def test_strategy_research_summary_exposes_repair_split_guarded_artifact_candidate(db, monkeypatch, tmp_path):
    artifact = tmp_path / "repair_split_compact.json"
    explicit = tmp_path / "missing_explicit_replay.json"
    write_json(artifact, repair_split_compact_payload())
    monkeypatch.setattr(ResearchWorkspaceService, "REPAIR_SPLIT_COMPACT_REPLAY_PATH", artifact)
    monkeypatch.setattr(ResearchWorkspaceService, "REPAIR_SPLIT_EXPLICIT_REPLAY_PATH", explicit)

    candidates = ResearchWorkspaceService(db)._with_artifact_backed_guarded_candidates({})[
        "REPAIR_STRONG_LOWVOL_RECLAIM"
    ]
    candidate = next(row for row in candidates if row["candidate_key"] == "repair_strong_lowvol_split_reclaim_v1")

    assert candidate["evidence_role"] == "RESEARCH_EVIDENCE"
    assert candidate["candidate_type"] == "COMPLEMENTARY_REPAIR_SPLIT_GUARDED_RESEARCH"
    assert candidate["status"] == "GUARDED_SPEC_READY"
    assert candidate["managed_win_rate"] == 70.97
    assert candidate["managed_average_return"] == 6.15
    assert candidate["worst_mae"] == -10.12
    assert candidate["requires_guarded_spec_before_trial"] is True
    assert candidate["safe_to_trade"] is False
    assert candidate["forward_validation_eligible"] is False
    assert "REPAIR_STRONG_LOWVOL_RECLAIM" not in DailyPlanService._trial_candidate_strategy_keys(
        {"REPAIR_STRONG_LOWVOL_RECLAIM": {"trial_candidates": [candidate]}}
    )


def test_repair_split_guarded_filter_spec_matches_only_research_context():
    spec = ResearchWorkspaceService.trial_candidate_filter_match(
        "REPAIR_STRONG_LOWVOL_RECLAIM",
        "repair_strong_lowvol_split_reclaim_v1",
        {
            "rps_fast": 91.0,
            "rps_slow": 86.0,
            "lowvol_rank": 0.28,
            "sector_group": "先进制造",
        },
    )
    rejected = ResearchWorkspaceService.trial_candidate_filter_match(
        "REPAIR_STRONG_LOWVOL_RECLAIM",
        "repair_strong_lowvol_split_reclaim_v1",
        {
            "rps_fast": 75.0,
            "rps_slow": 86.0,
            "lowvol_rank": 0.32,
            "sector_group": "先进制造",
        },
    )

    assert spec is not None
    assert spec["matched"] is True
    assert spec["guarded_research_only"] is True
    assert rejected is not None
    assert rejected["matched"] is False


def test_repair_split_guarded_coverage_diagnostic_promotes_explicit_replay_path(db, monkeypatch, tmp_path):
    artifact = tmp_path / "repair_split_compact.json"
    rows = [
        {
            "symbol": f"88{index:04d}",
            "signal_date": f"2098-04-{(index % 12) + 1:02d}",
            "sector_group": "先进制造" if index % 2 == 0 else "科技成长",
            "managed_return": 10.0 if index < 17 else -8.0,
            "managed_exit_reason": "TAKE_PROFIT_1" if index < 17 else "STOP_LOSS",
            "return_20d": 10.0 if index < 17 else -4.0,
            "mae_pct": -10.0 if index == 19 else -4.0,
            "mfe_pct": 12.0,
            "matched_contexts": ["sector_group_advanced_manufacturing"] if index % 2 == 0 else ["rps_slow_80_90"],
            "context": {
                "rps_fast": 85.0 if index % 3 == 0 else 91.0,
                "rps_slow": 86.0,
                "lowvol_rank": 0.32 if index % 3 == 1 else 0.28,
            },
        }
        for index in range(20)
    ]
    rows.extend(
        [
            {
                "symbol": "889990",
                "signal_date": "2098-05-01",
                "sector_group": "科技成长",
                "managed_return": 12.0,
                "managed_exit_reason": "TAKE_PROFIT_1",
                "return_20d": 12.0,
                "mae_pct": -3.0,
                "mfe_pct": 15.0,
                "matched_contexts": ["rps_fast_80_90"],
                "context": {"rps_fast": 75.0, "rps_slow": 86.0, "lowvol_rank": 0.32},
            },
            {
                "symbol": "889991",
                "signal_date": "2098-05-02",
                "sector_group": "消费服务",
                "managed_return": 12.0,
                "managed_exit_reason": "TAKE_PROFIT_1",
                "return_20d": 12.0,
                "mae_pct": -3.0,
                "mfe_pct": 15.0,
                "matched_contexts": ["rps_slow_80_90"],
                "context": {"rps_fast": 91.0, "rps_slow": 86.0, "lowvol_rank": 0.32},
            },
        ]
    )
    artifact.write_text(
        json.dumps(
            {
                "decision": REPAIR_SPLIT_GUARDED_DECISION,
                "rows": rows,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(ResearchWorkspaceService, "REPAIR_SPLIT_COMPACT_REPLAY_PATH", artifact)

    result = ResearchWorkspaceService(db).repair_split_guarded_coverage_diagnostic()

    assert result["decision"] == "REPAIR_SPLIT_GUARDED_COVERAGE_READY_FOR_EXPLICIT_PAPER_REPLAY_PATH"
    assert result["selected_metrics"]["sample_count"] == 20
    assert result["selected_metrics"]["symbol_count"] == 20
    assert result["selected_metrics"]["signal_date_count"] == 12
    assert result["selected_metrics"]["managed_win_rate"] == 85.0
    assert result["selected_metrics"]["managed_average_return"] == pytest.approx(7.3)
    assert result["selected_metrics"]["managed_worst_return"] == -8.0
    assert result["selected_metrics"]["worst_mae_pct"] == -10.0
    assert result["coverage"]["rejected_rows"] == 2
    assert result["blockers"] == []
    assert result["eligible_for_trial"] is False
    assert result["trial_promotion_ready_after_explicit_replay"] is True
    assert result["writes_database"] is False


def test_backfill_research_data_repair_split_guarded_coverage_writes_audit(db, monkeypatch, tmp_path):
    artifact = tmp_path / "repair_split_compact.json"
    rows = [
        {
            "symbol": f"77{index:04d}",
            "signal_date": f"2098-06-{(index % 10) + 1:02d}",
            "sector_group": "先进制造",
            "managed_return": 9.0 if index < 17 else -7.0,
            "managed_exit_reason": "TIME_EXIT",
            "return_20d": 11.0 if index < 17 else -3.0,
            "mae_pct": -9.0,
            "mfe_pct": 13.0,
            "matched_contexts": ["sector_group_advanced_manufacturing"],
            "context": {"rps_fast": 91.0, "rps_slow": 86.0, "lowvol_rank": 0.28},
        }
        for index in range(20)
    ]
    artifact.write_text(
        json.dumps(
            {
                "decision": REPAIR_SPLIT_GUARDED_DECISION,
                "rows": rows,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(ResearchWorkspaceService, "REPAIR_SPLIT_COMPACT_REPLAY_PATH", artifact)
    audit = tmp_path / "guarded_coverage_audit.json"

    exit_code = backfill_research_data_main(
        [
            "repair-split-guarded-coverage",
            "--audit-file",
            str(audit),
        ]
    )

    payload = json.loads(audit.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert payload["decision"] == "REPAIR_SPLIT_GUARDED_COVERAGE_READY_FOR_EXPLICIT_PAPER_REPLAY_PATH"
    assert payload["selected_metrics"]["sample_count"] == 20
    assert payload["eligible_for_trial"] is False


def test_strategy_research_summary_exposes_repair_combo_guarded_complement_candidate(db, monkeypatch, tmp_path):
    package = tmp_path / "daily_plan_guarded_comparison.json"
    write_json(
        package,
        {
            "artifact": "DAILY_PLAN_RESEARCH_SURFACE_GUARDED_CANDIDATE_COMPARISON",
            "decision": "DAILY_PLAN_RESEARCH_SURFACE_CAN_SHOW_TREND_PRIMARY_AND_REPAIR_GUARDED_COMPLEMENT_PAPER_ONLY",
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
                    "candidate_key": "repair_combo_guard_cyclical_transport_composite_v1",
                    "strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
                    "candidate_type": "REPAIR_CAPPED_COMPLEMENT_GUARD",
                    "included_sector_groups": ["周期资源", "公用运输", "综合行业"],
                    "recommended_research_slots": 2,
                    "max_research_slots": 2,
                    "active_metrics": {
                        "sample_count": 15,
                        "win_rate": 80.0,
                        "average_return": 9.105,
                        "worst_return": -7.0,
                        "worst_mae": -11.04,
                        "mae_below_minus13_count": 0,
                        "signal_date_count": 10,
                        "symbol_count": 13,
                    },
                    "cash_adjusted_metrics": {
                        "sample_count": 10,
                        "win_rate": 80.0,
                        "average_return": 3.41,
                        "worst_return": -3.5,
                    },
                    "gate": {"status": "PASS", "blockers": []},
                },
            },
        },
    )
    monkeypatch.setattr(ResearchWorkspaceService, "DAILY_PLAN_GUARDED_CANDIDATE_COMPARISON_PATH", package)

    candidates = ResearchWorkspaceService(db)._with_artifact_backed_guarded_candidates({})[
        "REPAIR_STRONG_LOWVOL_RECLAIM"
    ]
    candidate = next(
        row
        for row in candidates
        if row["candidate_key"] == "repair_combo_guard_cyclical_transport_composite_v1"
    )

    assert candidate["evidence_role"] == "EXPAND_SAMPLE"
    assert candidate["candidate_type"] == "REPAIR_CAPPED_COMPLEMENT_GUARD"
    assert candidate["managed_win_rate"] == 80.0
    assert candidate["managed_average_return"] == 9.105
    assert candidate["worst_mae"] == -11.04
    assert candidate["selected_sample_count"] == 15
    assert candidate["included_sector_groups"] == ["周期资源", "公用运输", "综合行业"]
    assert candidate["safe_to_trade"] is False
    assert candidate["forward_validation_eligible"] is False
    assert candidate["places_order"] is False


def test_strategy_research_summary_exposes_replacement_event_strict_quality_guard_candidate(
    db, monkeypatch, tmp_path
):
    audit = tmp_path / "replacement_event_strict_quality_guard_audit.json"
    write_json(audit, strict_quality_guard_audit())
    monkeypatch.setattr(ResearchWorkspaceService, "REPLACEMENT_EVENT_STRICT_QUALITY_GUARD_AUDIT_PATH", audit)

    existing = {
        "TREND_PULLBACK": [
            {
                "candidate_key": f"existing_trend_forward_trial_{index}",
                "candidate_type": "CAPITAL_RANK_FILTER",
                "evidence_role": "FORWARD_TRIAL",
                "managed_average_return": 10.0 + index,
                "managed_win_rate": 60.0 + index,
                "selected_sample_count": 20 + index,
            }
            for index in range(5)
        ]
    }
    candidates = ResearchWorkspaceService(db)._with_artifact_backed_guarded_candidates(existing)["TREND_PULLBACK"]
    candidate = next(row for row in candidates if row["candidate_key"] == "replacement_event_strict_quality_guard_v1")

    assert len(candidates) == 5
    assert candidate["evidence_role"] == "EXPAND_SAMPLE"
    assert candidate["candidate_type"] == "REPLACEMENT_EVENT_STRICT_QUALITY_GUARD"
    assert candidate["status"] == "PAPER_REPLACEMENT_EVENT_AUDIT_PASSED"
    assert candidate["managed_win_rate"] == 66.67
    assert candidate["managed_average_return"] == 15.30
    assert candidate["managed_worst_return"] == -8.12
    assert candidate["replacement_quality"]["comparable_event_count"] == 16
    assert candidate["safe_to_trade"] is False
    assert candidate["forward_validation_eligible"] is False
    assert candidate["full_slot_restore_supported"] is False


def test_daily_plan_slot_review_reads_replacement_event_strict_quality_guard_audit(monkeypatch, tmp_path):
    audit = tmp_path / "replacement_event_strict_quality_guard_audit.json"
    write_json(audit, strict_quality_guard_audit())
    monkeypatch.setattr(DailyPlanService, "REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATHS", (audit,))

    review = DailyPlanService._replacement_research_slot_review("replacement_event_strict_quality_guard_v1")

    assert review["source"] == "REPLACEMENT_EVENT_STRICT_QUALITY_GUARD_COVERAGE_LEFT_TAIL_AUDIT"
    assert review["selected_slot_review"]["gate"] == "REPLACEMENT_EVENT_STRICT_QUALITY_GUARD_PASSED"
    assert review["selected_slot_review"]["slots"] == 2
    assert review["selected_slot_review"]["replacement_comparable_events"] == 16
    assert review["selected_slot_review"]["replacement_helpful_rate"] == 87.5
    assert review["selected_slot_review"]["managed_worst_return"] == -8.12
    assert review["slot_policy"]["recommended_research_slots"] == 2
    assert review["slot_policy"]["requires_left_tail_review"] is False
    assert "FULL_4_SLOT_RESTORE_NOT_SUPPORTED_WITHOUT_LIVE_OR_WIDER_COMBO_EVIDENCE" in review["slot_policy"][
        "blockers"
    ]


def test_repair_split_explicit_paper_replay_path_ready_for_expand_sample_review(db, monkeypatch, tmp_path):
    artifact = tmp_path / "repair_split_compact.json"
    rows = [
        {
            "symbol": f"66{index:04d}",
            "signal_date": f"2098-07-{(index % 12) + 1:02d}",
            "sector_group": "先进制造" if index % 2 == 0 else "科技成长",
            "managed_return": 9.0 if index < 17 else -7.0,
            "managed_exit_reason": "TAKE_PROFIT_1" if index < 17 else "TIME_EXIT",
            "return_20d": 13.0 if index < 17 else -3.0,
            "mae_pct": -10.0 if index == 19 else -4.0,
            "mfe_pct": 14.0,
            "matched_contexts": ["sector_group_advanced_manufacturing"] if index % 2 == 0 else ["rps_slow_80_90"],
            "context": {
                "rps_fast": 85.0 if index % 3 == 0 else 91.0,
                "rps_slow": 86.0,
                "lowvol_rank": 0.32 if index % 3 == 1 else 0.28,
            },
        }
        for index in range(20)
    ]
    rows.append(
        {
            "symbol": "669990",
            "signal_date": "2098-08-01",
            "sector_group": "消费服务",
            "managed_return": 13.0,
            "managed_exit_reason": "TAKE_PROFIT_1",
            "return_20d": 13.0,
            "mae_pct": -3.0,
            "mfe_pct": 16.0,
            "matched_contexts": ["rps_slow_80_90"],
            "context": {"rps_fast": 91.0, "rps_slow": 86.0, "lowvol_rank": 0.32},
        }
    )
    artifact.write_text(
        json.dumps(
            {
                "decision": REPAIR_SPLIT_GUARDED_DECISION,
                "rows": rows,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(ResearchWorkspaceService, "REPAIR_SPLIT_COMPACT_REPLAY_PATH", artifact)

    result = ResearchWorkspaceService(db).repair_split_explicit_paper_replay_path()

    assert result["decision"] == "REPAIR_SPLIT_EXPLICIT_PAPER_REPLAY_PATH_READY_FOR_EXPAND_SAMPLE_REVIEW_NOT_TRIAL"
    assert result["selected_metrics"]["sample_count"] == 20
    assert result["selected_metrics"]["managed_win_rate"] == 85.0
    assert result["replay_coverage"]["source_rows"] == 21
    assert result["replay_coverage"]["selected_rows"] == 20
    assert result["replay_coverage"]["duplicate_identity_count"] == 0
    assert result["replay_coverage"]["risk_coverage_missing_count"] == 0
    assert result["blockers"] == []
    assert result["replay_contract"]["writes_database"] is False
    assert result["replay_contract"]["creates_paper_observation"] is False
    assert result["candidate_promotion_review"]["next_evidence_role_candidate"] == "EXPAND_SAMPLE"
    assert result["candidate_promotion_review"]["eligible_for_trial_now"] is False
    assert result["safe_to_trade"] is False
    assert result["forward_validation_eligible"] is False
    assert result["writes_database"] is False
    assert len(result["replay_rows"]) == 20
    assert all(row["matched_guarded_filter"] is True for row in result["replay_rows"])


def test_backfill_research_data_repair_split_explicit_paper_replay_writes_audit(db, monkeypatch, tmp_path):
    artifact = tmp_path / "repair_split_compact.json"
    rows = [
        {
            "symbol": f"55{index:04d}",
            "signal_date": f"2098-09-{(index % 10) + 1:02d}",
            "sector_group": "先进制造",
            "managed_return": 9.0 if index < 17 else -6.0,
            "managed_exit_reason": "TIME_EXIT",
            "return_20d": 12.0 if index < 17 else -2.0,
            "mae_pct": -9.0,
            "mfe_pct": 13.0,
            "matched_contexts": ["sector_group_advanced_manufacturing"],
            "context": {"rps_fast": 91.0, "rps_slow": 86.0, "lowvol_rank": 0.28},
        }
        for index in range(20)
    ]
    artifact.write_text(
        json.dumps(
            {
                "decision": REPAIR_SPLIT_GUARDED_DECISION,
                "rows": rows,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(ResearchWorkspaceService, "REPAIR_SPLIT_COMPACT_REPLAY_PATH", artifact)
    audit = tmp_path / "explicit_paper_replay_audit.json"

    exit_code = backfill_research_data_main(
        [
            "repair-split-explicit-paper-replay",
            "--audit-file",
            str(audit),
        ]
    )

    payload = json.loads(audit.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert payload["decision"] == "REPAIR_SPLIT_EXPLICIT_PAPER_REPLAY_PATH_READY_FOR_EXPAND_SAMPLE_REVIEW_NOT_TRIAL"
    assert payload["selected_metrics"]["sample_count"] == 20
    assert payload["candidate_promotion_review"]["next_evidence_role_candidate"] == "EXPAND_SAMPLE"
    assert payload["eligible_for_trial"] is False
    assert payload["writes_database"] is False


def test_repair_split_explicit_replay_promotes_candidate_to_expand_sample(db, monkeypatch, tmp_path):
    compact = tmp_path / "repair_split_compact.json"
    explicit = tmp_path / "repair_split_explicit.json"
    write_json(compact, repair_split_compact_payload())
    write_json(explicit, repair_split_explicit_payload())
    monkeypatch.setattr(ResearchWorkspaceService, "REPAIR_SPLIT_COMPACT_REPLAY_PATH", compact)
    monkeypatch.setattr(ResearchWorkspaceService, "REPAIR_SPLIT_EXPLICIT_REPLAY_PATH", explicit)

    candidate = ResearchWorkspaceService(db)._with_artifact_backed_guarded_candidates({})[
        "REPAIR_STRONG_LOWVOL_RECLAIM"
    ][0]

    assert candidate["evidence_role"] == "EXPAND_SAMPLE"
    assert candidate["status"] == "EXPAND_SAMPLE_REVIEW_READY"
    assert candidate["gate_tier"] == "EXPANSION_CANDIDATE"
    assert candidate["selected_sample_count"] == 20
    assert candidate["selected_symbol_count"] == 17
    assert candidate["managed_win_rate"] == 85.0
    assert candidate["managed_average_return"] == 9.14
    assert candidate["explicit_replay_promotion"]["eligible_for_expand_sample"] is True
    assert candidate["safe_to_trade"] is False
    assert candidate["forward_validation_eligible"] is False
    assert candidate["full_slot_restore_supported"] is False
    assert "REPAIR_STRONG_LOWVOL_RECLAIM" in DailyPlanService._trial_candidate_strategy_keys(
        {"REPAIR_STRONG_LOWVOL_RECLAIM": {"trial_candidates": [candidate]}}
    )


def test_backfill_research_data_repair_split_expand_sample_promotion_audit(db, monkeypatch, tmp_path):
    compact = tmp_path / "repair_split_compact.json"
    explicit = tmp_path / "repair_split_explicit.json"
    write_json(compact, repair_split_compact_payload())
    write_json(explicit, repair_split_explicit_payload())
    monkeypatch.setattr(ResearchWorkspaceService, "REPAIR_SPLIT_COMPACT_REPLAY_PATH", compact)
    monkeypatch.setattr(ResearchWorkspaceService, "REPAIR_SPLIT_EXPLICIT_REPLAY_PATH", explicit)
    audit = tmp_path / "promotion_audit.json"

    exit_code = backfill_research_data_main(
        [
            "repair-split-expand-sample-promotion-audit",
            "--audit-file",
            str(audit),
        ]
    )

    payload = json.loads(audit.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert payload["decision"] == "REPAIR_SPLIT_EXPAND_SAMPLE_PROMOTION_VISIBLE_FOR_RESEARCH_TRIAL_REPLAY"
    assert payload["candidate"]["evidence_role"] == "EXPAND_SAMPLE"
    assert payload["trial_strategy_keys"] == ["REPAIR_STRONG_LOWVOL_RECLAIM"]
    assert payload["eligible_for_daily_plan_research_trial_replay"] is True
    assert payload["full_slot_restore_supported"] is False
    assert payload["safe_to_trade"] is False
    assert payload["forward_validation_eligible"] is False
    assert payload["writes_database"] is False


def test_daily_plan_repair_split_expand_sample_matches_guarded_context(db):
    service = DailyPlanService(db)
    gate = {
        "trial_candidates": [
            {
                "candidate_key": "repair_strong_lowvol_split_reclaim_v1",
                "candidate_type": "COMPLEMENTARY_REPAIR_SPLIT_GUARDED_RESEARCH",
                "label": "修复路由强RS低波拆分研究候选",
                "evidence_role": "EXPAND_SAMPLE",
                "status": "EXPAND_SAMPLE_REVIEW_READY",
                "gate_tier": "EXPANSION_CANDIDATE",
                "managed_win_rate": 85.0,
                "managed_average_return": 9.14,
            }
        ]
    }
    signal = repair_signal(
        {
            "sector_group": "先进制造",
            "rps_fast": 84.0,
            "rps_slow": 86.0,
            "lowvol_rank": 0.31,
        }
    )
    risk_signal = repair_signal(
        {
            "sector_group": "先进制造",
            "rps_fast": 75.0,
            "rps_slow": 86.0,
            "lowvol_rank": 0.31,
        },
        score=92.0,
    )

    matches = service._trial_candidate_matches(signal, gate)
    rejected = service._trial_candidate_matches(risk_signal, gate)

    assert len(matches) == 1
    assert matches[0]["candidate_key"] == "repair_strong_lowvol_split_reclaim_v1"
    assert matches[0]["evidence_role"] == "EXPAND_SAMPLE"
    assert rejected == []


def test_repair_split_rpsfast_exclusion_candidate_visible_from_artifact(db, monkeypatch, tmp_path):
    artifact = tmp_path / "repair_split_rpsfast.json"
    write_json(artifact, repair_split_rpsfast_payload())
    monkeypatch.setattr(ResearchWorkspaceService, "REPAIR_SPLIT_RPSFAST_EXCLUSION_REPLAY_PATH", artifact)

    payload = ResearchWorkspaceService(db).repair_split_rpsfast_exclusion_promotion_audit()
    candidate = payload["candidate"]

    assert payload["decision"] == "REPAIR_SPLIT_RPSFAST_EXCLUSION_VISIBLE_FOR_GUARDED_RESEARCH_REPLAY"
    assert payload["trial_strategy_keys"] == ["REPAIR_STRONG_LOWVOL_RECLAIM"]
    assert candidate["candidate_key"] == "repair_strong_lowvol_split_reclaim_v1_exclude_rpsfast_gte90_candidate"
    assert candidate["base_candidate_key"] == "repair_strong_lowvol_split_reclaim_v1"
    assert candidate["evidence_role"] == "EXPAND_SAMPLE"
    assert candidate["managed_win_rate"] == 82.61
    assert candidate["managed_average_return"] == 9.02
    assert candidate["worst_mae"] == -12.5
    assert candidate["safe_to_trade"] is False
    assert candidate["forward_validation_eligible"] is False
    assert "REPAIR_STRONG_LOWVOL_RECLAIM" in DailyPlanService._trial_candidate_strategy_keys(
        {"REPAIR_STRONG_LOWVOL_RECLAIM": {"trial_candidates": [candidate]}}
    )


def test_daily_plan_repair_split_rpsfast_exclusion_rejects_high_fast_rps(db):
    service = DailyPlanService(db)
    gate = {
        "trial_candidates": [
            {
                "candidate_key": "repair_strong_lowvol_split_reclaim_v1_exclude_rpsfast_gte90_candidate",
                "candidate_type": "COMPLEMENTARY_REPAIR_SPLIT_RPSFAST_EXCLUSION_GUARDED_RESEARCH",
                "label": "修复路由拆分研究候选：排除 fast RPS >=90 左尾",
                "evidence_role": "EXPAND_SAMPLE",
                "status": "EXPAND_SAMPLE_REVIEW_READY",
                "gate_tier": "EXPANSION_CANDIDATE",
                "managed_win_rate": 82.61,
                "managed_average_return": 9.02,
            }
        ]
    }
    accepted_signal = repair_signal(
        {
            "sector_group": "周期资源",
            "rps_fast": 86.0,
            "rps_slow": 88.0,
            "lowvol_rank": 0.31,
        }
    )
    high_fast_rps_signal = repair_signal(
        {
            "sector_group": "先进制造",
            "rps_fast": 91.0,
            "rps_slow": 86.0,
            "lowvol_rank": 0.28,
        },
        score=92.0,
    )

    matches = service._trial_candidate_matches(accepted_signal, gate)
    rejected = service._trial_candidate_matches(high_fast_rps_signal, gate)

    assert len(matches) == 1
    assert matches[0]["candidate_key"] == "repair_strong_lowvol_split_reclaim_v1_exclude_rpsfast_gte90_candidate"
    assert rejected == []
