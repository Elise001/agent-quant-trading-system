from datetime import date

import pytest

from app.api.routes_core_trading import (
    strategy_research_combo_allocation_evidence,
    strategy_research_daily_plan_bridge,
    strategy_research_rework_experiment_evidence,
    strategy_research_rework_experiment_plan,
    strategy_research_workbench,
)
from app.db.models import DailyBarRecord, DailyPlanRunRecord, RecommendationOutcomeRecord
from app.main import create_app
from app.services.daily_plan_service import DailyPlanService
from app.services.research_readiness_service import ResearchReadinessService
from app.services.research_workspace_service import ResearchWorkspaceService
from tests.core_trading_helpers import thesis


def test_strategy_page_read_endpoints_do_not_seed_without_refresh(monkeypatch):
    calls = []

    def fake_seed(self):
        calls.append("seed")

    def fake_summary(self):
        return [{"strategy_key": "FAST_SUMMARY"}]

    def fake_full(self):
        return [{"strategy_key": "FULL_RESEARCH"}]

    monkeypatch.setattr(DailyPlanService, "seed_strategies", fake_seed)
    monkeypatch.setattr(ResearchWorkspaceService, "strategy_research_summary", fake_summary)
    monkeypatch.setattr(ResearchWorkspaceService, "strategy_research", fake_full)

    app = create_app()
    strategy_route = None
    for route in app.routes:
        if getattr(route, "path", None) == "/api/strategy-research":
            strategy_route = route
            break
        original_router = getattr(route, "original_router", None)
        if original_router is not None:
            strategy_route = next(
                (item for item in original_router.routes if getattr(item, "path", None) == "/api/strategy-research"),
                None,
            )
            if strategy_route is not None:
                break
    assert strategy_route is not None

    assert strategy_route.endpoint(summary=True, refresh=False, fast=False, db=None) == [
        {"strategy_key": "FAST_SUMMARY"}
    ]
    assert calls == []
    assert strategy_route.endpoint(summary=False, refresh=False, fast=False, db=None) == [
        {"strategy_key": "FULL_RESEARCH"}
    ]
    assert calls == []
    assert strategy_route.endpoint(summary=True, refresh=True, fast=False, db=None) == [
        {"strategy_key": "FAST_SUMMARY"}
    ]
    assert calls == ["seed"]


def test_strategy_research_workbench_aggregates_fast_reads_without_seed(db, monkeypatch):
    calls = []

    monkeypatch.setattr("app.api.routes_core_trading.beijing_today", lambda: date(2026, 6, 27))
    monkeypatch.setattr(DailyPlanService, "seed_strategies", lambda self: calls.append("seed"))
    monkeypatch.setattr(
        ResearchWorkspaceService,
        "strategy_research_summary",
        lambda self: calls.append("summary") or [{"strategy_key": "FAST_SUMMARY"}],
    )
    monkeypatch.setattr(
        ResearchWorkspaceService,
        "strategy_route_research",
        lambda self: calls.append("routes") or [{"route_regime": "WEAK"}],
    )
    monkeypatch.setattr(
        ResearchWorkspaceService,
        "strategy_complementarity",
        lambda self: calls.append("complementarity") or {"status": "PARTIAL_COMPLEMENT"},
    )
    monkeypatch.setattr(
        ResearchReadinessService,
        "report",
        lambda self: calls.append("readiness") or {"status": "READY"},
    )
    monkeypatch.setattr(
        DailyPlanService,
        "get",
        lambda self, trade_date=None: calls.append(("daily_plan", trade_date)) or {
            "trade_date": "2098-03-08",
            "run_id": "combo-run",
            "research_combo_summary": {
                "target_slots": 4,
                "stock_slots": 4,
                "cash_reserve_slots": 0,
                "next_iteration_action": "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS",
                "monitoring_summary": {
                    "reference_reclaim_status": "ALL_REFERENCE_RECLAIM_PENDING",
                    "reference_reclaimed_count": 0,
                    "reference_reclaim_pending_count": 4,
                },
                "iteration_backlog": [
                    {
                        "task_id": "SECTOR_ROUTE:REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS",
                        "research_sleeve": "SECTOR_ROUTE",
                        "next_step": "WAIT_FOR_LIVE_MATURITY_THEN_TEST_ENTRY_WAIT",
                        "execution_gate": {"can_execute_now": False, "blocked_reason": "TRIAL_NOT_MATURE_YET"},
                        "evidence_snapshot": {"average_floating_return_pct": -2.5},
                        "forward_validation_eligible": False,
                    }
                ],
                "portfolio_status": {
                    "status": "ITERATION_REVIEW_REQUIRED",
                    "readiness": "RUNNING_RESEARCH_TRIAL",
                    "recommended_action": "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS",
                    "priority_sleeve": "SECTOR_ROUTE",
                    "priority_score": 115,
                    "slot_fill_ratio": 1.0,
                    "observed_ratio": 1.0,
                    "next_review_date": "2098-03-17",
                    "monitoring_warning": "ALL_FLOATING_LOSS",
                    "average_floating_return_pct": -2.5,
                    "reason_codes": ["FIRST_DAY_LOSS_HISTORICAL_WEAKNESS"],
                },
                "forward_progress": {
                    "status": "FORWARD_SAMPLE_INSUFFICIENT",
                    "next_action": "ACCUMULATE_AND_MATURE_RESEARCH_TRIALS",
                    "mature": 0,
                    "pending": 4,
                    "mature_sample_gap_minimum": 10,
                    "mature_sample_gap_target": 40,
                    "minimum_progress_ratio": 0.0,
                    "target_progress_ratio": 0.0,
                },
                "sample_acquisition_plan": {
                    "status": "SAMPLE_ACCUMULATION_RUNNING",
                    "primary_action": "WAIT_FOR_PENDING_TRIAL_MATURITY",
                    "can_run_now": False,
                    "blocked_reason": "TRIAL_NOT_MATURE_YET",
                    "priority_sleeve": "SECTOR_ROUTE",
                    "next_review_date": "2098-03-17",
                    "mature_samples": 0,
                    "pending_samples": 4,
                    "minimum_required_mature_samples": 10,
                    "mature_sample_gap_minimum": 10,
                    "sleeve_targets": [
                        {
                            "research_sleeve": "SECTOR_ROUTE",
                            "acquisition_action": "WAIT_FOR_PENDING_TRIAL_MATURITY",
                            "minimum_gap": 5,
                            "target_gap": 20,
                        }
                    ],
                    "forward_validation_eligible": False,
                },
                "mature_preview": {
                    "status": "MATURE_REVIEW_UPCOMING",
                    "primary_action": "WAIT_UNTIL_NEXT_REVIEW_DATE",
                    "can_run_now": False,
                    "blocked_reason": "TRIAL_NOT_MATURE_YET",
                    "next_review_date": "2098-03-17",
                    "preview_count": 2,
                    "current_mature": 0,
                    "projected_mature_after_review": 2,
                    "current_mature_sample_gap_minimum": 10,
                    "projected_mature_sample_gap_minimum": 8,
                    "data_readiness": {
                        "status": "WAITING_FOR_REVIEW_DATE",
                        "ready_count": 0,
                        "waiting_count": 2,
                        "missing_count": 0,
                        "items": [],
                        "forward_validation_eligible": False,
                    },
                    "execution_plan": {
                        "status": "WAITING_FOR_REVIEW_DATE",
                        "primary_action": "WAIT_UNTIL_NEXT_REVIEW_DATE",
                        "can_execute_now": False,
                        "blocked_reason": "TRIAL_NOT_MATURE_YET",
                    },
                    "preview_symbols": [{"symbol": "009961", "research_sleeve": "SECTOR_ROUTE"}],
                    "forward_validation_eligible": False,
                },
            },
        },
    )

    payload = strategy_research_workbench(refresh=False, db=db)

    assert payload["status"] == "READY"
    assert payload["summary_mode"] is True
    assert payload["strategies"] == [{"strategy_key": "FAST_SUMMARY"}]
    assert payload["routes"] == [{"route_regime": "WEAK"}]
    assert payload["complementarity"] == {"status": "PARTIAL_COMPLEMENT"}
    assert payload["readiness"] == {"status": "READY"}
    assert payload["daily_plan_combo"]["status"] == "ITERATION_REVIEW_REQUIRED"
    assert payload["daily_plan_combo"]["priority_sleeve"] == "SECTOR_ROUTE"
    assert payload["daily_plan_combo"]["stock_slots"] == 4
    assert payload["daily_plan_combo"]["next_review_date"] == "2098-03-17"
    assert payload["daily_plan_combo"]["reference_reclaim_status"] == "ALL_REFERENCE_RECLAIM_PENDING"
    assert payload["daily_plan_combo"]["forward_progress_status"] == "FORWARD_SAMPLE_INSUFFICIENT"
    assert payload["daily_plan_combo"]["mature_samples"] == 0
    assert payload["daily_plan_combo"]["pending_samples"] == 4
    assert payload["daily_plan_combo"]["mature_sample_gap_minimum"] == 10
    assert payload["daily_plan_combo"]["mature_sample_gap_target"] == 40
    assert payload["daily_plan_combo"]["sample_plan_status"] == "SAMPLE_ACCUMULATION_RUNNING"
    assert payload["daily_plan_combo"]["sample_plan_primary_action"] == "WAIT_FOR_PENDING_TRIAL_MATURITY"
    assert payload["daily_plan_combo"]["mature_preview_status"] == "MATURE_REVIEW_UPCOMING"
    assert payload["daily_plan_combo"]["mature_preview_count"] == 2
    assert payload["daily_plan_combo"]["mature_preview_data_status"] == "WAITING_FOR_REVIEW_DATE"
    assert payload["daily_plan_combo"]["mature_execution_status"] == "WAITING_FOR_REVIEW_DATE"
    assert payload["daily_plan_combo"]["mature_execution_primary_action"] == "WAIT_UNTIL_NEXT_REVIEW_DATE"
    assert payload["daily_plan_combo"]["mature_execution_can_execute_now"] is False
    assert payload["daily_plan_combo"]["projected_mature_after_review"] == 2
    assert payload["daily_plan_combo"]["projected_mature_sample_gap_minimum"] == 8
    current = payload["daily_plan_combo"]["current_research_combo_candidate"]
    assert current["candidate_key"] == "trend_ex_cyclical_combo_context_source_163_93_v1"
    assert current["status"] == "PRODUCTION_CANDIDATE_GATED"
    assert current["production_candidate"] is True
    assert current["production_ready"] is False
    assert current["production_promotion_gate"]["status"] == "BLOCKED_FORMAL_GATE"
    assert current["production_promotion_gate"]["can_trade"] is False
    assert current["launch_scope"] == "RESEARCH_PAPER_ONLY"
    assert current["recommended_research_slots"] == 4
    assert current["metrics"]["selected_sample_count"] == 163
    assert current["metrics"]["signal_date_count"] == 93
    assert current["metrics"]["managed_average_return"] == pytest.approx(7.5262)
    assert current["concentration_warning"]["dates_with_two_trend_count"] == 5
    assert current["concentration_warning"]["max_year_share_pct"] == pytest.approx(42.9448)
    assert current["concentration_warning"]["flags"] == []
    assert current["superseded_candidate"]["candidate_key"] == "trend_ex_cyclical_combo_remove_one_156_89_v1"
    assert current["rollback_plan"]["status"] == "SUPERSEDED_CANDIDATE_ARCHIVED"
    assert current["decision"]["status"] == "PRODUCTION_CANDIDATE_GATED"
    assert current["decision"]["previous_research_status"] == "SWITCH_TO_CONTEXT_SOURCE_163_93_RESEARCH_PAPER_ONLY"
    assert current["pivot_audit"]["context_improvements"] == [
        "sample_count_delta",
        "signal_date_delta",
        "trade_win_rate_delta_pct",
        "trade_average_return_delta_pct",
        "average_date_return_delta_pct",
        "max_year_share_delta_pct",
    ]
    assert current["pivot_audit"]["context_regressions"] == []
    assert [item["candidate_key"] for item in current["rollback_candidates"]] == [
        "trend_ex_cyclical_combo_remove_one_156_89_v1",
        "trend_ex_cyclical_combo_mitigation_157_90_v1",
        "trend_ex_cyclical_combo_primary_150_90_v1",
    ]
    assert [item["candidate_key"] for item in current["archived_research_candidates"]] == [
        "trend_ex_cyclical_combo_remove_one_156_89_v1",
        "trend_ex_cyclical_combo_mitigation_157_90_v1",
        "trend_ex_cyclical_combo_primary_150_90_v1",
    ]
    assert current["safe_to_trade"] is False
    assert current["creates_position"] is False
    assert current["places_order"] is False
    assert (
        current["legacy_candidate"]["sector_capacity_exit_variant"]
        == "cat_stop_8_time_exit_20d"
    )
    assert (
        current["legacy_candidate"]["decision"]["promotion_blocker"]
        == "NEEDS_REAL_FORWARD_MATURE_OUTCOMES"
    )
    comparison = current["legacy_candidate"]["return_comparison"]
    comparison_by_key = {item["key"]: item for item in comparison}
    assert comparison_by_key["left_tail_mae_guard_12"]["uses_future_mae"] is True
    assert comparison_by_key["left_tail_mae_guard_12"]["recommendation"] == "KEEP_AS_DIAGNOSTIC_NOT_FORMAL_RULE"
    assert comparison_by_key["cat_stop_8_time_exit_20d_first_loss_wait"]["uses_future_mae"] is False
    assert comparison_by_key["cat_stop_8_time_exit_20d_first_loss_wait"]["meets_average_return_target"] is True
    assert comparison_by_key["cat_stop_8_time_exit_20d_first_loss_wait"]["meets_worst_return_target"] is True
    assert comparison_by_key["cat_stop_8_time_exit_12d"]["recommendation"] == "DO_NOT_USE_AS_DEFAULT"
    lines = {
        item["key"]: item for item in current["legacy_candidate"]["research_lines"]
    }
    assert lines["stop8_controlled_proxy"]["status"] == "EXECUTION_LEFT_TAIL_REWORK_REQUIRED"
    assert lines["sector_route_convex_sleeve"]["status"] == "CONVEX_RESEARCH_SLEEVE_CANDIDATE"
    assert lines["sector_route_convex_sleeve"]["risk_budget"]["maximum_research_position_pct"] == pytest.approx(3.0)
    assert lines["sector_route_convex_sleeve"]["risk_budget"]["maximum_combo_slots"] == 1
    assert payload["daily_plan_combo"]["forward_validation_eligible"] is False
    assert payload["sample_acquisition_plan"]["status"] == "SAMPLE_ACCUMULATION_RUNNING"
    assert payload["sample_acquisition_plan"]["sleeve_targets"][0]["research_sleeve"] == "SECTOR_ROUTE"
    assert payload["mature_preview"]["status"] == "MATURE_REVIEW_UPCOMING"
    assert payload["mature_preview"]["forward_validation_eligible"] is False
    assert payload["action_plan"]["primary_action"] == "PREPARE_ENTRY_WAIT_EXPERIMENT_AFTER_MATURITY"
    assert payload["action_plan"]["can_run_now"] is False
    assert payload["action_plan"]["blocked_reason"] == "TRIAL_NOT_MATURE_YET"
    assert payload["action_plan"]["next_review_date"] == "2098-03-17"
    assert payload["action_plan"]["priority_sleeve"] == "SECTOR_ROUTE"
    assert payload["action_plan"]["target_endpoint"] is None
    assert payload["action_plan"]["safe_to_trade"] is False
    assert payload["action_plan"]["forward_validation_eligible"] is False
    assert payload["iteration_backlog"][0]["task_id"] == "SECTOR_ROUTE:REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS"
    assert payload["iteration_backlog"][0]["execution_gate"]["can_execute_now"] is False
    assert payload["iteration_backlog"][0]["forward_validation_eligible"] is False
    assert payload["errors"] == {}
    assert calls == ["summary", "routes", "complementarity", "readiness", ("daily_plan", date(2026, 6, 27))]

    payload = strategy_research_workbench(refresh=True, db=db)
    assert payload["status"] == "READY"
    assert calls[5:10] == ["seed", "summary", "routes", "complementarity", "readiness"]


def test_strategy_research_workbench_fast_mode_skips_slow_sections(db, monkeypatch):
    calls = []

    def fail_slow(name):
        def inner(*args, **kwargs):
            raise AssertionError(f"fast workbench must not call {name}")

        return inner

    monkeypatch.setattr(ResearchWorkspaceService, "strategy_research_summary", fail_slow("strategy_research_summary"))
    monkeypatch.setattr(ResearchWorkspaceService, "strategy_route_research", fail_slow("strategy_route_research"))
    monkeypatch.setattr(ResearchWorkspaceService, "strategy_complementarity", fail_slow("strategy_complementarity"))
    monkeypatch.setattr(ResearchReadinessService, "report", fail_slow("readiness"))
    monkeypatch.setattr(DailyPlanService, "seed_strategies", lambda self: calls.append("seed"))
    monkeypatch.setattr(
        "app.api.routes_core_trading._strategy_workbench_daily_plan_bridge_fast",
        lambda db: calls.append("fast_bridge") or {
            "daily_plan_combo": {
                "status": "RESEARCH_COMBO_RUNNING",
                "readiness": "RUNNING_RESEARCH_TRIAL",
                "recommended_action": "WAIT_FOR_PENDING_TRIAL_MATURITY",
                "current_research_combo_candidate": {"candidate_key": "combo-fast"},
            },
            "action_plan": {"primary_action": "WAIT_FOR_PENDING_TRIAL_MATURITY", "safe_to_trade": False},
            "sample_acquisition_plan": {"status": "SAMPLE_ACCUMULATION_RUNNING"},
            "mature_preview": {"status": "FAST_SUMMARY_REVIEW_UPCOMING"},
            "iteration_backlog": [],
            "trial_recommendations": [{"thesis_id": "trial-fast", "symbol": "009961"}],
            "current_research_combo_candidate": {
                "candidate_key": "combo-fast",
                "status": "PRODUCTION_CANDIDATE_GATED",
                "metrics": {
                    "selected_sample_count": 163,
                    "managed_win_rate": 65.6442,
                    "managed_average_return": 7.5262,
                },
                "production_promotion_gate": {
                    "status": "BLOCKED_FORMAL_GATE",
                    "can_trade": False,
                    "can_create_position": False,
                    "can_place_order": False,
                    "required_next_action": "WAIT_FOR_TRIAL_MATURITY",
                },
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "slot_review": {"metrics": {"selected_sample_count": 999}, "full_rows": list(range(50))},
                "historical_evidence": {"rows": list(range(50))},
                "legacy_candidate": {"candidate_key": "legacy-heavy"},
                "backup_candidate": {"candidate_key": "backup-heavy"},
                "rollback_candidates": [{"candidate_key": "rollback-heavy"}],
                "archived_research_candidates": [{"candidate_key": "archived-heavy"}],
                "pivot_audit": {"comparison": {"large": list(range(50))}},
            },
            "bridge_mode": "FAST_SUMMARY",
        },
    )

    payload = strategy_research_workbench(refresh=False, fast=True, db=db)

    assert calls == ["fast_bridge"]
    assert payload["status"] == "READY"
    assert payload["fast_mode"] is True
    assert payload["bridge_mode"] == "FAST_SUMMARY"
    assert payload["routes"] == []
    assert payload["complementarity"] is None
    assert payload["readiness"] is None
    assert payload["strategies"][0]["strategy_key"] == "PRODUCTION_SWITCH_CURRENT_CANDIDATE"
    assert payload["strategies"][0]["fast_mode"] is True
    assert payload["strategies"][0]["replay_sample_count"] == 163
    assert payload["trial_recommendations"][0]["symbol"] == "009961"
    assert payload["current_research_combo_candidate"]["candidate_key"] == "combo-fast"
    assert payload["current_research_combo_candidate"]["label"] == "combo-fast"
    assert payload["current_research_combo_candidate"]["metrics"]["selected_sample_count"] == 163
    assert payload["current_research_combo_candidate"]["production_promotion_gate"]["can_trade"] is False
    assert payload["current_research_combo_candidate"]["safe_to_trade"] is False
    assert (
        payload["daily_plan_combo"]["current_research_combo_candidate"]
        == payload["current_research_combo_candidate"]
    )
    assert (
        payload["strategies"][0]["current_research_combo_candidate"]
        == payload["current_research_combo_candidate"]
    )
    bulky_keys = {
        "slot_review",
        "historical_evidence",
        "legacy_candidate",
        "backup_candidate",
        "rollback_candidates",
        "archived_research_candidates",
        "pivot_audit",
    }
    assert bulky_keys.isdisjoint(payload["current_research_combo_candidate"])
    assert bulky_keys.isdisjoint(payload["daily_plan_combo"]["current_research_combo_candidate"])
    assert bulky_keys.isdisjoint(payload["strategies"][0]["current_research_combo_candidate"])
    assert payload["errors"] == {}

    payload = strategy_research_workbench(refresh=True, fast=True, db=db)
    assert calls == ["fast_bridge", "seed", "fast_bridge"]
    assert payload["status"] == "READY"
    assert payload["fast_mode"] is True
    assert payload["routes"] == []
    assert payload["complementarity"] is None
    assert payload["readiness"] is None


def test_strategy_research_daily_plan_bridge_reads_combo_without_research_summaries(db, monkeypatch):
    db.add(
        DailyPlanRunRecord(
            run_id="fast-bridge-run",
            trade_date=date(2098, 4, 6),
            status="COMPLETED",
            completed_steps_json=["STRATEGY_SCAN"],
            summary_json={"signal_date": "2098-04-05"},
        )
    )
    for idx, symbol in enumerate(["009961", "009962", "009963", "009964"]):
        item = thesis(f"fast-bridge-{symbol}", symbol, strategy_key="SECTOR_ROUTE_RESEARCH")
        item.signal_date = date(2098, 4, 5)
        item.score = 100 - idx
        item.reference_price = 10 + idx
        item.features_json = {
            "recommendation_tier": "RESEARCH_TRIAL",
            "research_sleeve": "SECTOR_ROUTE",
            "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
            "forward_validation_eligible": False,
        }
        db.add(item)
        db.add(
            DailyBarRecord(
                symbol=symbol,
                trade_date=date(2098, 4, 6),
                open=9 + idx,
                high=9.5 + idx,
                low=8.8 + idx,
                close=9 + idx,
                qfq_high=9.5 + idx,
                qfq_close=9 + idx,
                volume=100000,
                amount=1000000,
                trade_status="TRADING",
                is_st=False,
                source="TEST",
                quality_status="VALID",
            )
        )
    db.flush()

    payload = strategy_research_daily_plan_bridge(db=db)

    assert payload["trade_date"] == "2098-04-06"
    assert payload["signal_date"] == "2098-04-05"
    assert payload["status"] == "RESEARCH_COMBO_RUNNING"
    assert payload["combo_status"] == "RESEARCH_COMBO_RUNNING"
    assert payload["trial_count"] == 4
    assert payload["stock_slots"] == 4
    assert payload["pending_samples"] == 4
    assert payload["mature_samples"] == 0
    assert payload["priority_sleeve"] == "SECTOR_ROUTE"
    assert payload["recommended_action"] == "WAIT_FOR_PENDING_TRIAL_MATURITY"
    assert payload["observation_status"] == "PENDING_OBSERVATION_NOT_MATURE_OUTCOME"
    assert payload["daily_plan_combo"]["trade_date"] == "2098-04-06"
    assert payload["bridge_mode"] == "FAST_SUMMARY"
    assert payload["daily_plan_combo"]["status"] == "RESEARCH_COMBO_RUNNING"
    assert payload["daily_plan_combo"]["priority_sleeve"] == "SECTOR_ROUTE"
    assert payload["daily_plan_combo"]["stock_slots"] == 4
    assert payload["daily_plan_combo"]["pending_samples"] == 4
    assert payload["daily_plan_combo"]["mature_sample_gap_target"] == 40
    assert payload["daily_plan_combo"]["monitoring_warning"] == "ALL_FLOATING_LOSS"
    assert payload["daily_plan_combo"]["reference_reclaim_status"] == "ALL_REFERENCE_RECLAIM_PENDING"
    assert payload["daily_plan_combo"]["observation_status"] == "PENDING_OBSERVATION_NOT_MATURE_OUTCOME"
    assert payload["daily_plan_combo"]["average_floating_return_pct"] == pytest.approx(-8.7791, abs=0.0001)
    current = payload["daily_plan_combo"]["current_research_combo_candidate"]
    assert current["candidate_key"] == "trend_ex_cyclical_combo_context_source_163_93_v1"
    assert current["recommended_research_slots"] == 4
    assert current["backup_candidate"]["candidate_key"] == "trend_ex_cyclical_combo_mitigation_157_90_v1"
    assert current["superseded_candidate"]["candidate_key"] == "trend_ex_cyclical_combo_remove_one_156_89_v1"
    assert [item["candidate_key"] for item in current["rollback_candidates"]] == [
        "trend_ex_cyclical_combo_remove_one_156_89_v1",
        "trend_ex_cyclical_combo_mitigation_157_90_v1",
        "trend_ex_cyclical_combo_primary_150_90_v1",
    ]
    assert current["formal_daily_plan_slots"] == {"selected_stock_slots": 0, "cash_reserve_slots": 4, "target_slots": 4}
    assert (
        current["legacy_candidate"]["sector_capacity_exit_variant"]
        == "cat_stop_8_time_exit_20d"
    )
    assert (
        payload["current_research_combo_candidate"]["candidate_key"]
        == "trend_ex_cyclical_combo_context_source_163_93_v1"
    )
    assert payload["current_research_combo_candidate"]["metrics"]["managed_average_return"] == pytest.approx(7.5262)
    assert payload["current_research_combo_candidate"]["metrics"]["worst_date_return"] == pytest.approx(-4.4026)
    legacy = payload["current_research_combo_candidate"]["legacy_candidate"]
    assert legacy["average_managed_return"] == pytest.approx(7.84)
    assert legacy["worst_window_return"] == pytest.approx(-8.19)
    assert (
        legacy["comparison_summary"]["best_executable_key"]
        == "cat_stop_8_time_exit_20d_first_loss_wait"
    )
    assert (
        legacy["comparison_summary"]["diagnostic_upper_bound_key"]
        == "left_tail_mae_guard_12"
    )
    assert (
        legacy["comparison_summary"]["line_split"]
        == "8%/20 日已拆成 left-tail controlled proxy 与 high-convexity sleeve 两条研究线。"
    )
    assert (
        legacy["target"]["minimum_average_managed_return"]
        == pytest.approx(6.3)
    )
    assert payload["current_research_combo_candidate"]["forward_validation_eligible"] is False
    assert payload["action_plan"]["primary_action"] == "WAIT_FOR_TRIAL_MATURITY"
    assert payload["sample_acquisition_plan"]["status"] == "SAMPLE_ACCUMULATION_RUNNING"
    assert payload["sample_acquisition_plan"]["monitoring_summary"]["negative_count"] == 4
    assert payload["mature_preview"]["status"] == "FAST_SUMMARY_REVIEW_UPCOMING"
    assert payload["monitoring_summary"]["status"] == "FAST_PENDING_MONITORING_READY"
    assert payload["monitoring_summary"]["source"] == "FAST_BRIDGE_DAILY_BARS"
    assert payload["monitoring_summary"]["scope"] == "PENDING_TRIAL_MONITORING_ONLY"
    assert payload["monitoring_summary"]["outcome_status"] == "PENDING_OBSERVATION_NOT_MATURE_OUTCOME"
    assert payload["monitoring_summary"]["observed"] == 4
    assert payload["monitoring_summary"]["reference_reclaim_pending_count"] == 4
    assert payload["observation_boundary"]["scope"] == "PENDING_TRIAL_MONITORING_ONLY"
    assert payload["observation_boundary"]["forward_validation_eligible"] is False
    assert len(payload["trial_recommendations"]) == 4
    assert payload["trial_recommendations"][0]["symbol"] == "009961"
    assert payload["trial_recommendations"][0]["research_sleeve"] == "SECTOR_ROUTE"
    assert payload["trial_recommendations"][0]["entry_low"] == 9.8
    assert payload["trial_recommendations"][0]["take_profit_1"] == 11
    assert payload["trial_recommendations"][0]["monitoring_status"] == "FLOATING_LOSS"
    assert payload["trial_recommendations"][0]["observation_status"] == "PENDING_OBSERVATION_NOT_MATURE_OUTCOME"
    assert payload["trial_recommendations"][0]["forward_validation_eligible"] is False
    assert payload["pending_monitoring"][0]["status"] == "FLOATING_LOSS"
    assert payload["regime_allocation"]["actual_sleeve_counts"] == {"SECTOR_ROUTE": 4}
    assert payload["iteration_backlog"] == []
    assert payload["safe_to_trade"] is False
    assert payload["forward_validation_eligible"] is False


def test_strategy_research_daily_plan_bridge_skips_empty_today_plan(db, monkeypatch):
    db.add(
        DailyPlanRunRecord(
            run_id="empty-weekend-plan",
            trade_date=date(2098, 4, 7),
            status="PENDING",
            completed_steps_json=[],
            summary_json={},
        )
    )
    db.add(
        DailyPlanRunRecord(
            run_id="latest-research-combo-plan",
            trade_date=date(2098, 4, 6),
            status="COMPLETED",
            completed_steps_json=["STRATEGY_SCAN"],
            summary_json={"signal_date": "2098-04-05"},
        )
    )
    for idx, symbol in enumerate(["009971", "009972", "009973", "009974"]):
        item = thesis(f"latest-combo-{symbol}", symbol, strategy_key="SECTOR_ROUTE_RESEARCH")
        item.signal_date = date(2098, 4, 5)
        item.score = 100 - idx
        item.reference_price = 10 + idx
        item.features_json = {
            "recommendation_tier": "RESEARCH_TRIAL",
            "research_sleeve": "SECTOR_ROUTE",
            "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
            "forward_validation_eligible": False,
        }
        db.add(item)
    db.flush()
    monkeypatch.setattr("app.api.routes_core_trading.beijing_today", lambda: date(2098, 4, 7))

    payload = strategy_research_daily_plan_bridge(db=db)

    assert payload["trade_date"] == "2098-04-06"
    assert payload["signal_date"] == "2098-04-05"
    assert payload["status"] == "RESEARCH_COMBO_RUNNING"
    assert payload["trial_count"] == 4
    assert payload["stock_slots"] == 4
    assert payload["cash_reserve_slots"] == 0
    assert [item["symbol"] for item in payload["trial_recommendations"]] == [
        "009971",
        "009972",
        "009973",
        "009974",
    ]
    assert payload["forward_validation_eligible"] is False


def test_strategy_research_daily_plan_bridge_full_mode_keeps_full_combo_snapshot(db, monkeypatch):
    expected_trade_date = date(2098, 4, 7)
    calls = []
    monkeypatch.setattr("app.api.routes_core_trading.beijing_today", lambda: expected_trade_date)

    monkeypatch.setattr(
        DailyPlanService,
        "get",
        lambda self, trade_date=None: calls.append(("daily_plan", trade_date)) or {
            "trade_date": date(2098, 4, 6),
            "run_id": "bridge-run",
            "research_combo_summary": {
                "target_slots": 4,
                "stock_slots": 4,
                "cash_reserve_slots": 0,
                "portfolio_status": {
                    "status": "ITERATION_REVIEW_REQUIRED",
                    "recommended_action": "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS",
                    "priority_sleeve": "SECTOR_ROUTE",
                    "observed_ratio": 1.0,
                    "next_review_date": "2098-04-16",
                    "average_floating_return_pct": -2.2,
                },
                "forward_progress": {"mature": 0, "pending": 4, "mature_sample_gap_target": 40},
                "sample_acquisition_plan": {
                    "status": "SAMPLE_ACCUMULATION_RUNNING",
                    "primary_action": "WAIT_FOR_PENDING_TRIAL_MATURITY",
                    "forward_validation_eligible": False,
                },
                "mature_preview": {
                    "status": "MATURE_REVIEW_UPCOMING",
                    "preview_count": 2,
                    "execution_plan": {
                        "status": "WAITING_FOR_REVIEW_DATE",
                        "primary_action": "WAIT_UNTIL_NEXT_REVIEW_DATE",
                        "can_execute_now": False,
                    },
                    "forward_validation_eligible": False,
                },
                "iteration_backlog": [{"task_id": "SECTOR_ROUTE:REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS"}],
            },
        },
    )

    payload = strategy_research_daily_plan_bridge(fast=False, db=db)

    assert payload["daily_plan_combo"]["status"] == "ITERATION_REVIEW_REQUIRED"
    assert payload["daily_plan_combo"]["average_floating_return_pct"] == -2.2
    assert payload["action_plan"]["primary_action"] == "PREPARE_ENTRY_WAIT_EXPERIMENT_AFTER_MATURITY"
    assert payload["mature_preview"]["status"] == "MATURE_REVIEW_UPCOMING"
    assert payload["iteration_backlog"][0]["task_id"] == "SECTOR_ROUTE:REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS"
    assert calls == [("daily_plan", expected_trade_date)]


def test_strategy_research_combo_allocation_evidence_runs_on_demand(db, monkeypatch):
    calls = []

    item = thesis("combo-evidence-window", "009991", strategy_key="SECTOR_ROUTE_RESEARCH")
    item.signal_date = date(2098, 4, 17)
    item.origin = "DAILY_PLAN"
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "SECTOR_ROUTE",
        "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
        "forward_validation_eligible": False,
    }
    db.add(item)
    db.add(
        DailyPlanRunRecord(
            run_id="combo-evidence-bridge-plan",
            trade_date=date(2098, 4, 18),
            status="COMPLETED",
            completed_steps_json=["STRATEGY_SCAN"],
            summary_json={"signal_date": date(2098, 4, 17).isoformat()},
        )
    )
    db.flush()

    def fake_get(self, trade_date=None):
        return {
            "trade_date": date(2098, 4, 18),
            "research_combo_summary": {
                "status": "ITERATION_REVIEW_REQUIRED",
                "recommended_action": "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS",
                "stock_slots": 4,
                "cash_reserve_slots": 0,
                "regime_allocation": {
                    "status": "FILLED",
                    "recommended_action": "WAIT_FOR_TRIAL_MATURITY",
                    "planned_sleeve_limits": {"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2},
                    "actual_sleeve_counts": {"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2},
                },
                "forward_progress": {
                    "mature": 0,
                    "pending": 4,
                    "mature_sample_gap_minimum": 10,
                    "mature_sample_gap_target": 40,
                },
                "sample_acquisition_plan": {
                    "status": "WAIT_FOR_PENDING_TRIAL_MATURITY",
                    "primary_action": "WAIT_FOR_PENDING_TRIAL_MATURITY",
                    "can_run_now": False,
                },
                "review_schedule": {"next_review_date": "2098-04-27"},
                "mature_preview": {
                    "status": "MATURE_REVIEW_UPCOMING",
                    "preview_count": 2,
                    "review_date": "2098-04-27",
                    "execution_plan": {
                        "status": "WAITING_FOR_REVIEW_DATE",
                        "primary_action": "WAIT_UNTIL_NEXT_REVIEW_DATE",
                        "can_execute_now": False,
                    },
                },
                "portfolio_status": {"status": "ITERATION_REVIEW_REQUIRED"},
            },
        }

    def fake_allocation(self, *, start, end):
        calls.append(("allocation", start, end))
        return {
            "recommended_action": "NO_EXISTING_ALLOCATION_PASSES_START_REPLACEMENT_SLEEVE_RESEARCH",
            "top_candidates": [
                {
                    "name": "sector_route_only_2_0",
                    "description": "只保留行业轮动",
                    "gate": "QUALITY_FAILED",
                    "blockers": ["WIN_RATE_TOO_LOW", "REPLACEMENT_SLEEVE_REQUIRED"],
                    "replacement_slot_count": 4,
                    "metrics": {
                        "managed_sample_count": 16,
                        "managed_win_rate": 50.0,
                        "managed_average_return": 5.28,
                    },
                    "sleeves": [
                        {
                            "research_sleeve": "SECTOR_ROUTE",
                            "managed_sample_count": 16,
                            "managed_average_return": 5.28,
                        }
                    ],
                }
            ],
        }

    def fake_defensive(self, *, start, end):
        calls.append(("defensive", start, end))
        return {
            "recommended_action": "PILOT_DEFENSIVE_REPLACEMENT_IN_DAILY_PLAN_RESEARCH_SELECTION",
            "top_candidates": [
                {
                    "name": "defensive_core_lowvol_rs",
                    "description": "防守低波RS",
                    "gate": "DEFENSIVE_REPLACEMENT_CANDIDATE",
                    "blockers": [],
                    "metrics": {
                        "managed_sample_count": 44,
                        "managed_win_rate": 61.36,
                        "managed_average_return": 3.75,
                    },
                }
            ],
            "top_combo_candidates": [
                {
                    "name": "combo_defensive_core_lowvol_rs_2_0_2",
                    "description": "SECTOR_ROUTE=2 / DEFENSIVE_REPLACEMENT=2",
                    "gate": "ALLOCATION_CANDIDATE",
                    "blockers": ["REPLACEMENT_SLEEVE_REQUIRED"],
                    "replacement_slot_count": 4,
                    "metrics": {
                        "managed_sample_count": 46,
                        "managed_win_rate": 60.87,
                        "managed_average_return": 4.28,
                    },
                    "sleeves": [
                        {
                            "research_sleeve": "DEFENSIVE_REPLACEMENT",
                            "managed_sample_count": 44,
                            "managed_average_return": 3.75,
                        },
                        {
                            "research_sleeve": "SECTOR_ROUTE",
                            "managed_sample_count": 16,
                            "managed_average_return": 5.28,
                        },
                    ],
                }
            ],
        }

    def fake_candidate_allocation(self, *, start, end):
        calls.append(("candidate_allocation", start, end))
        return {
            "decision": {
                "status": "CANDIDATE_ALLOCATION_READY_FOR_DAILY_PLAN_TRIAL",
                "primary_action": "PILOT_TOP_CANDIDATE_ALLOCATION_IN_DAILY_PLAN_RESEARCH",
                "top_variant": "core_defensive_2_sector_capacity_2_cash",
            },
            "candidate_sources": {
                "defensive_rule": "defensive_core_lowvol_rs",
                "sector_capacity_exit_variant": "cat_stop_15_time_exit_12d",
                "cash_policy": "FILL_OPEN_SLOTS_WITH_CASH_RESERVE",
            },
            "top_candidates": [
                {
                    "name": "core_defensive_2_sector_capacity_2_cash",
                    "description": "核心防守=2 / 行业路由容量候选=2",
                    "gate": "ALLOCATION_CANDIDATE",
                    "candidate_gate": "ALLOCATION_CANDIDATE",
                    "cash_reserve_slot_count": 4,
                    "cash_reserve_ratio": 0.2,
                    "decision_metrics": {
                        "managed_sample_count": 49,
                        "managed_win_rate": 61.22,
                        "managed_average_return": 3.58,
                    },
                }
            ],
        }

    monkeypatch.setattr(DailyPlanService, "research_combo_allocation_experiment", fake_allocation)
    monkeypatch.setattr(DailyPlanService, "defensive_replacement_experiment", fake_defensive)
    monkeypatch.setattr(
        DailyPlanService,
        "research_combo_candidate_allocation_experiment",
        fake_candidate_allocation,
    )
    monkeypatch.setattr(DailyPlanService, "get", fake_get)

    payload = strategy_research_combo_allocation_evidence(
        start=date(2098, 4, 17),
        end=date(2098, 4, 17),
        include_defensive=True,
        include_candidate_allocation=True,
        db=db,
    )

    assert payload["status"] == "COMPLETED"
    assert payload["start"] == "2098-04-17"
    assert payload["end"] == "2098-04-17"
    assert payload["allocation"]["top_candidate"]["name"] == "sector_route_only_2_0"
    assert payload["defensive"]["top_sleeve_candidate"]["name"] == "defensive_core_lowvol_rs"
    assert payload["defensive"]["top_combo_candidate"]["gate"] == "ALLOCATION_CANDIDATE"
    assert payload["defensive"]["top_combo_candidate"]["metrics"]["managed_win_rate"] == 60.87
    assert payload["candidate_allocation"]["top_candidate"]["name"] == "core_defensive_2_sector_capacity_2_cash"
    assert payload["candidate_allocation"]["top_candidate"]["decision_metrics"]["managed_win_rate"] == 61.22
    assert (
        payload["current_research_combo_candidate"]["candidate_key"]
        == "trend_ex_cyclical_combo_context_source_163_93_v1"
    )
    assert payload["current_research_combo_candidate"]["launch_scope"] == "RESEARCH_PAPER_ONLY"
    assert payload["current_research_combo_candidate"]["metrics"]["selected_sample_count"] == 163
    assert (
        payload["current_research_combo_candidate"]["backup_candidate"]["candidate_key"]
        == "trend_ex_cyclical_combo_mitigation_157_90_v1"
    )
    assert (
        payload["current_research_combo_candidate"]["superseded_candidate"]["candidate_key"]
        == "trend_ex_cyclical_combo_remove_one_156_89_v1"
    )
    assert (
        payload["current_research_combo_candidate"]["decision"]["status"]
        == "PRODUCTION_CANDIDATE_GATED"
    )
    assert (
        payload["current_research_combo_candidate"]["decision"]["previous_research_status"]
        == "SWITCH_TO_CONTEXT_SOURCE_163_93_RESEARCH_PAPER_ONLY"
    )
    assert payload["current_research_combo_candidate"]["production_promotion_gate"]["can_trade"] is False
    assert payload["current_research_combo_candidate"]["safe_to_trade"] is False
    assert payload["current_research_combo_candidate"]["forward_validation_eligible"] is False
    legacy_current = payload["current_research_combo_candidate"]["legacy_candidate"]
    assert legacy_current["sector_capacity_exit_variant"] == "cat_stop_8_time_exit_20d"
    current_comparison = {
        item["key"]: item for item in legacy_current["return_comparison"]
    }
    assert current_comparison["cat_stop_8_time_exit_20d_first_loss_wait"][
        "average_managed_return"
    ] == pytest.approx(7.84)
    assert current_comparison["cat_stop_15_time_exit_10d_first_loss_wait"][
        "worst_window_return"
    ] == pytest.approx(-15.17)
    assert current_comparison["sector_reclaim_then_trail_8_12"]["meets_average_return_target"] is False
    assert payload["decision"]["status"] == "CANDIDATE_ALLOCATION_READY_FOR_DAILY_PLAN_TRIAL"
    assert payload["decision"]["primary_action"] == "PILOT_TOP_CANDIDATE_ALLOCATION_IN_DAILY_PLAN_RESEARCH"
    assert payload["decision"]["safe_to_trade"] is False
    assert payload["decision"]["forward_validation_eligible"] is False
    assert payload["daily_plan_bridge"]["trade_date"] == "2098-04-18"
    assert payload["daily_plan_bridge"]["allocation_status"] == "FILLED"
    assert payload["daily_plan_bridge"]["planned_sleeve_limits"] == {"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2}
    assert payload["daily_plan_bridge"]["actual_sleeve_counts"] == {"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2}
    assert payload["daily_plan_bridge"]["mature_samples"] == 0
    assert payload["daily_plan_bridge"]["pending_samples"] == 4
    assert payload["daily_plan_bridge"]["next_review_date"] == "2098-04-27"
    assert payload["daily_plan_bridge"]["mature_execution_status"] == "WAITING_FOR_REVIEW_DATE"
    assert payload["daily_plan_bridge"]["forward_validation_eligible"] is False
    alignment = payload["daily_plan_bridge"]["evidence_alignment"]
    assert alignment["status"] == "EVIDENCE_ALIGNED_WITH_DAILY_PLAN"
    assert alignment["primary_action"] == "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
    assert alignment["expected_sleeves"] == ["DEFENSIVE_REPLACEMENT", "SECTOR_ROUTE"]
    assert alignment["reason_codes"] == [
        "HISTORICAL_COMBO_CANDIDATE",
        "DAILY_PLAN_ALLOCATION_FILLED",
        "DAILY_PLAN_TRIAL_PENDING",
    ]
    assert alignment["forward_validation_eligible"] is False
    assert calls == [
        ("allocation", date(2098, 4, 17), date(2098, 4, 17)),
        ("defensive", date(2098, 4, 17), date(2098, 4, 17)),
        ("candidate_allocation", date(2098, 4, 17), date(2098, 4, 17)),
    ]

    calls.clear()
    payload = strategy_research_combo_allocation_evidence(
        include_defensive=True,
        include_candidate_allocation=True,
        db=db,
    )
    assert payload["status"] == "COMPLETED"
    assert all(isinstance(item[1], date) and isinstance(item[2], date) for item in calls)
    assert calls[0][0] == "allocation"
    assert calls[1][0] == "defensive"
    assert calls[2][0] == "candidate_allocation"


def test_strategy_research_workbench_degrades_partial_failure(db, monkeypatch):
    monkeypatch.setattr(ResearchWorkspaceService, "strategy_research_summary", lambda self: [{"strategy_key": "FAST"}])

    def fail_routes(self):
        raise RuntimeError("route slow")

    monkeypatch.setattr(ResearchWorkspaceService, "strategy_route_research", fail_routes)
    monkeypatch.setattr(
        ResearchWorkspaceService,
        "strategy_complementarity",
        lambda self: {"status": "PARTIAL_COMPLEMENT"},
    )
    monkeypatch.setattr(ResearchReadinessService, "report", lambda self: {"status": "READY"})
    monkeypatch.setattr(DailyPlanService, "get", lambda self, trade_date=None: {"research_combo_summary": {}})

    payload = strategy_research_workbench(refresh=False, db=db)

    assert payload["status"] == "PARTIAL"
    assert payload["strategies"] == [{"strategy_key": "FAST"}]
    assert payload["routes"] == []
    assert payload["complementarity"] == {"status": "PARTIAL_COMPLEMENT"}
    assert payload["readiness"] == {"status": "READY"}
    assert payload["daily_plan_combo"]["forward_validation_eligible"] is False
    assert payload["action_plan"]["primary_action"] == "NO_DAILY_PLAN_COMBO"
    assert payload["action_plan"]["can_run_now"] is True
    assert payload["action_plan"]["target_endpoint"] == "/api/daily-plan/run"
    assert payload["errors"] == {"routes": "route slow"}


def test_strategy_research_workbench_falls_back_to_latest_completed_daily_plan(db, monkeypatch):
    signal_date = date(2098, 3, 8)
    monkeypatch.setattr("app.api.routes_core_trading.beijing_today", lambda: date(2026, 6, 27))
    db.add(
        DailyPlanRunRecord(
            run_id="latest-combo-run",
            trade_date=signal_date,
            status="COMPLETED",
            completed_steps_json=["STRATEGY_SCAN"],
            summary_json={"signal_date": signal_date.isoformat()},
        )
    )
    db.flush()
    calls = []

    def fake_get(self, trade_date=None):
        calls.append(trade_date)
        if trade_date == signal_date:
            return {
                "trade_date": signal_date.isoformat(),
                "run_id": "latest-combo-run",
                "research_combo_summary": {
                    "total": 1,
                    "target_slots": 4,
                    "stock_slots": 1,
                    "cash_reserve_slots": 3,
                    "portfolio_status": {
                        "status": "PARTIAL_RESEARCH_COMBO",
                        "readiness": "RUNNING_RESEARCH_TRIAL",
                        "recommended_action": "EXPAND_DAILY_PLAN_TRIAL_SAMPLES",
                        "priority_sleeve": "DEFENSIVE_REPLACEMENT",
                        "next_review_date": "2098-03-23",
                        "slot_fill_ratio": 0.25,
                        "observed_ratio": 0.0,
                    },
                    "monitoring_summary": {"reference_reclaim_status": "REFERENCE_RECLAIM_NOT_APPLICABLE"},
                },
            }
        return {"trade_date": "2098-03-09", "research_combo_summary": {}}

    monkeypatch.setattr(ResearchWorkspaceService, "strategy_research_summary", lambda self: [])
    monkeypatch.setattr(ResearchWorkspaceService, "strategy_route_research", lambda self: [])
    monkeypatch.setattr(ResearchWorkspaceService, "strategy_complementarity", lambda self: {})
    monkeypatch.setattr(ResearchReadinessService, "report", lambda self: {"status": "READY"})
    monkeypatch.setattr(DailyPlanService, "get", fake_get)

    payload = strategy_research_workbench(refresh=False, db=db)

    assert calls == [date(2026, 6, 27), signal_date]
    assert payload["daily_plan_combo"]["trade_date"] == "2098-03-08"
    assert payload["daily_plan_combo"]["status"] == "PARTIAL_RESEARCH_COMBO"
    assert payload["daily_plan_combo"]["priority_sleeve"] == "DEFENSIVE_REPLACEMENT"
    assert payload["daily_plan_combo"]["stock_slots"] == 1
    assert payload["daily_plan_combo"]["forward_validation_eligible"] is False
    assert payload["action_plan"]["primary_action"] == "RUN_DAILY_PLAN_TO_CREATE_OR_EXPAND_TRIAL"
    assert payload["action_plan"]["can_run_now"] is True
    assert payload["action_plan"]["target_endpoint"] == "/api/daily-plan/run"


def test_strategy_research_workbench_action_plan_can_run_due_mature(db, monkeypatch):
    monkeypatch.setattr(ResearchWorkspaceService, "strategy_research_summary", lambda self: [])
    monkeypatch.setattr(ResearchWorkspaceService, "strategy_route_research", lambda self: [])
    monkeypatch.setattr(ResearchWorkspaceService, "strategy_complementarity", lambda self: {})
    monkeypatch.setattr(ResearchReadinessService, "report", lambda self: {"status": "READY"})
    monkeypatch.setattr(
        DailyPlanService,
        "get",
        lambda self, trade_date=None: {
            "trade_date": "2098-03-18",
            "run_id": "due-combo-run",
            "research_combo_summary": {
                "target_slots": 4,
                "stock_slots": 4,
                "cash_reserve_slots": 0,
                "portfolio_status": {
                    "status": "REVIEW_DUE",
                    "readiness": "ACTION_REQUIRED",
                    "recommended_action": "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS",
                    "priority_sleeve": "SECTOR_ROUTE",
                    "next_review_date": "2098-03-18",
                    "reason_codes": ["REVIEW_DUE"],
                },
                "monitoring_summary": {"reference_reclaim_status": "MIXED_REFERENCE_RECLAIM"},
            },
        },
    )

    payload = strategy_research_workbench(refresh=False, db=db)

    assert payload["daily_plan_combo"]["status"] == "REVIEW_DUE"
    assert payload["action_plan"]["primary_action"] == "RUN_DUE_TRIAL_MATURE"
    assert payload["action_plan"]["can_run_now"] is True
    assert payload["action_plan"]["target_method"] == "POST"
    assert payload["action_plan"]["target_endpoint"] == "/api/reviews/mature"
    assert payload["action_plan"]["blocked_reason"] is None
    assert payload["action_plan"]["safe_to_trade"] is False
    assert payload["action_plan"]["forward_validation_eligible"] is False


def test_strategy_research_rework_experiment_plan_reads_daily_plan_combo(db, monkeypatch):
    def fake_get(self, trade_date=None):
        return {
            "trade_date": date(2098, 5, 6),
            "research_combo_summary": {
                "status": "ITERATION_REVIEW_REQUIRED",
                "recommended_action": "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS",
                "review_schedule": {"next_review_date": "2098-05-16"},
                "mature_preview": {
                    "preview_symbols": [
                        {
                            "thesis_id": "rework-sector-a",
                            "symbol": "009961",
                            "research_sleeve": "SECTOR_ROUTE",
                            "review_available_date": "2098-05-16",
                        },
                        {
                            "thesis_id": "rework-sector-b",
                            "symbol": "009962",
                            "research_sleeve": "SECTOR_ROUTE",
                            "review_available_date": "2098-05-16",
                        },
                    ],
                    "post_mature_decision_plan": {
                        "status": "POST_MATURE_COMPARE_PENDING",
                        "primary_action": "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY",
                        "can_compare_now": False,
                        "projected_mature_after_review": 2,
                        "projected_pending_after_review": 2,
                        "projected_mature_sample_gap_minimum": 3,
                        "sleeve_rules": [
                            {
                                "research_sleeve": "SECTOR_ROUTE",
                                "incoming_samples": 2,
                                "minimum_mature_samples": 5,
                                "target_mature_samples": 20,
                                "minimum_managed_win_rate": 55.0,
                                "minimum_managed_return": 3.0,
                                "pass_action": "KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED",
                                "fail_action": "REWORK_EXIT_OR_REPLACE_SLEEVE",
                            }
                        ],
                        "required_outcome_fields": ["maturity_status", "managed_return", "research_sleeve"],
                        "decision_order": [
                            "RUN_OR_WAIT_FOR_MATURE_OUTCOME",
                            "COMPARE_SLEEVE_MANAGED_WIN_RATE_AND_RETURN",
                        ],
                        "safe_to_trade": False,
                        "forward_validation_eligible": False,
                    }
                },
                "sleeves": [
                    {
                        "research_sleeve": "SECTOR_ROUTE",
                        "pending": 2,
                        "monitoring_summary": {
                            "total_pending": 2,
                            "observed": 2,
                            "negative_count": 2,
                            "positive_count": 0,
                            "average_floating_return_pct": -4.5,
                            "worst_floating_return_pct": -6.0,
                            "best_floating_return_pct": -3.0,
                            "reference_reclaim_status": "ALL_REFERENCE_RECLAIM_PENDING",
                            "reference_reclaimed_count": 0,
                            "reference_reclaim_pending_count": 2,
                            "historical_first_day_context": {
                                "status": "FIRST_DAY_LOSS_HISTORICAL_WEAKNESS",
                                "first_day_loss": {
                                    "sample_count": 6,
                                    "managed_average_return": -3.8,
                                },
                                "first_day_loss_exit_experiment": {
                                    "gate": "DO_NOT_ADOPT_EXIT_RULE_YET",
                                    "average_return_delta_vs_managed_loss": 0.66,
                                },
                                "first_day_reclaim_wait_experiment": {
                                    "gate": "SAMPLE_THIN",
                                    "reclaim_rate": 33.33,
                                },
                            },
                        },
                        "historical_replay_context": {
                            "status": "HISTORICAL_REPLAY_REWORK_WARNING",
                            "managed_sample_count": 12,
                            "managed_win_rate": 41.67,
                            "managed_average_return": 3.12,
                        },
                    }
                ],
                "mature_outcome_feedback": {
                    "mature": 0,
                    "pending": 4,
                    "sleeves": [
                        {
                            "research_sleeve": "SECTOR_ROUTE",
                            "mature": 0,
                            "pending": 2,
                            "quality_status": "TRIAL_HISTORICAL_REPLAY_WARNING",
                            "recommended_action": "PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL",
                            "research_priority": "HIGH",
                            "rework_experiment_plan": {
                                "status": "REWORK_EXPERIMENT_READY_AFTER_MATURE",
                                "primary_action": "PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL",
                                "priority": "HIGH",
                                "tasks": [
                                    {
                                        "code": "TEST_FIRST_DAY_LOSS_EXIT_RULE",
                                        "label": "测试首日亏损早退",
                                        "trigger": "AFTER_DAILY_PLAN_TRIAL_MATURE",
                                        "gate": "DO_NOT_ADOPT_EXIT_RULE_YET",
                                        "recommended_action": "WAIT_FOR_LIVE_MATURITY_BEFORE_EXIT_RULE",
                                        "sample_count": 6,
                                        "forward_validation_eligible": False,
                                    }
                                ],
                            },
                        }
                    ],
                },
                "iteration_queue": [
                    {
                        "research_sleeve": "SECTOR_ROUTE",
                        "recommended_action": "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS",
                        "research_priority": "HIGH",
                        "mature": 0,
                        "pending": 2,
                        "next_review_date": "2098-05-16",
                        "reason_codes": ["FIRST_DAY_LOSS_HISTORICAL_WEAKNESS"],
                        "historical_replay_status": "HISTORICAL_REPLAY_REWORK_WARNING",
                        "iteration_quality_status": "TRIAL_HISTORICAL_REPLAY_WARNING",
                        "rework_experiment_plan": {
                            "status": "REWORK_EXPERIMENT_READY_AFTER_MATURE",
                            "primary_action": "PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL",
                            "priority": "HIGH",
                            "tasks": [
                                {
                                    "code": "COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING",
                                    "label": "对照真实 mature 与历史弱点",
                                    "trigger": "AFTER_DAILY_PLAN_TRIAL_MATURE",
                                    "recommended_action": "RUN_MATURE_AND_COMPARE_OUTCOME",
                                    "metric_focus": ["managed_win_rate"],
                                    "forward_validation_eligible": False,
                                },
                                {
                                    "code": "TEST_FIRST_DAY_LOSS_EXIT_RULE",
                                    "label": "测试首日亏损早退",
                                    "trigger": "AFTER_DAILY_PLAN_TRIAL_MATURE",
                                    "gate": "DO_NOT_ADOPT_EXIT_RULE_YET",
                                    "recommended_action": "WAIT_FOR_LIVE_MATURITY_BEFORE_EXIT_RULE",
                                    "sample_count": 6,
                                    "forward_validation_eligible": False,
                                },
                                {
                                    "code": "TEST_REFERENCE_RECLAIM_WAIT_RULE",
                                    "label": "测试参考价收回等待",
                                    "trigger": "AFTER_DAILY_PLAN_TRIAL_MATURE",
                                    "gate": "SAMPLE_THIN",
                                    "recommended_action": "KEEP_OBSERVING_FIRST_DAY_PATH",
                                    "sample_count": 6,
                                    "forward_validation_eligible": False,
                                },
                                {
                                    "code": "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION",
                                    "label": "对照防守替代配额",
                                    "trigger": "AFTER_DAILY_PLAN_TRIAL_MATURE",
                                    "recommended_action": "TEST_ALLOCATION_WITH_REPLACEMENT_SLEEVE",
                                    "target_endpoint": "/api/strategy-research/combo-allocation-evidence",
                                    "target_method": "GET",
                                    "forward_validation_eligible": False,
                                },
                            ],
                        },
                    }
                ],
                "portfolio_status": {"status": "ITERATION_REVIEW_REQUIRED"},
            },
        }

    monkeypatch.setattr(DailyPlanService, "get", fake_get)

    payload = strategy_research_rework_experiment_plan(fast=False, db=db)

    assert payload["status"] == "READY"
    assert payload["trade_date"] == "2098-05-06"
    assert payload["combo_status"] == "ITERATION_REVIEW_REQUIRED"
    assert payload["primary_action"] == "PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL"
    assert payload["mature"] == 0
    assert payload["pending"] == 4
    assert payload["sleeves"][0]["research_sleeve"] == "SECTOR_ROUTE"
    assert payload["sleeves"][0]["status"] == "REWORK_EXPERIMENT_READY_AFTER_MATURE"
    assert payload["sleeves"][0]["task_count"] == 4
    assert payload["sleeves"][0]["tasks"][0]["code"] == "COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING"
    assert payload["sleeves"][0]["tasks"][1]["gate"] == "DO_NOT_ADOPT_EXIT_RULE_YET"
    comparison = payload["sleeves"][0]["pending_comparison"]
    assert comparison["status"] == "PENDING_VS_HISTORICAL_WARNING_READY"
    assert comparison["negative_count"] == 2
    assert comparison["average_floating_return_pct"] == -4.5
    assert comparison["reference_reclaim_status"] == "ALL_REFERENCE_RECLAIM_PENDING"
    assert comparison["historical_managed_win_rate"] == 41.67
    assert comparison["first_day_loss_managed_average_return"] == -3.8
    assert comparison["exit_rule_gate"] == "DO_NOT_ADOPT_EXIT_RULE_YET"
    assert comparison["reclaim_gate"] == "SAMPLE_THIN"
    assert comparison["summary_action"] == "WAIT_FOR_MATURE_BUT_MONITOR_RECLAIM_AND_FLOATING_LOSS"
    watch = comparison["watch_decision"]
    assert watch["status"] == "WATCH_PRIORITY_RECLAIM_AND_FLOATING_LOSS"
    assert watch["primary_action"] == "WAIT_FOR_MATURE_AND_MONITOR_RECLAIM"
    assert watch["priority"] == "HIGH"
    assert "ALL_PENDING_FLOATING_LOSS" in watch["reason_codes"]
    assert watch["can_act_now"] is False
    assert watch["forward_validation_eligible"] is False
    post_mature = payload["post_mature_decision_plan"]
    assert post_mature["status"] == "POST_MATURE_COMPARE_PENDING"
    assert post_mature["primary_action"] == "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
    assert post_mature["projected_mature_after_review"] == 2
    assert post_mature["sleeve_rules"][0]["research_sleeve"] == "SECTOR_ROUTE"
    assert post_mature["sleeve_rules"][0]["pass_action"] == "KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED"
    assert post_mature["sleeve_rules"][0]["fail_action"] == "REWORK_EXIT_OR_REPLACE_SLEEVE"
    assert post_mature["summary"]["priority_sleeve"] == "SECTOR_ROUTE"
    assert post_mature["summary"]["forward_validation_eligible"] is False
    outcome_comparison = payload["outcome_comparison"]
    assert outcome_comparison["status"] == "OUTCOME_COMPARISON_WAITING_FOR_MATURE"
    assert outcome_comparison["decision_status"] == "OUTCOME_COMPARISON_WAITING_FOR_MATURE"
    assert outcome_comparison["decision_action"] == "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
    assert outcome_comparison["expected_count"] == 2
    assert outcome_comparison["mature_count"] == 0
    assert outcome_comparison["missing_count"] == 2
    assert outcome_comparison["waiting_count"] == 1
    assert outcome_comparison["sleeves"][0]["research_sleeve"] == "SECTOR_ROUTE"
    assert outcome_comparison["sleeves"][0]["status"] == "OUTCOME_COMPARISON_WAITING_FOR_MATURE"
    assert outcome_comparison["sleeves"][0]["minimum_managed_win_rate"] == 55.0
    assert outcome_comparison["sleeves"][0]["historical_managed_win_rate"] == 41.67
    assert outcome_comparison["safe_to_trade"] is False
    mature_execution = payload["mature_execution_plan"]
    assert mature_execution["status"] == "MATURE_EXECUTION_WAIT_FOR_REVIEW_DATE"
    assert mature_execution["primary_action"] == "WAIT_FOR_REVIEW_DATE_AND_DAILY_BARS"
    assert mature_execution["can_execute_now"] is False
    assert mature_execution["target_endpoint"] == "/api/reviews/mature"
    assert mature_execution["target_method"] == "POST"
    assert mature_execution["through_date"] == "2098-05-16"
    assert mature_execution["expected_count"] == 2
    assert mature_execution["mature_count"] == 0
    assert mature_execution["missing_count"] == 2
    assert mature_execution["forward_validation_eligible"] is False
    next_experiment = payload["next_experiment_plan"]
    assert next_experiment["status"] == "NEXT_EXPERIMENT_WAIT_FOR_MATURE_OUTCOME"
    assert next_experiment["primary_action"] == "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
    assert next_experiment["queue_count"] == 0
    assert next_experiment["forward_validation_eligible"] is False
    readiness = payload["experiment_readiness_plan"]
    assert readiness["status"] == "EXPERIMENT_READINESS_HAS_REFRESHABLE_EVIDENCE"
    assert readiness["primary_action"] == "REFRESH_ON_DEMAND_EVIDENCE_WHILE_WAITING_MATURE"
    assert readiness["ready_count"] == 3
    assert readiness["waiting_count"] == 1
    assert readiness["refreshable_count"] == 1
    assert readiness["items"][0]["code"] == "COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING"
    assert readiness["items"][0]["status"] == "EXPERIMENT_WAITING_FOR_MATURE_OUTCOME"
    assert readiness["items"][0]["blocked_reason"] == "WAIT_FOR_REVIEW_DATE_AND_DAILY_BARS"
    assert readiness["items"][1]["code"] == "TEST_FIRST_DAY_LOSS_EXIT_RULE"
    assert readiness["items"][1]["status"] == "EXPERIMENT_HISTORICAL_EVIDENCE_READY_WAIT_LIVE_OUTCOME"
    assert readiness["items"][1]["can_run_now"] is False
    assert readiness["items"][3]["code"] == "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION"
    assert readiness["items"][3]["status"] == "EXPERIMENT_EVIDENCE_REFRESHABLE"
    assert readiness["items"][3]["can_run_now"] is True
    assert readiness["items"][3]["target_endpoint"] == "/api/strategy-research/combo-allocation-evidence"
    assert readiness["safe_to_trade"] is False
    assert readiness["forward_validation_eligible"] is False
    assert payload["safe_to_trade"] is False
    assert payload["forward_validation_eligible"] is False


def test_strategy_research_rework_experiment_evidence_reads_prepared_tasks(db, monkeypatch):
    def fake_get(self, trade_date=None):
        return {
            "trade_date": date(2098, 5, 6),
            "research_combo_summary": {
                "status": "ITERATION_REVIEW_REQUIRED",
                "recommended_action": "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS",
                "review_schedule": {"next_review_date": "2098-05-16"},
                "mature_preview": {
                    "preview_symbols": [
                        {"thesis_id": "evidence-sector-a", "symbol": "009961", "research_sleeve": "SECTOR_ROUTE"},
                        {"thesis_id": "evidence-sector-b", "symbol": "009962", "research_sleeve": "SECTOR_ROUTE"},
                    ],
                    "post_mature_decision_plan": {
                        "status": "POST_MATURE_COMPARE_PENDING",
                        "primary_action": "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY",
                        "sleeve_rules": [
                            {
                                "research_sleeve": "SECTOR_ROUTE",
                                "minimum_managed_win_rate": 55.0,
                                "minimum_managed_return": 3.0,
                                "pass_action": "KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED",
                                "fail_action": "REWORK_EXIT_OR_REPLACE_SLEEVE",
                            }
                        ],
                        "safe_to_trade": False,
                        "forward_validation_eligible": False,
                    },
                },
                "sleeves": [
                    {
                        "research_sleeve": "SECTOR_ROUTE",
                        "pending": 2,
                        "monitoring_summary": {
                            "total_pending": 2,
                            "observed": 2,
                            "negative_count": 2,
                            "average_floating_return_pct": -4.5,
                            "reference_reclaim_status": "ALL_REFERENCE_RECLAIM_PENDING",
                            "historical_first_day_context": {
                                "status": "FIRST_DAY_LOSS_HISTORICAL_WEAKNESS",
                                "first_day_loss": {
                                    "sample_count": 6,
                                    "managed_average_return": -3.8,
                                },
                                "first_day_loss_exit_experiment": {
                                    "gate": "DO_NOT_ADOPT_EXIT_RULE_YET",
                                    "average_return_delta_vs_managed_loss": 0.66,
                                },
                                "first_day_reclaim_wait_experiment": {
                                    "gate": "SAMPLE_THIN",
                                    "reclaim_rate": 33.33,
                                },
                            },
                        },
                        "historical_replay_context": {
                            "status": "HISTORICAL_REPLAY_REWORK_WARNING",
                            "managed_sample_count": 12,
                            "managed_win_rate": 41.67,
                            "managed_average_return": 3.12,
                        },
                    }
                ],
                "mature_outcome_feedback": {"mature": 0, "pending": 4, "sleeves": []},
                "iteration_queue": [
                    {
                        "research_sleeve": "SECTOR_ROUTE",
                        "recommended_action": "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS",
                        "research_priority": "HIGH",
                        "mature": 0,
                        "pending": 2,
                        "next_review_date": "2098-05-16",
                        "rework_experiment_plan": {
                            "status": "REWORK_EXPERIMENT_READY_AFTER_MATURE",
                            "primary_action": "PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL",
                            "priority": "HIGH",
                            "tasks": [
                                {
                                    "code": "COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING",
                                    "label": "对照真实 mature 与历史弱点",
                                    "recommended_action": "RUN_MATURE_AND_COMPARE_OUTCOME",
                                },
                                {
                                    "code": "TEST_FIRST_DAY_LOSS_EXIT_RULE",
                                    "label": "测试首日亏损早退",
                                    "gate": "DO_NOT_ADOPT_EXIT_RULE_YET",
                                    "recommended_action": "WAIT_FOR_LIVE_MATURITY_BEFORE_EXIT_RULE",
                                    "sample_count": 6,
                                    "first_day_exit_average_return": -3.14,
                                    "average_return_delta_vs_managed_loss": 0.66,
                                },
                                {
                                    "code": "TEST_REFERENCE_RECLAIM_WAIT_RULE",
                                    "label": "测试参考价收回等待",
                                    "gate": "SAMPLE_THIN",
                                    "recommended_action": "KEEP_OBSERVING_FIRST_DAY_PATH",
                                    "sample_count": 6,
                                    "reclaim_rate": 33.33,
                                    "reclaim_managed_average_return": 2.5,
                                    "failed_reclaim_managed_average_return": -1.2,
                                },
                                {
                                    "code": "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION",
                                    "label": "对照防守替代配额",
                                    "recommended_action": "TEST_ALLOCATION_WITH_REPLACEMENT_SLEEVE",
                                    "target_endpoint": "/api/strategy-research/combo-allocation-evidence",
                                    "target_method": "GET",
                                },
                            ],
                        },
                    }
                ],
                "portfolio_status": {"status": "ITERATION_REVIEW_REQUIRED"},
            },
        }

    monkeypatch.setattr(DailyPlanService, "get", fake_get)

    payload = strategy_research_rework_experiment_evidence(include_allocation=False, db=db)
    items = {item["code"]: item for item in payload["items"]}

    assert payload["status"] == "REWORK_EXPERIMENT_EVIDENCE_READY"
    assert payload["primary_action"] == "READ_REWORK_EXPERIMENT_EVIDENCE"
    assert payload["summary"]["item_count"] == 4
    assert payload["summary"]["historical_ready_count"] == 2
    assert payload["summary"]["refreshable_count"] == 1
    assert payload["summary"]["waiting_live_outcome_count"] == 3
    assert (
        items["COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING"]["evidence_status"]
        == "LIVE_OUTCOME_EVIDENCE_WAITING_MATURE"
    )
    assert items["COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING"]["expected_count"] == 2
    assert items["TEST_FIRST_DAY_LOSS_EXIT_RULE"]["evidence_status"] == "FIRST_DAY_LOSS_EXIT_EVIDENCE_READY"
    assert items["TEST_FIRST_DAY_LOSS_EXIT_RULE"]["historical_sample_count"] == 6
    assert items["TEST_FIRST_DAY_LOSS_EXIT_RULE"]["average_return_delta_vs_managed_loss"] == 0.66
    assert (
        items["TEST_FIRST_DAY_LOSS_EXIT_RULE"]["adoption_blocked_reason"]
        == "WAIT_FOR_LIVE_MATURITY_BEFORE_EXIT_RULE"
    )
    assert items["TEST_REFERENCE_RECLAIM_WAIT_RULE"]["evidence_status"] == "REFERENCE_RECLAIM_WAIT_EVIDENCE_READY"
    assert items["TEST_REFERENCE_RECLAIM_WAIT_RULE"]["reclaim_rate"] == 33.33
    assert items["TEST_REFERENCE_RECLAIM_WAIT_RULE"]["failed_reclaim_managed_average_return"] == -1.2
    assert (
        items["COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION"]["evidence_status"]
        == "DEFENSIVE_ALLOCATION_EVIDENCE_REFRESHABLE"
    )
    assert items["COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION"]["can_refresh_now"] is True
    assert payload["allocation_evidence"] is None
    assert payload["safe_to_trade"] is False
    assert payload["forward_validation_eligible"] is False
    assert all(item["safe_to_trade"] is False for item in payload["items"])


def test_strategy_research_rework_experiment_plan_mature_execution_ready(db, monkeypatch):
    def fake_get(self, trade_date=None):
        return {
            "trade_date": date(2098, 5, 16),
            "research_combo_summary": {
                "status": "REVIEW_DUE",
                "recommended_action": "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS",
                "review_schedule": {"next_review_date": "2098-05-16"},
                "mature_preview": {
                    "preview_symbols": [
                        {"thesis_id": "ready-sector-a", "symbol": "009981", "research_sleeve": "SECTOR_ROUTE"},
                        {"thesis_id": "ready-sector-b", "symbol": "009982", "research_sleeve": "SECTOR_ROUTE"},
                    ],
                    "execution_plan": {
                        "status": "READY_TO_RUN_MATURE",
                        "primary_action": "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS",
                        "can_execute_now": True,
                        "target_endpoint": "/api/reviews/mature",
                        "request": {
                            "method": "POST",
                            "endpoint": "/api/reviews/mature",
                            "params": {"through_date": "2098-05-16", "backfill_missing": False},
                        },
                    },
                    "post_mature_decision_plan": {
                        "status": "POST_MATURE_COMPARE_READY",
                        "primary_action": "RUN_MATURE_AND_COMPARE_OUTCOME",
                        "sleeve_rules": [
                            {
                                "research_sleeve": "SECTOR_ROUTE",
                                "minimum_managed_win_rate": 55.0,
                                "minimum_managed_return": 3.0,
                                "pass_action": "KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED",
                                "fail_action": "REWORK_EXIT_OR_REPLACE_SLEEVE",
                            }
                        ],
                        "safe_to_trade": False,
                        "forward_validation_eligible": False,
                    },
                },
                "sleeves": [{"research_sleeve": "SECTOR_ROUTE", "pending": 2}],
                "mature_outcome_feedback": {
                    "mature": 0,
                    "pending": 2,
                    "sleeves": [
                        {
                            "research_sleeve": "SECTOR_ROUTE",
                            "mature": 0,
                            "pending": 2,
                            "research_priority": "HIGH",
                            "rework_experiment_plan": {
                                "status": "REWORK_EXPERIMENT_READY_AFTER_MATURE",
                                "primary_action": "PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL",
                                "tasks": [{"code": "COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING"}],
                            },
                        }
                    ],
                },
                "iteration_queue": [],
            },
        }

    monkeypatch.setattr(DailyPlanService, "get", fake_get)

    payload = strategy_research_rework_experiment_plan(fast=False, db=db)
    execution = payload["mature_execution_plan"]

    assert execution["status"] == "READY_TO_RUN_MATURE"
    assert execution["primary_action"] == "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS"
    assert execution["can_execute_now"] is True
    assert execution["target_endpoint"] == "/api/reviews/mature"
    assert execution["target_method"] == "POST"
    assert execution["through_date"] == "2098-05-16"
    assert execution["expected_count"] == 2
    assert execution["mature_count"] == 0
    assert execution["missing_count"] == 2
    assert execution["blocked_reason"] is None
    assert execution["safe_to_trade"] is False
    assert execution["forward_validation_eligible"] is False


def test_strategy_research_rework_experiment_plan_outcome_comparison_pass_fail(db, monkeypatch):
    def fake_get(self, trade_date=None):
        return {
            "trade_date": date(2098, 5, 6),
            "research_combo_summary": {
                "status": "ITERATION_REVIEW_REQUIRED",
                "recommended_action": "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS",
                "review_schedule": {"next_review_date": "2098-05-16"},
                "mature_preview": {
                    "preview_symbols": [
                        {"thesis_id": "outcome-sector-pass-a", "symbol": "009971", "research_sleeve": "SECTOR_ROUTE"},
                        {"thesis_id": "outcome-sector-pass-b", "symbol": "009972", "research_sleeve": "SECTOR_ROUTE"},
                    ],
                    "post_mature_decision_plan": {
                        "status": "POST_MATURE_COMPARE_READY",
                        "primary_action": "RUN_MATURE_AND_COMPARE_OUTCOME",
                        "can_compare_now": True,
                        "projected_mature_after_review": 2,
                        "projected_pending_after_review": 0,
                        "sleeve_rules": [
                            {
                                "research_sleeve": "SECTOR_ROUTE",
                                "incoming_samples": 2,
                                "minimum_mature_samples": 2,
                                "target_mature_samples": 20,
                                "minimum_managed_win_rate": 55.0,
                                "minimum_managed_return": 3.0,
                                "pass_action": "KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED",
                                "fail_action": "REWORK_EXIT_OR_REPLACE_SLEEVE",
                            }
                        ],
                        "required_outcome_fields": ["maturity_status", "managed_return", "research_sleeve"],
                        "decision_order": ["RUN_OR_WAIT_FOR_MATURE_OUTCOME"],
                        "safe_to_trade": False,
                        "forward_validation_eligible": False,
                    },
                },
                "sleeves": [
                    {
                        "research_sleeve": "SECTOR_ROUTE",
                        "pending": 0,
                        "monitoring_summary": {
                            "total_pending": 2,
                            "observed": 2,
                            "negative_count": 0,
                            "reference_reclaim_status": "ALL_REFERENCE_RECLAIMED",
                        },
                        "historical_replay_context": {
                            "status": "HISTORICAL_REPLAY_REWORK_WARNING",
                            "managed_sample_count": 12,
                            "managed_win_rate": 41.67,
                            "managed_average_return": 3.12,
                        },
                    }
                ],
                "mature_outcome_feedback": {
                    "mature": 2,
                    "pending": 0,
                    "sleeves": [
                        {
                            "research_sleeve": "SECTOR_ROUTE",
                            "mature": 2,
                            "pending": 0,
                            "research_priority": "HIGH",
                            "rework_experiment_plan": {
                                "status": "REWORK_EXPERIMENT_READY_AFTER_MATURE",
                                "primary_action": "PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL",
                                "tasks": [
                                    {
                                        "code": "COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING",
                                        "recommended_action": "RUN_MATURE_AND_COMPARE_OUTCOME",
                                    }
                                ],
                            },
                        }
                    ],
                },
                "iteration_queue": [
                    {
                        "research_sleeve": "SECTOR_ROUTE",
                        "recommended_action": "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS",
                        "research_priority": "HIGH",
                        "mature": 2,
                        "pending": 0,
                        "rework_experiment_plan": {
                            "status": "REWORK_EXPERIMENT_READY_AFTER_MATURE",
                            "primary_action": "PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL",
                            "tasks": [
                                {
                                    "code": "COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING",
                                    "recommended_action": "RUN_MATURE_AND_COMPARE_OUTCOME",
                                }
                            ],
                        },
                    }
                ],
                "portfolio_status": {"status": "ITERATION_REVIEW_REQUIRED"},
            },
        }

    db.add_all(
        [
            RecommendationOutcomeRecord(
                thesis_id="outcome-sector-pass-a",
                maturity_status="MATURE",
                details_json={"managed_return": 4.2, "managed_exit_reason": "TIME_EXIT"},
                mae_pct=-2.0,
                mfe_pct=6.0,
            ),
            RecommendationOutcomeRecord(
                thesis_id="outcome-sector-pass-b",
                maturity_status="MATURE",
                details_json={"managed_return": 5.8, "managed_exit_reason": "TAKE_PROFIT_1"},
                mae_pct=-1.0,
                mfe_pct=8.0,
            ),
        ]
    )
    db.flush()
    monkeypatch.setattr(DailyPlanService, "get", fake_get)

    payload = strategy_research_rework_experiment_plan(fast=False, db=db)
    comparison = payload["outcome_comparison"]

    assert comparison["status"] == "OUTCOME_COMPARISON_READY"
    assert comparison["decision_status"] == "OUTCOME_COMPARISON_PASS"
    assert comparison["decision_action"] == "KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED"
    assert comparison["pass_count"] == 1
    assert comparison["fail_count"] == 0
    assert comparison["sleeves"][0]["status"] == "OUTCOME_COMPARISON_PASS"
    assert comparison["sleeves"][0]["recommended_action"] == "KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED"
    assert comparison["sleeves"][0]["managed_win_rate"] == 100.0
    assert comparison["sleeves"][0]["managed_average_return"] == pytest.approx(5.0)
    assert comparison["forward_validation_eligible"] is False
    mature_execution = payload["mature_execution_plan"]
    assert mature_execution["status"] == "MATURE_EXECUTION_ALREADY_MATURE"
    assert mature_execution["primary_action"] == "KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED"
    assert mature_execution["target_endpoint"] is None
    next_experiment = payload["next_experiment_plan"]
    assert next_experiment["status"] == "NEXT_EXPERIMENT_NOT_REQUIRED_OUTCOME_PASS"
    assert next_experiment["primary_action"] == "KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED"
    assert next_experiment["queue_count"] == 0


def test_strategy_research_rework_experiment_plan_outcome_comparison_fail(db, monkeypatch):
    def fake_get(self, trade_date=None):
        return {
            "trade_date": date(2098, 5, 6),
            "research_combo_summary": {
                "status": "ITERATION_REVIEW_REQUIRED",
                "recommended_action": "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS",
                "mature_preview": {
                    "preview_symbols": [
                        {"thesis_id": "outcome-sector-fail-a", "symbol": "009973", "research_sleeve": "SECTOR_ROUTE"},
                        {"thesis_id": "outcome-sector-fail-b", "symbol": "009974", "research_sleeve": "SECTOR_ROUTE"},
                    ],
                    "post_mature_decision_plan": {
                        "status": "POST_MATURE_COMPARE_READY",
                        "primary_action": "RUN_MATURE_AND_COMPARE_OUTCOME",
                        "can_compare_now": True,
                        "sleeve_rules": [
                            {
                                "research_sleeve": "SECTOR_ROUTE",
                                "minimum_managed_win_rate": 55.0,
                                "minimum_managed_return": 3.0,
                                "pass_action": "KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED",
                                "fail_action": "REWORK_EXIT_OR_REPLACE_SLEEVE",
                            }
                        ],
                        "required_outcome_fields": ["maturity_status", "managed_return", "research_sleeve"],
                        "safe_to_trade": False,
                        "forward_validation_eligible": False,
                    },
                },
                "sleeves": [
                    {
                        "research_sleeve": "SECTOR_ROUTE",
                        "pending": 0,
                        "monitoring_summary": {},
                        "historical_replay_context": {
                            "status": "HISTORICAL_REPLAY_REWORK_WARNING",
                            "managed_win_rate": 41.67,
                            "managed_average_return": 3.12,
                        },
                    }
                ],
                "mature_outcome_feedback": {
                    "mature": 2,
                    "pending": 0,
                    "sleeves": [
                        {
                            "research_sleeve": "SECTOR_ROUTE",
                            "mature": 2,
                            "pending": 0,
                            "research_priority": "HIGH",
                            "rework_experiment_plan": {
                                "status": "REWORK_EXPERIMENT_READY_AFTER_MATURE",
                                "primary_action": "PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL",
                                "tasks": [
                                    {"code": "COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING"},
                                    {
                                        "code": "TEST_FIRST_DAY_LOSS_EXIT_RULE",
                                        "label": "测试首日亏损早退",
                                        "recommended_action": "WAIT_FOR_LIVE_MATURITY_BEFORE_EXIT_RULE",
                                    },
                                    {
                                        "code": "TEST_REFERENCE_RECLAIM_WAIT_RULE",
                                        "label": "测试参考价收回等待",
                                        "recommended_action": "TEST_REFERENCE_RECLAIM_WAIT_RULE",
                                    },
                                    {
                                        "code": "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION",
                                        "label": "对照防守替代配额",
                                        "recommended_action": "TEST_ALLOCATION_WITH_REPLACEMENT_SLEEVE",
                                    },
                                ],
                            },
                        }
                    ],
                },
                "iteration_queue": [],
                "portfolio_status": {"status": "ITERATION_REVIEW_REQUIRED"},
            },
        }

    db.add_all(
        [
            RecommendationOutcomeRecord(
                thesis_id="outcome-sector-fail-a",
                maturity_status="MATURE",
                details_json={"managed_return": -2.5, "managed_exit_reason": "STOP_LOSS"},
            ),
            RecommendationOutcomeRecord(
                thesis_id="outcome-sector-fail-b",
                maturity_status="MATURE",
                details_json={"managed_return": 1.0, "managed_exit_reason": "TIME_EXIT"},
            ),
        ]
    )
    db.flush()
    monkeypatch.setattr(DailyPlanService, "get", fake_get)

    payload = strategy_research_rework_experiment_plan(fast=False, db=db)
    comparison = payload["outcome_comparison"]

    assert comparison["status"] == "OUTCOME_COMPARISON_READY"
    assert comparison["decision_status"] == "OUTCOME_COMPARISON_FAIL"
    assert comparison["decision_action"] == "REWORK_EXIT_OR_REPLACE_SLEEVE"
    assert comparison["pass_count"] == 0
    assert comparison["fail_count"] == 1
    assert comparison["sleeves"][0]["status"] == "OUTCOME_COMPARISON_FAIL"
    assert comparison["sleeves"][0]["recommended_action"] == "REWORK_EXIT_OR_REPLACE_SLEEVE"
    assert comparison["sleeves"][0]["managed_win_rate"] == 50.0
    assert comparison["sleeves"][0]["managed_average_return"] == pytest.approx(-0.75)
    assert comparison["safe_to_trade"] is False
    mature_execution = payload["mature_execution_plan"]
    assert mature_execution["status"] == "MATURE_EXECUTION_ALREADY_MATURE"
    assert mature_execution["primary_action"] == "REWORK_EXIT_OR_REPLACE_SLEEVE"
    assert mature_execution["target_endpoint"] is None
    next_experiment = payload["next_experiment_plan"]
    assert next_experiment["status"] == "NEXT_EXPERIMENT_READY_AFTER_OUTCOME_FAIL"
    assert next_experiment["primary_action"] == "REWORK_EXIT_OR_REPLACE_SLEEVE"
    assert next_experiment["queue_count"] == 3
    assert [item["code"] for item in next_experiment["queue"]] == [
        "TEST_FIRST_DAY_LOSS_EXIT_RULE",
        "TEST_REFERENCE_RECLAIM_WAIT_RULE",
        "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION",
    ]
    assert next_experiment["queue"][0]["trigger"] == "AFTER_OUTCOME_COMPARISON_FAIL"
    assert next_experiment["queue"][0]["can_run_now"] is False
    assert next_experiment["queue"][0]["blocked_reason"] == "REQUIRES_EXPERIMENT_IMPLEMENTATION_OR_ON_DEMAND_EVIDENCE"
    assert all(item["forward_validation_eligible"] is False for item in next_experiment["queue"])
