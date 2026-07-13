from datetime import date, timedelta
from types import SimpleNamespace

from sqlalchemy import select

from app.db.models import RecommendationOutcomeRecord, StrategyResearchSampleRecord, TradeThesisRecord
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

def trial_match(candidate_key, context):
    return ResearchWorkspaceService.trial_candidate_filter_match("TREND_PULLBACK", candidate_key, context)


def trend_signal(context, *, trade_date=None):
    features = {"strategy_context": context}
    if trade_date:
        features["trade_date"] = trade_date
    return SimpleNamespace(strategy_key="TREND_PULLBACK", score=91.0, features=features)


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
