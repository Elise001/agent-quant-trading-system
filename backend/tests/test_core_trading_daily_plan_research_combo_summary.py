import json
from datetime import date, timedelta

import pytest

from app.db.models import DailyBarRecord, DailyPlanRunRecord, RecommendationOutcomeRecord
from app.services.daily_plan_service import DailyPlanService
from tests.core_trading_helpers import thesis


def test_daily_plan_get_exposes_today_research_combo_summary(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 5)
    monkeypatch.setattr("app.services.daily_plan_service.beijing_today", lambda: date(2098, 3, 7))
    monkeypatch.setattr(service, "_recent_historical_research_replay_context", lambda **_: {})
    run = DailyPlanRunRecord(
        run_id="research-combo-summary-run",
        trade_date=signal_date,
        status="COMPLETED",
        completed_steps_json=["STRATEGY_SCAN"],
        summary_json={
            "signal_date": signal_date.isoformat(),
            "scan": {
                "selected": 2,
                "research_recommendations": 2,
                "research_sleeve_counts": {"WEAK_REPAIR": 1, "SECTOR_ROUTE": 1},
            },
        },
    )
    sector = thesis("research-combo-sector-route", "009944", sector="矿物制品")
    sector.signal_date = signal_date
    sector.origin = "DAILY_PLAN"
    sector.strategy_key = "SECTOR_ROUTE_RESEARCH"
    sector.strategy_family = "SECTOR_ROUTE_RESEARCH"
    sector.status = "WAITING"
    sector.max_holding_days = 10
    sector.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "SECTOR_ROUTE",
        "forward_validation_eligible": False,
        "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
        "research_gate": {
            "shadow_gate": "SECTOR_ROUTE_FILTERED_PAPER_PATH_CAPACITY_EXIT_CANDIDATE",
            "managed_sample_count": 12,
            "managed_win_rate": 66.67,
            "managed_average_return": 9.6,
            "worst_mae_pct": -16.84,
            "capacity_exceeded_days": 0,
        },
        "intraday_actionability": {
            "status": "TRIGGERABLE",
            "latest_price": 10.02,
            "entry_low": sector.entry_low,
            "entry_high": sector.entry_high,
        },
    }
    repair = thesis("research-combo-weak-repair", "009945", sector="证券")
    repair.signal_date = signal_date
    repair.origin = "DAILY_PLAN"
    repair.strategy_key = "WEAK_SUPPORT_RECLAIM"
    repair.strategy_family = "WEAK_SUPPORT_RECLAIM"
    repair.status = "WAITING"
    repair.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "WEAK_REPAIR",
        "forward_validation_eligible": False,
        "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
    }
    db.add_all([run, sector, repair])
    db.add_all(
        [
            DailyBarRecord(
                symbol="009944",
                trade_date=date(2098, 3, 6),
                open=10,
                high=10.8,
                low=9.9,
                close=10.5,
                qfq_open=10,
                qfq_high=10.8,
                qfq_low=9.9,
                qfq_close=10.5,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
            ),
            DailyBarRecord(
                symbol="009944",
                trade_date=date(2098, 3, 7),
                open=10.5,
                high=11.2,
                low=10.2,
                close=11.1,
                qfq_open=10.5,
                qfq_high=11.2,
                qfq_low=10.2,
                qfq_close=11.1,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
            ),
            DailyBarRecord(
                symbol="009945",
                trade_date=date(2098, 3, 6),
                open=10,
                high=10.1,
                low=9.5,
                close=9.7,
                qfq_open=10,
                qfq_high=10.1,
                qfq_low=9.5,
                qfq_close=9.7,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
            ),
        ]
    )
    db.flush()

    plan = service.get(signal_date)
    summary = plan["research_combo_summary"]
    sleeves = {item["research_sleeve"]: item for item in summary["sleeves"]}

    assert summary["total"] == 2
    assert summary["pending"] == 2
    assert summary["mature"] == 0
    assert summary["actionable"] == 2
    assert summary["missed"] == 0
    assert plan["execution_audit"]["triggerable_unconfirmed_count"] == 1
    assert plan["execution_audit"]["research_triggerable_unconfirmed_count"] == 1
    assert plan["execution_audit"]["manual_confirmation_required"] is True
    assert plan["execution_audit"]["forward_validation_eligible"] is False
    assert plan["execution_audit"]["triggerable_unconfirmed_symbols"][0]["symbol"] == "009944"
    assert summary["execution_audit"]["triggerable_unconfirmed_count"] == 1
    assert summary["execution_audit"]["no_snapshot_count"] == 0
    assert summary["execution_audit"]["status_counts"] == {"TRIGGERABLE": 1, "WAITING": 1}
    assert summary["target_slots"] == 4
    assert summary["stock_slots"] == 2
    assert summary["cash_reserve_slots"] == 2
    assert summary["stock_sleeve_count"] == 2
    assert summary["sleeve_count"] == 3
    allocation = summary["regime_allocation"]
    assert allocation["status"] == "PARTIAL"
    assert allocation["recommended_action"] == "BUILD_OR_WAIT_FOR_QUALIFIED_REPLACEMENT_SLEEVE"
    assert allocation["target_slots"] == 4
    assert allocation["planned_stock_slots"] == 4
    assert allocation["actual_stock_slots"] == 2
    assert allocation["cash_reserve_slots"] == 2
    assert allocation["missing_stock_slots"] == 2
    assert allocation["planned_sleeve_limits"] == {"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2}
    assert allocation["actual_sleeve_counts"] == {"SECTOR_ROUTE": 1, "WEAK_REPAIR": 1}
    allocation_sleeves = {item["research_sleeve"]: item for item in allocation["sleeves"]}
    assert allocation_sleeves["DEFENSIVE_REPLACEMENT"]["status"] == "MISSING"
    assert allocation_sleeves["DEFENSIVE_REPLACEMENT"]["missing_slots"] == 2
    assert allocation_sleeves["SECTOR_ROUTE"]["status"] == "PARTIAL"
    assert allocation_sleeves["SECTOR_ROUTE"]["missing_slots"] == 1
    assert allocation_sleeves["WEAK_REPAIR"]["status"] == "OVERFILLED"
    assert allocation["forward_validation_eligible"] is False
    assert summary["status"] == "PARTIAL_RESEARCH_COMBO"
    assert summary["readiness"] == "RUNNING_RESEARCH_TRIAL"
    assert summary["recommended_action"] == "EXPAND_DAILY_PLAN_TRIAL_SAMPLES"
    assert summary["reason_codes"] == ["CASH_RESERVE_SLOTS_OPEN"]

    assert sleeves["SECTOR_ROUTE"]["evidence"]["managed_sample_count"] == 12
    assert sleeves["SECTOR_ROUTE"]["evidence"]["managed_average_return"] == 9.6
    assert sleeves["SECTOR_ROUTE"]["candidate_symbols"][0]["max_holding_days"] == 10
    assert sleeves["SECTOR_ROUTE"]["next_maturity_date"] == "2098-03-15"
    assert sleeves["SECTOR_ROUTE"]["maturity_queue"][0]["expected_maturity_date"] == "2098-03-15"
    assert sleeves["SECTOR_ROUTE"]["maturity_queue"][0]["review_available_date"] == "2098-03-17"
    assert sleeves["SECTOR_ROUTE"]["maturity_queue"][0]["maturity_status"] == "PENDING"
    assert sleeves["SECTOR_ROUTE"]["pending_monitoring"][0]["status"] == "TAKE_PROFIT_TOUCHED"
    assert sleeves["SECTOR_ROUTE"]["pending_monitoring"][0]["reason"] == "OBSERVED_FUTURE_BAR"
    assert sleeves["SECTOR_ROUTE"]["pending_monitoring"][0]["latest_trade_date"] == "2098-03-07"
    assert sleeves["SECTOR_ROUTE"]["pending_monitoring"][0]["floating_return_pct"] == 11.0
    assert sleeves["SECTOR_ROUTE"]["pending_monitoring"][0]["reference_reclaim_status"] == "REFERENCE_RECLAIMED"
    assert sleeves["SECTOR_ROUTE"]["pending_monitoring"][0]["reference_reclaimed_within_3d"] is True
    assert sleeves["SECTOR_ROUTE"]["pending_monitoring"][0]["reference_reclaim_day"] == 1
    assert sleeves["SECTOR_ROUTE"]["monitoring_status_counts"] == {"TAKE_PROFIT_TOUCHED": 1}
    assert sleeves["SECTOR_ROUTE"]["monitoring_summary"]["average_floating_return_pct"] == 11.0
    assert sleeves["SECTOR_ROUTE"]["monitoring_summary"]["early_warning"] == "NORMAL_OBSERVATION"
    assert sleeves["SECTOR_ROUTE"]["monitoring_summary"]["reference_reclaim_status"] == "ALL_REFERENCE_RECLAIMED"
    assert sleeves["SECTOR_ROUTE"]["monitoring_summary"]["reference_reclaimed_count"] == 1
    assert (
        sleeves["SECTOR_ROUTE"]["monitoring_summary"]["historical_first_day_context"]["status"]
        == "NO_FIRST_DAY_CONTEXT"
    )
    assert sleeves["SECTOR_ROUTE"]["mature_sample_gap_minimum"] == 5
    assert sleeves["SECTOR_ROUTE"]["mature_sample_gap_target"] == 20
    assert sleeves["SECTOR_ROUTE"]["iteration_decision"]["next_action"] in {
        "WAIT_FOR_TRIAL_MATURITY",
        "PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL",
    }
    assert sleeves["WEAK_REPAIR"]["total"] == 1
    assert sleeves["WEAK_REPAIR"]["forward_validation_eligible"] is False
    assert sleeves["CASH_RESERVE"]["total"] == 2
    assert sleeves["CASH_RESERVE"]["slot_type"] == "CASH_RESERVE"
    assert sleeves["CASH_RESERVE"]["safe_to_trade"] is False
    assert sleeves["CASH_RESERVE"]["candidate_symbols"][0]["safe_to_trade"] is False
    assert sleeves["CASH_RESERVE"]["candidate_symbols"][0]["forward_validation_source"] == "CASH_RESERVE_OBSERVE_SLOT"
    assert sleeves["CASH_RESERVE"]["managed_average_return"] == 0.0
    assert sleeves["CASH_RESERVE"]["iteration_decision"]["quality_status"] == "CASH_RESERVE_SLOT"
    assert len(summary["slot_plan"]) == 4
    assert [item["research_sleeve"] for item in summary["slot_plan"]].count("CASH_RESERVE") == 2
    cash_slots = [item for item in summary["slot_plan"] if item["research_sleeve"] == "CASH_RESERVE"]
    assert {item["slot_type"] for item in cash_slots} == {"CASH_RESERVE"}
    assert {item["safe_to_trade"] for item in cash_slots} == {False}
    assert {item["forward_validation_source"] for item in cash_slots} == {"CASH_RESERVE_OBSERVE_SLOT"}
    assert len(summary["maturity_queue"]) == 2
    assert len(summary["pending_monitoring"]) == 2
    assert summary["monitoring_summary"]["observed"] == 2
    assert summary["monitoring_summary"]["positive_count"] == 1
    assert summary["monitoring_summary"]["negative_count"] == 1
    assert summary["monitoring_summary"]["worst_floating_return_pct"] == pytest.approx(-3.0)
    assert summary["monitoring_summary"]["best_floating_return_pct"] == pytest.approx(11.0)
    assert summary["monitoring_summary"]["early_warning"] == "MIXED_FLOATING_WEAKNESS"
    assert summary["monitoring_summary"]["reason_counts"] == {"OBSERVED_FUTURE_BAR": 2}
    assert summary["monitoring_summary"]["reference_reclaim_status"] == "MIXED_REFERENCE_RECLAIM"
    assert summary["monitoring_summary"]["reference_reclaim_counts"] == {
        "REFERENCE_RECLAIM_PENDING": 1,
        "REFERENCE_RECLAIMED": 1,
    }
    assert summary["monitoring_summary"]["reference_reclaimed_count"] == 1
    assert summary["monitoring_summary"]["reference_reclaim_pending_count"] == 1
    assert summary["monitoring_summary"]["reference_not_reclaimed_3d_count"] == 0
    assert summary["monitoring_summary"]["forward_validation_eligible"] is False
    assert [item["research_sleeve"] for item in summary["sleeve_monitoring"]] == ["WEAK_REPAIR", "SECTOR_ROUTE"]
    assert summary["sleeve_monitoring"][0]["average_floating_return_pct"] == pytest.approx(-3.0)
    assert summary["portfolio_status"]["status"] == "PARTIAL_RESEARCH_COMBO"
    assert summary["portfolio_status"]["readiness"] == "RUNNING_RESEARCH_TRIAL"
    assert summary["portfolio_status"]["recommended_action"] == "EXPAND_DAILY_PLAN_TRIAL_SAMPLES"
    assert summary["portfolio_status"]["stock_slots"] == 2
    assert summary["portfolio_status"]["cash_reserve_slots"] == 2
    assert summary["portfolio_status"]["slot_fill_ratio"] == pytest.approx(0.5)
    assert summary["portfolio_status"]["observed_ratio"] == pytest.approx(1.0)
    assert summary["portfolio_status"]["next_review_date"] == "2098-03-17"
    assert summary["portfolio_status"]["forward_validation_eligible"] is False
    feedback = summary["mature_outcome_feedback"]
    assert feedback["status"] == "OUTCOME_FEEDBACK_WAIT_FOR_MATURE"
    assert feedback["primary_action"] == "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
    assert feedback["mature"] == 0
    assert feedback["pending"] == 2
    assert feedback["next_review_date"] == "2098-03-17"
    feedback_sleeves = {item["research_sleeve"]: item for item in feedback["sleeves"]}
    assert set(feedback_sleeves) == {"SECTOR_ROUTE", "WEAK_REPAIR"}
    assert feedback_sleeves["WEAK_REPAIR"]["recommended_action"] == "WAIT_FOR_TRIAL_MATURITY"
    assert feedback_sleeves["SECTOR_ROUTE"]["recommended_action"] in {
        "WAIT_FOR_TRIAL_MATURITY",
        "PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL",
    }
    assert feedback["forward_validation_eligible"] is False
    assert [item["research_sleeve"] for item in summary["iteration_queue"]] == ["WEAK_REPAIR", "SECTOR_ROUTE"]
    assert summary["iteration_queue"][0]["recommended_action"] == "WAIT_FOR_TRIAL_MATURITY"
    assert summary["iteration_queue"][0]["forward_validation_eligible"] is False
    assert {item["research_sleeve"] for item in summary["maturity_queue"]} == {"SECTOR_ROUTE", "WEAK_REPAIR"}
    assert summary["review_schedule"]["status"] == "WAITING_FOR_MATURITY"
    assert summary["review_schedule"]["next_review_date"] == "2098-03-17"
    assert summary["review_schedule"]["due_count"] == 0
    assert summary["review_schedule"]["pending_count"] == 2
    preview = summary["mature_preview"]
    assert preview["status"] == "MATURE_REVIEW_UPCOMING"
    assert preview["primary_action"] == "WAIT_UNTIL_NEXT_REVIEW_DATE"
    assert preview["can_run_now"] is False
    assert preview["blocked_reason"] == "TRIAL_NOT_MATURE_YET"
    assert preview["preview_count"] == 1
    assert preview["current_mature"] == 0
    assert preview["projected_mature_after_review"] == 1
    assert preview["current_mature_sample_gap_minimum"] == 10
    assert preview["projected_mature_sample_gap_minimum"] == 9
    assert preview["sleeve_counts"] == {"SECTOR_ROUTE": 1}
    assert preview["data_readiness"]["status"] == "WAITING_FOR_REVIEW_DATE"
    assert preview["data_readiness"]["waiting_count"] == 1
    assert preview["data_readiness"]["items"][0]["latest_symbol_date"] == "2098-03-07"
    assert preview["data_readiness"]["items"][0]["readiness_status"] == "WAITING_FOR_REVIEW_DATE"
    assert preview["execution_plan"]["status"] == "WAITING_FOR_REVIEW_DATE"
    assert preview["execution_plan"]["can_execute_now"] is False
    assert preview["execution_plan"]["blocked_reason"] == "TRIAL_NOT_MATURE_YET"
    assert preview["forward_validation_eligible"] is False


def test_daily_plan_research_combo_summary_exposes_wyckoff_fifth_watch_only(
    db,
    monkeypatch,
    tmp_path,
):
    artifact = tmp_path / "wyckoff_structural_capacity_slot_audit_20260701.json"
    shadow_artifact = tmp_path / "wyckoff_structural_shadow_source_audit_20260701.json"
    artifact.write_text(
        json.dumps(
            {
                "artifact": "WYCKOFF_STRUCTURAL_CAPACITY_SLOT_AUDIT",
                "candidate_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
                "decision": {
                    "status": "WYCKOFF_FIFTH_WATCH_ONLY_CANDIDATE_FOUND",
                    "primary_action": "KEEP_AS_FIFTH_WATCH_OR_REJECT_CAPACITY_FILL",
                    "candidate_spec_count": 201,
                    "capacity_package_count": 168,
                    "passing_capacity_package_count": 0,
                    "watch_candidate_count": 44,
                    "safe_to_trade": False,
                    "forward_validation_eligible": False,
                    "creates_trade_thesis": False,
                    "creates_position": False,
                    "places_order": False,
                    "counts_as_formal_forward": False,
                    "switch_daily_plan_current": False,
                },
                "best_watch_package": {
                    "visible_source_filter": {
                        "label": "structural_wyckoff_only_all_sectors_all_routes_weak_base_structural",
                        "strategies": ["WYCKOFF_ACCUMULATION"],
                    },
                    "source_metrics": {"sample_count": 21},
                    "watch_metrics": {
                        "rows": 7,
                        "signal_dates": 7,
                        "symbols": 7,
                        "win_rate_20d_pct": 100.0,
                        "average_return_20d_pct": 8.2122,
                        "worst_return_20d_pct": 2.8318,
                        "worst_mae_pct": -5.2614,
                        "top_year_share_pct": 42.8571,
                        "by_year": {"2024": 2, "2025": 3, "2026": 2},
                    },
                    "watch_rows": [
                        {
                            "signal_date": "2026-05-20",
                            "symbol": "000519",
                            "sleeve": "WYCKOFF_STRUCTURAL_FIFTH_WATCH",
                            "strategy_key": "WYCKOFF_ACCUMULATION",
                            "score": 82.17,
                            "return_20d": 14.2187,
                            "mae_pct": -3.766,
                            "sector_group": "先进制造",
                        }
                    ],
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(DailyPlanService, "WYCKOFF_STRUCTURAL_CAPACITY_SLOT_AUDIT_PATH", artifact)
    monkeypatch.setattr(DailyPlanService, "WYCKOFF_STRUCTURAL_SHADOW_SOURCE_AUDIT_PATH", shadow_artifact)
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 8)
    db.add(
        DailyPlanRunRecord(
            run_id="wyckoff-fifth-watch-run",
            trade_date=signal_date,
            status="COMPLETED",
            completed_steps_json=["STRATEGY_SCAN"],
            summary_json={"signal_date": signal_date.isoformat(), "scan": {"selected": 0}},
        )
    )
    db.flush()

    plan = service.get(signal_date)
    watch = plan["research_combo_summary"]["research_shadow_watch"]

    assert plan["recommendations"] == []
    assert plan["inactive_recommendations"] == []
    assert watch["candidate_key"] == "WYCKOFF_STRUCTURAL_FIFTH_WATCH"
    assert watch["status"] == "RESEARCH_SHADOW_ONLY"
    assert watch["base_combo_key"] == "trend_ex_cyclical_combo_context_source_163_93_v1"
    assert watch["filter_label"] == "structural_wyckoff_only_all_sectors_all_routes_weak_base_structural"
    assert watch["metrics"]["rows"] == 7
    assert watch["metrics"]["average_return_20d_pct"] == pytest.approx(8.2122)
    assert watch["rows"][0]["symbol"] == "000519"
    assert watch["safe_to_trade"] is False
    assert watch["forward_validation_eligible"] is False
    assert watch["creates_trade_thesis"] is False
    assert watch["creates_position"] is False
    assert watch["places_order"] is False
    assert watch["counts_as_formal_forward"] is False
    assert watch["switch_daily_plan_current"] is False
    assert watch["affects_candidate_ranking"] is False
    assert watch["fills_capacity_slot"] is False
    assert watch["can_confirm_buy"] is False


def test_daily_plan_research_combo_summary_exposes_ifind_pit_roe_research_candidate_only(
    db,
    monkeypatch,
    tmp_path,
):
    artifact = tmp_path / "ifind_temp_pit_roe_executable_absorption_precheck_20260703.json"
    source_artifact = tmp_path / "ifind_temp_pit_roe_executable_fill_audit_20260703.json"
    artifact.write_text(
        json.dumps(
            {
                "artifact": "IFIND_TEMP_PIT_ROE_EXECUTABLE_ABSORPTION_PRECHECK",
                "source_artifact": str(source_artifact),
                "research_boundary": {
                    "safe_to_trade": False,
                    "forward_validation_eligible": False,
                    "creates_trade_thesis": False,
                    "creates_position": False,
                    "places_order": False,
                    "counts_as_formal_forward": False,
                    "switches_daily_plan_current": False,
                },
                "decision": {
                    "status": "IFIND_PIT_ROE_EXECUTABLE_PRECHECK_PASSED_RESEARCH_WIRING_CANDIDATE",
                    "primary_action": "PREPARE_RESEARCH_ONLY_WIRING_AND_PAPER_REVIEW_NO_DAILY_PLAN_SWITCH_YET",
                    "absorption": "RESEARCH_WIRING_CANDIDATE_ONLY",
                    "switch_daily_plan_current": False,
                    "hard_blocker_count": 0,
                    "review_blocker_count": 2,
                },
                "numeric_evidence": {
                    "best_rule_key": "pit_roe_lte_10_executable_global_mae_proxy_visible_cap30_y2_s2_m2",
                    "best_delta": {
                        "trade_win_rate_delta_pct": 3.0675,
                        "average_trade_return_delta_pct": 0.714,
                        "average_date_return_delta_pct": 0.3129,
                        "worst_mae_delta_pct": 2.4955,
                    },
                    "best_after_metrics": {
                        "selected_trades": 163,
                        "signal_dates": 93,
                        "trade_win_rate_pct": 68.7117,
                        "average_trade_return_pct": 8.2402,
                        "average_date_return_pct": 3.6106,
                        "worst_date_return_pct": -4.4026,
                        "worst_trade_return_pct": -17.6103,
                        "worst_mae_pct": -19.2567,
                    },
                    "best_after_concentration": {
                        "flags": [],
                        "max_year_share_pct": 42.9448,
                        "dates_with_two_trend_count": 4,
                        "unique_symbols": 158,
                    },
                    "best_added_concentration": {
                        "added_count": 8,
                        "max_added_year_share_pct": 25.0,
                        "max_added_sleeve_share_pct": 25.0,
                    },
                },
                "rule_review": {
                    "threshold": 10,
                    "ranker": "mae_proxy_visible",
                    "replacement_return_cap": 30.0,
                    "max_added_per_year": 2,
                    "max_added_per_sleeve": 2,
                    "max_added_per_month": 2,
                    "removed_symbols": ["002045", "002276"],
                    "added_rows": [
                        {
                            "signal_date": "2025-11-12",
                            "symbol": "000059",
                            "strategy_key": "TREND_PULLBACK",
                            "return_20d": -5.7514,
                            "mae_pct": -6.8646,
                        }
                    ],
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(DailyPlanService, "IFIND_PIT_ROE_EXECUTABLE_ABSORPTION_PRECHECK_PATH", artifact)
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_RESEARCH_WIRING_PROPOSAL_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_research_wiring_proposal.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_PAPER_REVIEW_AUDIT_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_paper_review_audit.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_MANUAL_REVIEW_PACKET_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_manual_review_packet.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_FORMAL_APPROVAL_GATE_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_formal_approval_gate.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_FINAL_APPLICATION_AUDIT_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_final_application_audit.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_FORMAL_APPROVAL_INPUT_PACK_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_formal_approval_input_pack.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_ABSORPTION_APPLICATION_REVIEW_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_absorption_application_review.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_REPLACEMENT_SUPPLY_SUMMARY_AUDIT_PATH",
        tmp_path / "missing_ifind_temp_replacement_supply_summary_audit.json",
    )
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 8)
    db.add(
        DailyPlanRunRecord(
            run_id="ifind-pit-roe-research-candidate-run",
            trade_date=signal_date,
            status="COMPLETED",
            completed_steps_json=["STRATEGY_SCAN"],
            summary_json={"signal_date": signal_date.isoformat(), "scan": {"selected": 0}},
        )
    )
    db.flush()

    plan = service.get(signal_date)
    candidate = plan["research_combo_summary"]["ifind_research_candidate"]

    assert plan["recommendations"] == []
    assert candidate["candidate_key"] == "ifind_pit_roe_lte10_executable_global_fill_v1"
    assert candidate["status"] == "RESEARCH_WIRING_CANDIDATE_ONLY"
    assert candidate["base_combo_key"] == "trend_ex_cyclical_combo_context_source_163_93_v1"
    assert candidate["rule_key"] == "pit_roe_lte_10_executable_global_mae_proxy_visible_cap30_y2_s2_m2"
    assert candidate["metrics"]["selected_sample_count"] == 163
    assert candidate["metrics"]["signal_date_count"] == 93
    assert candidate["metrics"]["managed_win_rate"] == pytest.approx(68.7117)
    assert candidate["metrics"]["managed_average_return"] == pytest.approx(8.2402)
    assert candidate["metrics"]["average_date_return"] == pytest.approx(3.6106)
    assert candidate["delta"]["trade_win_rate_delta_pct"] == pytest.approx(3.0675)
    assert candidate["concentration_warning"]["max_year_share_pct"] == pytest.approx(42.9448)
    assert candidate["added_concentration"]["added_count"] == 8
    assert candidate["rule"]["threshold"] == 10
    assert candidate["rule"]["ranker"] == "mae_proxy_visible"
    assert candidate["rule"]["added_rows"][0]["symbol"] == "000059"
    assert candidate["absorption"] == "RESEARCH_WIRING_CANDIDATE_ONLY"
    assert candidate["hard_blocker_count"] == 0
    assert candidate["review_blocker_count"] == 2
    assert candidate["safe_to_trade"] is False
    assert candidate["forward_validation_eligible"] is False
    assert candidate["creates_trade_thesis"] is False
    assert candidate["creates_position"] is False
    assert candidate["places_order"] is False
    assert candidate["counts_as_formal_forward"] is False
    assert candidate["switch_daily_plan_current"] is False
    assert candidate["affects_candidate_ranking"] is False
    assert candidate["fills_capacity_slot"] is False
    assert candidate["can_confirm_buy"] is False


def test_daily_plan_ifind_pit_roe_candidate_uses_wiring_proposal_when_present(
    db,
    monkeypatch,
    tmp_path,
):
    precheck = tmp_path / "ifind_temp_pit_roe_executable_absorption_precheck_20260703.json"
    proposal = tmp_path / "ifind_temp_pit_roe_research_wiring_proposal_20260703.json"
    precheck.write_text(
        json.dumps(
            {
                "artifact": "IFIND_TEMP_PIT_ROE_EXECUTABLE_ABSORPTION_PRECHECK",
                "source_artifact": str(tmp_path / "fill_audit.json"),
                "research_boundary": {
                    "safe_to_trade": False,
                    "forward_validation_eligible": False,
                    "creates_trade_thesis": False,
                    "creates_position": False,
                    "places_order": False,
                    "counts_as_formal_forward": False,
                    "switches_daily_plan_current": False,
                },
                "decision": {
                    "status": "IFIND_PIT_ROE_EXECUTABLE_PRECHECK_PASSED_RESEARCH_WIRING_CANDIDATE",
                    "primary_action": "PREPARE_RESEARCH_ONLY_WIRING_AND_PAPER_REVIEW_NO_DAILY_PLAN_SWITCH_YET",
                    "absorption": "RESEARCH_WIRING_CANDIDATE_ONLY",
                    "switch_daily_plan_current": False,
                    "hard_blocker_count": 0,
                    "review_blocker_count": 2,
                },
                "numeric_evidence": {
                    "best_rule_key": "pit_roe_lte_10_executable_global_mae_proxy_visible_cap30_y2_s2_m2",
                    "best_after_metrics": {
                        "selected_trades": 163,
                        "signal_dates": 93,
                        "trade_win_rate_pct": 68.7117,
                        "average_trade_return_pct": 8.2402,
                        "average_date_return_pct": 3.6106,
                        "worst_date_return_pct": -4.4026,
                        "worst_trade_return_pct": -17.6103,
                        "worst_mae_pct": -19.2567,
                    },
                },
                "rule_review": {
                    "threshold": 10,
                    "ranker": "mae_proxy_visible",
                    "replacement_return_cap": 30.0,
                    "max_added_per_year": 2,
                    "max_added_per_sleeve": 2,
                    "max_added_per_month": 2,
                    "removed_symbols": ["002045"],
                    "added_rows": [],
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    proposal.write_text(
        json.dumps(
            {
                "artifact": "IFIND_TEMP_PIT_ROE_RESEARCH_WIRING_PROPOSAL",
                "candidate_key": "ifind_pit_roe_lte10_executable_global_fill_v1",
                "research_boundary": {
                    "safe_to_trade": False,
                    "forward_validation_eligible": False,
                    "creates_trade_thesis": False,
                    "creates_position": False,
                    "places_order": False,
                    "counts_as_formal_forward": False,
                    "switches_daily_plan_current": False,
                    "affects_candidate_ranking": False,
                    "can_confirm_buy": False,
                    "daily_plan_input": False,
                },
                "decision": {
                    "status": "IFIND_PIT_ROE_RESEARCH_WIRING_PROPOSED_PAPER_REVIEW_PENDING",
                    "primary_action": "EXECUTE_RESEARCH_ONLY_PAPER_REVIEW_NO_DAILY_PLAN_SWITCH",
                    "research_wiring_proposed": True,
                    "paper_review_status": "PENDING",
                    "hard_blocker_count": 0,
                    "review_blocker_count": 1,
                },
                "wiring_proposal": {
                    "integration_level": "ARTIFACT_BACKED_RESEARCH_ONLY",
                    "daily_plan_surface": "research_combo_summary.ifind_research_candidate",
                },
                "paper_review_plan": {
                    "status": "PAPER_REVIEW_PENDING",
                    "counts_as_formal_forward": False,
                    "creates_outcome": False,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(DailyPlanService, "IFIND_PIT_ROE_EXECUTABLE_ABSORPTION_PRECHECK_PATH", precheck)
    monkeypatch.setattr(DailyPlanService, "IFIND_PIT_ROE_RESEARCH_WIRING_PROPOSAL_PATH", proposal)
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_PAPER_REVIEW_AUDIT_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_paper_review_audit.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_MANUAL_REVIEW_PACKET_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_manual_review_packet.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_FORMAL_APPROVAL_GATE_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_formal_approval_gate.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_FINAL_APPLICATION_AUDIT_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_final_application_audit.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_FORMAL_APPROVAL_INPUT_PACK_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_formal_approval_input_pack.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_ABSORPTION_APPLICATION_REVIEW_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_absorption_application_review.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_REPLACEMENT_SUPPLY_SUMMARY_AUDIT_PATH",
        tmp_path / "missing_ifind_temp_replacement_supply_summary_audit.json",
    )
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 9)
    db.add(
        DailyPlanRunRecord(
            run_id="ifind-pit-roe-wiring-proposal-run",
            trade_date=signal_date,
            status="COMPLETED",
            completed_steps_json=["STRATEGY_SCAN"],
            summary_json={"signal_date": signal_date.isoformat(), "scan": {"selected": 0}},
        )
    )
    db.flush()

    candidate = service.get(signal_date)["research_combo_summary"]["ifind_research_candidate"]

    assert candidate["status"] == "RESEARCH_WIRING_PROPOSED_PAPER_REVIEW_PENDING"
    assert candidate["decision"]["status"] == "IFIND_PIT_ROE_RESEARCH_WIRING_PROPOSED_PAPER_REVIEW_PENDING"
    assert candidate["research_wiring_proposed"] is True
    assert candidate["paper_review_status"] == "PENDING"
    assert candidate["review_blocker_count"] == 1
    assert candidate["review_flags"] == ["PAPER_FORMAL_REVIEW_MISSING"]
    assert candidate["wiring_proposal"]["integration_level"] == "ARTIFACT_BACKED_RESEARCH_ONLY"
    assert candidate["paper_review_plan"]["status"] == "PAPER_REVIEW_PENDING"
    assert candidate["paper_review_plan"]["counts_as_formal_forward"] is False
    assert candidate["safe_to_trade"] is False
    assert candidate["affects_candidate_ranking"] is False
    assert candidate["can_confirm_buy"] is False


def test_daily_plan_ifind_pit_roe_candidate_uses_paper_review_audit_when_present(
    db,
    monkeypatch,
    tmp_path,
):
    precheck = tmp_path / "ifind_temp_pit_roe_executable_absorption_precheck_20260703.json"
    proposal = tmp_path / "ifind_temp_pit_roe_research_wiring_proposal_20260703.json"
    paper_review = tmp_path / "ifind_temp_pit_roe_paper_review_audit_20260703.json"
    formal_preflight = tmp_path / "ifind_temp_pit_roe_formal_review_preflight_20260703.json"
    manual_review = tmp_path / "ifind_temp_pit_roe_manual_review_packet_20260703.json"
    quota_plan = tmp_path / "ifind_temp_breakthrough_quota_plan_20260703.json"
    signoff = tmp_path / "ifind_temp_pit_roe_signoff_readiness_20260703.json"
    absorption_draft = tmp_path / "ifind_temp_pit_roe_absorption_draft_precheck_20260703.json"
    approval_gate = tmp_path / "ifind_temp_pit_roe_formal_approval_gate_20260703.json"
    half_month_plan = tmp_path / "ifind_temp_half_month_breakthrough_plan_20260703.json"
    p1_coverage = tmp_path / "ifind_temp_p1_left_tail_factor_coverage_audit_20260703.json"
    precision_pack = tmp_path / "ifind_temp_next_precision_request_pack_20260703.json"
    precheck.write_text(
        json.dumps(
            {
                "artifact": "IFIND_TEMP_PIT_ROE_EXECUTABLE_ABSORPTION_PRECHECK",
                "research_boundary": {
                    "safe_to_trade": False,
                    "forward_validation_eligible": False,
                    "creates_trade_thesis": False,
                    "creates_position": False,
                    "places_order": False,
                    "counts_as_formal_forward": False,
                    "switches_daily_plan_current": False,
                },
                "decision": {
                    "status": "IFIND_PIT_ROE_EXECUTABLE_PRECHECK_PASSED_RESEARCH_WIRING_CANDIDATE",
                    "primary_action": "PREPARE_RESEARCH_ONLY_WIRING_AND_PAPER_REVIEW_NO_DAILY_PLAN_SWITCH_YET",
                    "absorption": "RESEARCH_WIRING_CANDIDATE_ONLY",
                    "switch_daily_plan_current": False,
                    "hard_blocker_count": 0,
                    "review_blocker_count": 2,
                },
                "numeric_evidence": {
                    "best_rule_key": "pit_roe_lte_10_executable_global_mae_proxy_visible_cap30_y2_s2_m2",
                    "best_after_metrics": {
                        "selected_trades": 163,
                        "signal_dates": 93,
                        "trade_win_rate_pct": 68.7117,
                        "average_trade_return_pct": 8.2402,
                        "average_date_return_pct": 3.6106,
                        "worst_date_return_pct": -4.4026,
                        "worst_trade_return_pct": -17.6103,
                        "worst_mae_pct": -19.2567,
                    },
                },
                "rule_review": {
                    "threshold": 10,
                    "ranker": "mae_proxy_visible",
                    "replacement_return_cap": 30.0,
                    "max_added_per_year": 2,
                    "max_added_per_sleeve": 2,
                    "max_added_per_month": 2,
                    "removed_symbols": ["002045"],
                    "added_rows": [],
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    proposal.write_text(
        json.dumps(
            {
                "artifact": "IFIND_TEMP_PIT_ROE_RESEARCH_WIRING_PROPOSAL",
                "decision": {
                    "status": "IFIND_PIT_ROE_RESEARCH_WIRING_PROPOSED_PAPER_REVIEW_PENDING",
                    "primary_action": "EXECUTE_RESEARCH_ONLY_PAPER_REVIEW_NO_DAILY_PLAN_SWITCH",
                    "research_wiring_proposed": True,
                    "paper_review_status": "PENDING",
                    "hard_blocker_count": 0,
                    "review_blocker_count": 1,
                },
                "wiring_proposal": {
                    "integration_level": "ARTIFACT_BACKED_RESEARCH_ONLY",
                    "daily_plan_surface": "research_combo_summary.ifind_research_candidate",
                },
                "paper_review_plan": {
                    "status": "PAPER_REVIEW_PENDING",
                    "counts_as_formal_forward": False,
                    "creates_outcome": False,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    paper_review.write_text(
        json.dumps(
            {
                "artifact": "IFIND_TEMP_PIT_ROE_PAPER_REVIEW_AUDIT",
                "decision": {
                    "status": "IFIND_PIT_ROE_PAPER_REVIEW_PASSED_RESEARCH_ONLY",
                    "primary_action": "KEEP_RESEARCH_ONLY_AND_REQUIRE_FORMAL_FORWARD_OR_MANUAL_REVIEW_BEFORE_SWITCH",
                    "paper_review_status": "PASSED_RESEARCH_ONLY",
                    "research_only_ready": True,
                    "production_ready": False,
                    "switch_daily_plan_current": False,
                    "review_blocker_count": 0,
                    "formal_forward_required_before_switch": True,
                },
                "remaining_switch_blockers": [
                    "FORMAL_FORWARD_OR_MANUAL_REVIEW_REQUIRED",
                    "NO_PRODUCTION_READY_FLAG",
                    "NO_REAL_TRADE_CONFIRMATION",
                ],
                "gate_checks": [{"key": "selected_trades", "passed": True}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    formal_preflight.write_text(
        json.dumps(
            {
                "artifact": "IFIND_TEMP_PIT_ROE_FORMAL_REVIEW_PREFLIGHT",
                "decision": {
                    "status": "IFIND_PIT_ROE_FORMAL_REVIEW_BLOCKED_RESEARCH_ONLY",
                    "formal_review_ready": False,
                    "absorption_ready": False,
                    "production_ready": False,
                    "switch_daily_plan_current": False,
                    "safe_to_trade": False,
                    "blocker_count": 3,
                    "blockers": [
                        "formal_forward_or_manual_review",
                        "production_ready_flag",
                        "real_trade_confirmation",
                    ],
                },
                "requirements": [
                    {"key": "paper_review_passed", "passed": True},
                    {"key": "formal_forward_or_manual_review", "passed": False},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    manual_review.write_text(
        json.dumps(
            {
                "artifact": "IFIND_TEMP_PIT_ROE_MANUAL_REVIEW_PACKET",
                "decision": {
                    "status": "IFIND_PIT_ROE_MANUAL_REVIEW_REQUIRED_RESEARCH_READY",
                    "primary_action": "MANUAL_REVIEW_REQUIRED_KEEP_RESEARCH_ONLY",
                    "recommended_action": "KEEP_RESEARCH_ONLY_UNTIL_EXPLICIT_FORMAL_REVIEW_APPROVES_NEXT_PATH",
                    "research_ready": True,
                    "manual_review_required": True,
                    "manual_review_approved": False,
                    "formal_review_ready": False,
                    "absorption_ready": False,
                    "production_ready": False,
                    "switch_daily_plan_current": False,
                    "safe_to_trade": False,
                    "blocker_count": 3,
                    "blockers": [
                        "formal_forward_or_manual_review",
                        "production_ready_flag",
                        "real_trade_confirmation",
                    ],
                },
                "evidence_summary": {
                    "paper_review_passed": True,
                    "full_163_93_gate_passed": True,
                    "selected_trades": 163,
                    "signal_dates": 93,
                    "trade_win_rate_pct": 68.7117,
                    "average_trade_return_pct": 8.2402,
                    "average_date_return_pct": 3.6106,
                    "no_trade_boundary_preserved": True,
                },
                "half_month_ifind_priority": {
                    "use_for": [
                        "point-in-time quality/fundamental filters that local sources cannot reconstruct",
                        "left-tail symbol explanations and risk/reward announcement review",
                    ],
                    "do_not_use_for": ["routine daily-bar gaps when local sources already cover the research path"],
                },
                "required_reviewer_decisions": [
                    {
                        "key": "formal_absorption_path",
                        "default_recommendation": "DO_NOT_APPROVE_YET",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    quota_plan.write_text(
        json.dumps(
            {
                "artifact": "IFIND_TEMP_BREAKTHROUGH_QUOTA_PLAN",
                "decision": {
                    "status": "IFIND_TEMP_QUOTA_PLAN_READY_RESEARCH_ONLY",
                    "primary_action": "PRIORITIZE_PIT_ROE_AND_TARGETED_LEFT_TAIL_FACTOR_COVERAGE",
                    "current_best_path": "PIT_ROE_BREAKTHROUGH",
                    "daily_line_gap_priority": "LOW_UNLESS_SPECIFIC_RESEARCH_ARTIFACT_BLOCKED",
                    "absorption_status": "PIT_ROE_RESEARCH_READY_MANUAL_REVIEW_REQUIRED",
                    "production_ready": False,
                    "switch_daily_plan_current": False,
                    "safe_to_trade": False,
                },
                "request_budget": {
                    "estimated_live_ifind_requests": 11,
                    "max_recommended_next_batch_requests": 12,
                    "within_next_batch_budget": True,
                },
                "action_plan": [
                    {
                        "lane": "PIT_ROE_BREAKTHROUGH",
                        "priority": "P0",
                        "title": "Keep PIT ROE as the current strongest iFinD breakthrough candidate",
                        "estimated_ifind_requests": 0,
                        "requires_live_ifind": False,
                    },
                    {
                        "lane": "LEFT_TAIL_FACTOR_COVERAGE",
                        "priority": "P1",
                        "title": "Use remaining iFinD quota only for targeted point-in-time factor coverage",
                        "estimated_ifind_requests": 11,
                        "requires_live_ifind": True,
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    signoff.write_text(
        json.dumps(
            {
                "artifact": "IFIND_TEMP_PIT_ROE_SIGNOFF_READINESS",
                "decision": {
                    "status": "IFIND_PIT_ROE_RESEARCH_SIGNOFF_READY_FORMAL_ABSORPTION_BLOCKED",
                    "primary_action": "SIGN_RESEARCH_ONLY_OR_KEEP_PENDING_BUT_DO_NOT_SWITCH_PRODUCTION",
                    "research_signoff_ready": True,
                    "research_signoff_default": "ACCEPT_RESEARCH_ONLY",
                    "formal_absorption_ready": False,
                    "manual_review_approved": False,
                    "production_ready": False,
                    "switch_daily_plan_current": False,
                    "safe_to_trade": False,
                    "blocker_count": 2,
                    "blockers": ["formal_absorption_path", "real_trade_and_position_boundary"],
                },
                "signoff_items": [
                    {
                        "key": "point_in_time_factor_acceptance",
                        "passed": True,
                        "reviewer_default": "ACCEPT_RESEARCH_ONLY",
                    },
                    {
                        "key": "formal_absorption_path",
                        "passed": False,
                        "reviewer_default": "DO_NOT_APPROVE_YET",
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    absorption_draft.write_text(
        json.dumps(
            {
                "artifact": "IFIND_TEMP_PIT_ROE_ABSORPTION_DRAFT_PRECHECK",
                "decision": {
                    "status": "IFIND_PIT_ROE_ABSORPTION_DRAFT_PREPARED_APPLICATION_BLOCKED",
                    "primary_action": "KEEP_DRAFT_READY_BUT_DO_NOT_APPLY_WITHOUT_FORMAL_APPROVAL",
                    "draft_ready": True,
                    "application_ready": False,
                    "research_signoff_ready": True,
                    "formal_absorption_ready": False,
                    "manual_review_approved": False,
                    "production_ready": False,
                    "switch_daily_plan_current": False,
                    "safe_to_trade": False,
                    "blocker_count": 2,
                    "blockers": ["formal_absorption_approval", "real_trade_boundary"],
                },
                "draft_change_plan": {
                    "integration_level_if_approved": "ARTIFACT_BACKED_RESEARCH_TO_FORMAL_REVIEWED_CANDIDATE",
                    "would_change_daily_plan_ranking": False,
                    "would_create_trade_thesis": False,
                    "would_create_position": False,
                    "would_place_order": False,
                },
                "draft_checks": [
                    {"key": "research_signoff_ready", "status": "PASSED", "passed": True},
                    {"key": "formal_absorption_approval", "status": "BLOCKED", "passed": False},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    approval_gate.write_text(
        json.dumps(
            {
                "artifact": "IFIND_TEMP_PIT_ROE_FORMAL_APPROVAL_GATE",
                "decision": {
                    "status": "IFIND_PIT_ROE_FORMAL_APPROVAL_MISSING_OR_INVALID_APPLICATION_BLOCKED",
                    "primary_action": "WAIT_FOR_EXPLICIT_FORMAL_APPROVAL_ARTIFACT",
                    "formal_approval_present": False,
                    "formal_approval_valid": False,
                    "draft_ready": True,
                    "application_ready": False,
                    "production_ready": False,
                    "switch_daily_plan_current": False,
                    "safe_to_trade": False,
                    "blocker_count": 6,
                    "blockers": [
                        "formal_approval_artifact_present",
                        "approval_artifact_type_valid",
                        "candidate_matches",
                        "formal_absorption_approved",
                        "production_ready_not_granted_by_approval",
                        "no_trade_boundary_preserved",
                    ],
                },
                "approval_checks": [
                    {
                        "key": "formal_approval_artifact_present",
                        "passed": False,
                        "status": "BLOCKED",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    half_month_plan.write_text(
        json.dumps(
            {
                "artifact": "IFIND_TEMP_HALF_MONTH_BREAKTHROUGH_PLAN",
                "decision": {
                    "status": "IFIND_TEMP_HALF_MONTH_BREAKTHROUGH_PLAN_READY_RESEARCH_ONLY",
                    "primary_problem_to_solve": "CURRENT_COMBO_BREAKTHROUGH_WITH_POINT_IN_TIME_AND_EVENT_DATA",
                    "primary_action": "USE_IFIND_FOR_PIT_FACTORS_LEFT_TAIL_EVENTS_AND_DATED_POOL_BREAKTHROUGH",
                    "daily_line_gap_priority": "LOW_ONLY_WHEN_A_SPECIFIC_RESEARCH_ARTIFACT_IS_BLOCKED",
                    "current_best_path": "PIT_ROE_BREAKTHROUGH",
                    "production_ready": False,
                    "switch_daily_plan_current": False,
                    "safe_to_trade": False,
                },
                "temporary_window": {
                    "horizon_days": 15,
                    "not_a_permanent_dependency": True,
                },
                "what_ifind_should_solve": [
                    "point-in-time financial quality that local daily-bar sources cannot reconstruct",
                    "left-tail announcement/event explanations tied to signal-date visibility",
                ],
                "what_ifind_should_not_solve": [
                    "routine daily-bar gaps already covered by BaoStock/MOOTDX/TickFlow",
                    "trade confirmation, thesis creation, positions, orders, or formal-forward evidence",
                ],
                "comparison_rule": {
                    "more_important_than_date_average_alone": [
                        "trade_win_rate",
                        "average_trade_return",
                        "selected_trade_count",
                    ],
                    "date_average_role": "supportive combo-quality metric",
                    "full_gate_required": True,
                },
                "request_budget": {
                    "estimated_live_ifind_requests": 11,
                    "max_recommended_next_batch_requests": 12,
                    "within_next_batch_budget": True,
                },
                "lanes": [
                    {
                        "lane": "PIT_ROE_ABSORPTION_DECISION",
                        "priority": "P0",
                        "estimated_live_ifind_requests": 0,
                        "research_boundary": {
                            "safe_to_trade": False,
                            "creates_trade_thesis": False,
                            "creates_position": False,
                            "places_order": False,
                        },
                    },
                    {
                        "lane": "POINT_IN_TIME_LEFT_TAIL_FACTOR_COVERAGE",
                        "priority": "P1",
                        "estimated_live_ifind_requests": 11,
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    p1_coverage.write_text(
        json.dumps(
            {
                "artifact": "IFIND_TEMP_P1_LEFT_TAIL_FACTOR_COVERAGE_AUDIT",
                "decision": {
                    "status": "IFIND_P1_LEFT_TAIL_FACTOR_COVERAGE_SUPPORTS_PIT_ROE_NOT_GENERAL_FACTOR",
                    "primary_action": "PROMOTE_PIT_ROE_RESEARCH_REVIEW_AND_STOP_BROAD_ROE_SPEND",
                    "absorption": "NOT_ABSORBED",
                    "production_ready": False,
                    "switch_daily_plan_current": False,
                    "safe_to_trade": False,
                    "blocker_count": 2,
                    "blockers": [
                        "report_disclosure_date_sequence_unverified",
                        "high_roe_left_tail_exception_requires_non_roe_explanation",
                    ],
                },
                "coverage_summary": {
                    "target_symbol_count": 9,
                    "roe_covered_symbol_count": 9,
                    "roe_lte_10_symbol_count": 8,
                    "roe_lte_10_symbols": ["002045", "002276"],
                    "sequence_symbols_with_non_null_preview": 0,
                },
                "pit_rule_stability": {
                    "pit_roe_lte10_stable": True,
                    "pit_roe_lte5_stable": False,
                    "threshold_changed_count": 3,
                    "pit_coverage_count": 8,
                },
                "combo_gate_evidence": {
                    "rule_key": "pit_roe_lte_10_executable_global_mae_proxy_visible_cap30_y2_s2_m2",
                    "gate_passed": True,
                    "metrics": {"selected_trades": 163, "signal_dates": 93},
                },
                "next_quota_decision": {
                    "broad_roe_factor_spend": "STOP",
                    "allowed_live_uses": ["verify actual report disclosure dates"],
                },
                "high_roe_left_tail_exceptions": [
                    {"symbol": "603501", "roe": 14.559, "roe_bucket": "ROE_GT_10"}
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    precision_pack.write_text(
        json.dumps(
            {
                "artifact": "IFIND_TEMP_NEXT_PRECISION_REQUEST_PACK",
                "decision": {
                    "status": "IFIND_NEXT_PRECISION_REQUEST_PACK_READY_RESEARCH_ONLY",
                    "primary_action": "RUN_ONLY_DISCLOSURE_EXCEPTION_OR_PRECISE_DATED_SOURCE_REQUESTS",
                    "broad_roe_factor_spend": "STOP",
                    "absorption": "NOT_ABSORBED",
                    "production_ready": False,
                    "switch_daily_plan_current": False,
                    "safe_to_trade": False,
                },
                "request_budget": {
                    "estimated_live_requests": 12,
                    "max_recommended_next_batch_requests": 12,
                    "within_next_batch_budget": True,
                    "request_count": 3,
                },
                "pit_rows_summary": {
                    "pit_row_count": 8,
                    "pit_symbol_count": 8,
                    "pit_symbols": ["002045", "002276"],
                },
                "high_roe_exceptions": [
                    {"symbol": "603501", "roe": 14.559}
                ],
                "requests": [
                    {
                        "request_id": "PIT_DISCLOSURE_DATE_SEQUENCE_001",
                        "lane": "DISCLOSURE_DATE_VISIBILITY_VERIFICATION",
                        "priority": "P0",
                        "estimated_live_requests": 1,
                    },
                    {
                        "request_id": "HIGH_ROE_LEFT_TAIL_EVENT_EXPLANATION_001",
                        "lane": "HIGH_ROE_LEFT_TAIL_EXCEPTION_EXPLANATION",
                        "priority": "P1",
                        "estimated_live_requests": 10,
                    },
                ],
                "explicit_stop_items": [
                    {"item": "BROAD_ROE_FACTOR_REFRESH"},
                    {"item": "ROUTINE_DAILY_LINE_GAP_BACKFILL"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(DailyPlanService, "IFIND_PIT_ROE_EXECUTABLE_ABSORPTION_PRECHECK_PATH", precheck)
    monkeypatch.setattr(DailyPlanService, "IFIND_PIT_ROE_RESEARCH_WIRING_PROPOSAL_PATH", proposal)
    monkeypatch.setattr(DailyPlanService, "IFIND_PIT_ROE_PAPER_REVIEW_AUDIT_PATH", paper_review)
    monkeypatch.setattr(DailyPlanService, "IFIND_PIT_ROE_FORMAL_REVIEW_PREFLIGHT_PATH", formal_preflight)
    monkeypatch.setattr(DailyPlanService, "IFIND_PIT_ROE_MANUAL_REVIEW_PACKET_PATH", manual_review)
    monkeypatch.setattr(DailyPlanService, "IFIND_BREAKTHROUGH_QUOTA_PLAN_PATH", quota_plan)
    monkeypatch.setattr(DailyPlanService, "IFIND_PIT_ROE_SIGNOFF_READINESS_PATH", signoff)
    monkeypatch.setattr(DailyPlanService, "IFIND_PIT_ROE_ABSORPTION_DRAFT_PRECHECK_PATH", absorption_draft)
    monkeypatch.setattr(DailyPlanService, "IFIND_PIT_ROE_FORMAL_APPROVAL_GATE_PATH", approval_gate)
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_FINAL_APPLICATION_AUDIT_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_final_application_audit.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_FORMAL_APPROVAL_INPUT_PACK_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_formal_approval_input_pack.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_PIT_ROE_ABSORPTION_APPLICATION_REVIEW_PATH",
        tmp_path / "missing_ifind_temp_pit_roe_absorption_application_review.json",
    )
    monkeypatch.setattr(
        DailyPlanService,
        "IFIND_REPLACEMENT_SUPPLY_SUMMARY_AUDIT_PATH",
        tmp_path / "missing_ifind_temp_replacement_supply_summary_audit.json",
    )
    monkeypatch.setattr(DailyPlanService, "IFIND_HALF_MONTH_BREAKTHROUGH_PLAN_PATH", half_month_plan)
    monkeypatch.setattr(DailyPlanService, "IFIND_P1_LEFT_TAIL_FACTOR_COVERAGE_AUDIT_PATH", p1_coverage)
    monkeypatch.setattr(DailyPlanService, "IFIND_NEXT_PRECISION_REQUEST_PACK_PATH", precision_pack)
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 10)
    db.add(
        DailyPlanRunRecord(
            run_id="ifind-pit-roe-paper-review-run",
            trade_date=signal_date,
            status="COMPLETED",
            completed_steps_json=["STRATEGY_SCAN"],
            summary_json={"signal_date": signal_date.isoformat(), "scan": {"selected": 0}},
        )
    )
    db.flush()

    candidate = service.get(signal_date)["research_combo_summary"]["ifind_research_candidate"]

    assert candidate["status"] == "PAPER_REVIEW_PASSED_RESEARCH_ONLY"
    assert candidate["decision"]["status"] == "IFIND_PIT_ROE_PAPER_REVIEW_PASSED_RESEARCH_ONLY"
    assert candidate["decision"]["research_only_ready"] is True
    assert candidate["paper_review_status"] == "PASSED_RESEARCH_ONLY"
    assert candidate["research_only_ready"] is True
    assert candidate["production_ready"] is False
    assert candidate["review_blocker_count"] == 0
    assert candidate["review_flags"] == []
    assert candidate["paper_review"]["remaining_switch_blockers"][0] == "FORMAL_FORWARD_OR_MANUAL_REVIEW_REQUIRED"
    assert candidate["paper_review"]["production_ready"] is False
    assert candidate["paper_review"]["switch_daily_plan_current"] is False
    assert candidate["formal_review_preflight"]["status"] == "IFIND_PIT_ROE_FORMAL_REVIEW_BLOCKED_RESEARCH_ONLY"
    assert candidate["formal_review_preflight"]["formal_review_ready"] is False
    assert candidate["formal_review_preflight"]["absorption_ready"] is False
    assert candidate["formal_review_preflight"]["blocker_count"] == 3
    assert candidate["formal_review_preflight"]["blockers"] == [
        "formal_forward_or_manual_review",
        "production_ready_flag",
        "real_trade_confirmation",
    ]
    assert candidate["decision"]["formal_review_ready"] is False
    assert candidate["decision"]["absorption_ready"] is False
    assert candidate["decision"]["formal_review_blocker_count"] == 3
    assert candidate["manual_review_packet"]["status"] == "IFIND_PIT_ROE_MANUAL_REVIEW_REQUIRED_RESEARCH_READY"
    assert candidate["manual_review_packet"]["manual_review_required"] is True
    assert candidate["manual_review_packet"]["manual_review_approved"] is False
    assert candidate["manual_review_packet"]["production_ready"] is False
    assert candidate["manual_review_packet"]["switch_daily_plan_current"] is False
    assert candidate["manual_review_packet"]["evidence_summary"]["full_163_93_gate_passed"] is True
    assert candidate["manual_review_packet"]["half_month_ifind_priority"]["use_for"][0].startswith("point-in-time")
    assert candidate["manual_review_packet"]["required_reviewer_decisions"][0]["key"] == "formal_absorption_path"
    assert candidate["decision"]["manual_review_required"] is True
    assert candidate["decision"]["manual_review_approved"] is False
    assert candidate["quota_plan"]["status"] == "IFIND_TEMP_QUOTA_PLAN_READY_RESEARCH_ONLY"
    assert candidate["quota_plan"]["current_best_path"] == "PIT_ROE_BREAKTHROUGH"
    assert candidate["quota_plan"]["request_budget"]["estimated_live_ifind_requests"] == 11
    assert candidate["quota_plan"]["action_plan"][0]["priority"] == "P0"
    assert candidate["quota_plan"]["production_ready"] is False
    assert candidate["quota_plan"]["switch_daily_plan_current"] is False
    assert candidate["quota_plan"]["safe_to_trade"] is False
    assert (
        candidate["signoff_readiness"]["status"]
        == "IFIND_PIT_ROE_RESEARCH_SIGNOFF_READY_FORMAL_ABSORPTION_BLOCKED"
    )
    assert candidate["signoff_readiness"]["research_signoff_ready"] is True
    assert candidate["signoff_readiness"]["research_signoff_default"] == "ACCEPT_RESEARCH_ONLY"
    assert candidate["signoff_readiness"]["formal_absorption_ready"] is False
    assert candidate["signoff_readiness"]["manual_review_approved"] is False
    assert candidate["signoff_readiness"]["production_ready"] is False
    assert candidate["signoff_readiness"]["switch_daily_plan_current"] is False
    assert candidate["signoff_readiness"]["safe_to_trade"] is False
    assert candidate["signoff_readiness"]["blockers"] == [
        "formal_absorption_path",
        "real_trade_and_position_boundary",
    ]
    assert candidate["signoff_readiness"]["signoff_items"][0]["key"] == "point_in_time_factor_acceptance"
    assert (
        candidate["absorption_draft_precheck"]["status"]
        == "IFIND_PIT_ROE_ABSORPTION_DRAFT_PREPARED_APPLICATION_BLOCKED"
    )
    assert candidate["absorption_draft_precheck"]["draft_ready"] is True
    assert candidate["absorption_draft_precheck"]["application_ready"] is False
    assert candidate["absorption_draft_precheck"]["formal_absorption_ready"] is False
    assert candidate["absorption_draft_precheck"]["manual_review_approved"] is False
    assert candidate["absorption_draft_precheck"]["production_ready"] is False
    assert candidate["absorption_draft_precheck"]["switch_daily_plan_current"] is False
    assert candidate["absorption_draft_precheck"]["safe_to_trade"] is False
    assert candidate["absorption_draft_precheck"]["blockers"] == [
        "formal_absorption_approval",
        "real_trade_boundary",
    ]
    assert candidate["absorption_draft_precheck"]["draft_change_plan"]["would_place_order"] is False
    assert (
        candidate["formal_approval_gate"]["status"]
        == "IFIND_PIT_ROE_FORMAL_APPROVAL_MISSING_OR_INVALID_APPLICATION_BLOCKED"
    )
    assert candidate["formal_approval_gate"]["formal_approval_present"] is False
    assert candidate["formal_approval_gate"]["formal_approval_valid"] is False
    assert candidate["formal_approval_gate"]["draft_ready"] is True
    assert candidate["formal_approval_gate"]["application_ready"] is False
    assert candidate["formal_approval_gate"]["production_ready"] is False
    assert candidate["formal_approval_gate"]["switch_daily_plan_current"] is False
    assert candidate["formal_approval_gate"]["safe_to_trade"] is False
    assert candidate["formal_approval_gate"]["blockers"][0] == "formal_approval_artifact_present"
    assert candidate["formal_approval_gate"]["approval_checks"][0]["passed"] is False
    assert (
        candidate["half_month_breakthrough_plan"]["status"]
        == "IFIND_TEMP_HALF_MONTH_BREAKTHROUGH_PLAN_READY_RESEARCH_ONLY"
    )
    assert (
        candidate["half_month_breakthrough_plan"]["primary_problem_to_solve"]
        == "CURRENT_COMBO_BREAKTHROUGH_WITH_POINT_IN_TIME_AND_EVENT_DATA"
    )
    assert (
        candidate["half_month_breakthrough_plan"]["daily_line_gap_priority"]
        == "LOW_ONLY_WHEN_A_SPECIFIC_RESEARCH_ARTIFACT_IS_BLOCKED"
    )
    assert candidate["half_month_breakthrough_plan"]["temporary_window"]["horizon_days"] == 15
    assert candidate["half_month_breakthrough_plan"]["request_budget"]["estimated_live_ifind_requests"] == 11
    assert candidate["half_month_breakthrough_plan"]["lanes"][0]["lane"] == "PIT_ROE_ABSORPTION_DECISION"
    assert (
        candidate["half_month_breakthrough_plan"]["comparison_rule"][
            "more_important_than_date_average_alone"
        ][0]
        == "trade_win_rate"
    )
    assert candidate["half_month_breakthrough_plan"]["production_ready"] is False
    assert candidate["half_month_breakthrough_plan"]["switch_daily_plan_current"] is False
    assert candidate["half_month_breakthrough_plan"]["safe_to_trade"] is False
    assert (
        candidate["p1_left_tail_factor_coverage_audit"]["status"]
        == "IFIND_P1_LEFT_TAIL_FACTOR_COVERAGE_SUPPORTS_PIT_ROE_NOT_GENERAL_FACTOR"
    )
    assert (
        candidate["p1_left_tail_factor_coverage_audit"]["primary_action"]
        == "PROMOTE_PIT_ROE_RESEARCH_REVIEW_AND_STOP_BROAD_ROE_SPEND"
    )
    assert candidate["p1_left_tail_factor_coverage_audit"]["coverage_summary"]["target_symbol_count"] == 9
    assert candidate["p1_left_tail_factor_coverage_audit"]["coverage_summary"]["roe_covered_symbol_count"] == 9
    assert candidate["p1_left_tail_factor_coverage_audit"]["pit_rule_stability"]["pit_roe_lte10_stable"] is True
    assert candidate["p1_left_tail_factor_coverage_audit"]["pit_rule_stability"]["pit_roe_lte5_stable"] is False
    assert candidate["p1_left_tail_factor_coverage_audit"]["combo_gate_evidence"]["gate_passed"] is True
    assert candidate["p1_left_tail_factor_coverage_audit"]["next_quota_decision"]["broad_roe_factor_spend"] == "STOP"
    assert candidate["p1_left_tail_factor_coverage_audit"]["high_roe_left_tail_exceptions"][0]["symbol"] == "603501"
    assert candidate["p1_left_tail_factor_coverage_audit"]["production_ready"] is False
    assert candidate["p1_left_tail_factor_coverage_audit"]["switch_daily_plan_current"] is False
    assert candidate["p1_left_tail_factor_coverage_audit"]["safe_to_trade"] is False
    assert candidate["next_precision_request_pack"]["status"] == "IFIND_NEXT_PRECISION_REQUEST_PACK_READY_RESEARCH_ONLY"
    assert (
        candidate["next_precision_request_pack"]["primary_action"]
        == "RUN_ONLY_DISCLOSURE_EXCEPTION_OR_PRECISE_DATED_SOURCE_REQUESTS"
    )
    assert candidate["next_precision_request_pack"]["broad_roe_factor_spend"] == "STOP"
    assert candidate["next_precision_request_pack"]["request_budget"]["estimated_live_requests"] == 12
    assert candidate["next_precision_request_pack"]["request_budget"]["within_next_batch_budget"] is True
    assert candidate["next_precision_request_pack"]["requests"][0]["lane"] == "DISCLOSURE_DATE_VISIBILITY_VERIFICATION"
    assert candidate["next_precision_request_pack"]["high_roe_exceptions"][0]["symbol"] == "603501"
    assert candidate["next_precision_request_pack"]["explicit_stop_items"][0]["item"] == "BROAD_ROE_FACTOR_REFRESH"
    assert candidate["next_precision_request_pack"]["production_ready"] is False
    assert candidate["next_precision_request_pack"]["switch_daily_plan_current"] is False
    assert candidate["next_precision_request_pack"]["safe_to_trade"] is False
    assert candidate["safe_to_trade"] is False
    assert candidate["forward_validation_eligible"] is False
    assert candidate["creates_trade_thesis"] is False
    assert candidate["creates_position"] is False
    assert candidate["places_order"] is False
    assert candidate["counts_as_formal_forward"] is False
    assert candidate["switch_daily_plan_current"] is False
    assert candidate["affects_candidate_ranking"] is False
    assert candidate["can_confirm_buy"] is False


def test_daily_plan_mature_outcome_feedback_suggests_sample_expansion():
    feedback = DailyPlanService._research_combo_mature_outcome_feedback(
        [
            {
                "research_sleeve": "SECTOR_ROUTE",
                "total": 4,
                "mature": 4,
                "pending": 0,
                "managed_sample_count": 4,
                "managed_win_rate": 75.0,
                "managed_average_return": 4.2,
                "iteration_decision": {
                    "quality_status": "TRIAL_SAMPLE_EXPANSION_REQUIRED",
                    "next_action": "EXPAND_DAILY_PLAN_TRIAL_SAMPLES",
                    "research_priority": "HIGH",
                    "minimum_mature_samples": 10,
                    "target_mature_samples": 40,
                    "reason": "成熟样本不足。",
                },
            },
            {
                "research_sleeve": "DEFENSIVE_REPLACEMENT",
                "total": 10,
                "mature": 10,
                "pending": 0,
                "managed_sample_count": 10,
                "managed_win_rate": 70.0,
                "managed_average_return": 3.5,
                "iteration_decision": {
                    "quality_status": "TRIAL_PATH_PROMISING",
                    "next_action": "ACCUMULATE_OFFICIAL_FORWARD_OR_MORE_TRIAL",
                    "research_priority": "MEDIUM",
                    "minimum_mature_samples": 10,
                    "target_mature_samples": 40,
                    "reason": "路径质量暂时达标。",
                },
            },
        ],
        portfolio_status={"recommended_action": "WAIT_FOR_TRIAL_MATURITY"},
        review_schedule={"status": "NO_PENDING_TRIAL", "next_review_date": None},
    )

    assert feedback["status"] == "OUTCOME_FEEDBACK_EXPAND_SAMPLE"
    assert feedback["primary_action"] == "EXPAND_DAILY_PLAN_TRIAL_SAMPLES"
    assert feedback["mature"] == 14
    assert feedback["pending"] == 0
    assert feedback["action_counts"]["EXPAND_DAILY_PLAN_TRIAL_SAMPLES"] == 1
    assert feedback["action_counts"]["ACCUMULATE_OFFICIAL_FORWARD_OR_MORE_TRIAL"] == 1
    assert feedback["sleeves"][0]["research_sleeve"] == "SECTOR_ROUTE"
    assert feedback["sleeves"][0]["recommended_action"] == "EXPAND_DAILY_PLAN_TRIAL_SAMPLES"
    assert feedback["safe_to_trade"] is False
    assert feedback["forward_validation_eligible"] is False


def test_daily_plan_pending_monitoring_marks_three_day_reference_reclaim_failure(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 5)
    item = thesis("research-combo-no-reclaim", "009946", sector="矿物制品")
    item.signal_date = signal_date
    item.origin = "DAILY_PLAN"
    item.strategy_key = "SECTOR_ROUTE_RESEARCH"
    item.strategy_family = "SECTOR_ROUTE_RESEARCH"
    item.status = "WAITING"
    item.reference_price = 10
    item.stop_loss = 8
    item.take_profit_1 = 12
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "SECTOR_ROUTE",
        "forward_validation_eligible": False,
        "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
    }
    db.add(item)
    for offset, close in enumerate([9.8, 9.6, 9.7], start=1):
        db.add(
            DailyBarRecord(
                symbol="009946",
                trade_date=signal_date + timedelta(days=offset),
                open=float(close),
                high=float(close + 0.1),
                low=float(close - 0.1),
                close=float(close),
                qfq_open=float(close),
                qfq_high=float(close + 0.1),
                qfq_low=float(close - 0.1),
                qfq_close=float(close),
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
            )
        )
    db.flush()

    monitoring = service._research_combo_pending_monitoring([item], today=signal_date + timedelta(days=3))
    row = monitoring[item.thesis_id]
    summary = service._research_combo_monitoring_summary([row])

    assert row["reference_reclaim_status"] == "REFERENCE_NOT_RECLAIMED_3D"
    assert row["reference_reclaimed_within_3d"] is False
    assert row["reference_reclaim_day"] is None
    assert summary["reference_reclaim_status"] == "ALL_REFERENCE_NOT_RECLAIMED_3D"
    assert summary["reference_not_reclaimed_3d_count"] == 1
    assert summary["forward_validation_eligible"] is False


def test_daily_plan_research_combo_summary_exposes_all_cash_slots_when_empty(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 6)
    run = DailyPlanRunRecord(
        run_id="research-combo-empty-cash-run",
        trade_date=signal_date,
        status="COMPLETED",
        completed_steps_json=["STRATEGY_SCAN"],
        summary_json={"signal_date": signal_date.isoformat(), "scan": {"selected": 0}},
    )
    db.add(run)
    db.flush()

    plan = service.get(signal_date)
    summary = plan["research_combo_summary"]

    assert summary["total"] == 0
    assert summary["target_slots"] == 4
    assert summary["stock_slots"] == 0
    assert summary["cash_reserve_slots"] == 4
    assert summary["stock_sleeve_count"] == 0
    assert summary["actionable"] == 0
    assert summary["missed"] == 0
    assert len(summary["slot_plan"]) == 4
    assert {item["research_sleeve"] for item in summary["slot_plan"]} == {"CASH_RESERVE"}
    assert {item["slot_type"] for item in summary["slot_plan"]} == {"CASH_RESERVE"}
    assert {item["safe_to_trade"] for item in summary["slot_plan"]} == {False}
    assert summary["review_schedule"]["status"] == "NO_PENDING_TRIALS"
    assert summary["portfolio_status"]["status"] == "CASH_RESERVE_ONLY"
    assert summary["portfolio_status"]["readiness"] == "NO_ACTIVE_STOCK_TRIAL"
    assert summary["portfolio_status"]["recommended_action"] == "CREATE_DAILY_PLAN_TRIAL_SAMPLES"
    assert summary["portfolio_status"]["stock_slots"] == 0
    assert summary["portfolio_status"]["cash_reserve_slots"] == 4
    assert summary["portfolio_status"]["slot_fill_ratio"] == 0
    assert summary["portfolio_status"]["forward_validation_eligible"] is False


def test_daily_plan_research_combo_summary_marks_market_gate_cash_reserve(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 7)
    run = DailyPlanRunRecord(
        run_id="research-combo-market-gate-cash-run",
        trade_date=signal_date,
        status="COMPLETED",
        completed_steps_json=["MARKET_GATE"],
        summary_json={
            "signal_date": signal_date.isoformat(),
            "market_regime": {"regime": "CRASH"},
            "scan": {
                "selected": 0,
                "blocked": True,
                "block_stage": "MARKET_GATE",
                "reason": "CRASH",
            },
        },
    )
    db.add(run)
    db.flush()

    summary = service.get(signal_date)["research_combo_summary"]

    assert summary["status"] == "MARKET_RISK_CASH_RESERVE"
    assert summary["readiness"] == "RISK_OFF_OBSERVE_ONLY"
    assert summary["recommended_action"] == "WAIT_FOR_MARKET_RISK_TO_EASE"
    assert summary["reason_codes"] == ["MARKET_GATE_CRASH"]
    assert summary["priority_sleeve"] == "CASH_RESERVE"
    assert summary["regime_allocation"]["status"] == "MARKET_RISK_CASH_RESERVE"
    assert summary["regime_allocation"]["recommended_action"] == "WAIT_FOR_MARKET_RISK_TO_EASE"
    assert summary["regime_allocation"]["regime"] == "CRASH"
    assert summary["regime_allocation"]["cash_reserve_slots"] == 4
    assert summary["regime_allocation"]["reason_codes"] == ["MARKET_GATE_CRASH"]
    assert summary["regime_allocation"]["forward_validation_eligible"] is False
    assert summary["stock_slots"] == 0
    assert summary["cash_reserve_slots"] == 4
    assert {item["research_sleeve"] for item in summary["slot_plan"]} == {"CASH_RESERVE"}
    assert {item["slot_type"] for item in summary["slot_plan"]} == {"CASH_RESERVE"}
    assert {item["safe_to_trade"] for item in summary["slot_plan"]} == {False}
    assert summary["portfolio_status"]["status"] == "MARKET_RISK_CASH_RESERVE"
    assert summary["forward_progress"]["status"] == "MARKET_RISK_CASH_RESERVE"
    assert summary["forward_progress"]["next_action"] == "WAIT_FOR_MARKET_RISK_TO_EASE"
    assert summary["sample_acquisition_plan"]["status"] == "MARKET_RISK_PAUSED"
    assert summary["sample_acquisition_plan"]["primary_action"] == "WAIT_FOR_MARKET_RISK_TO_EASE"
    assert summary["sample_acquisition_plan"]["can_run_now"] is False
    assert summary["sample_acquisition_plan"]["blocked_reason"] == "MARKET_GATE_CRASH"
    assert summary["portfolio_status"]["forward_validation_eligible"] is False


def test_daily_plan_research_combo_monitoring_explains_symbol_data_lag(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 4, 1)
    monkeypatch.setattr("app.services.daily_plan_service.beijing_today", lambda: date(2098, 4, 2))
    db.add(
        DailyPlanRunRecord(
            run_id="research-combo-symbol-lag-run",
            trade_date=signal_date,
            status="COMPLETED",
            completed_steps_json=["STRATEGY_SCAN"],
            summary_json={"signal_date": signal_date.isoformat(), "scan": {"selected": 1}},
        )
    )
    item = thesis("research-combo-symbol-lag", "009946", sector="空运")
    item.signal_date = signal_date
    item.origin = "DAILY_PLAN"
    item.strategy_key = "DEFENSIVE_REPLACEMENT"
    item.strategy_family = "DEFENSIVE_REPLACEMENT"
    item.status = "WAITING"
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "DEFENSIVE_REPLACEMENT",
        "forward_validation_eligible": False,
        "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
    }
    db.add_all(
        [
            item,
            DailyBarRecord(
                symbol="009946",
                trade_date=signal_date,
                open=10,
                high=10.2,
                low=9.8,
                close=10,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
            ),
            DailyBarRecord(
                symbol="009999",
                trade_date=date(2098, 4, 2),
                open=10,
                high=10.2,
                low=9.8,
                close=10,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
            ),
        ]
    )
    db.flush()

    summary = service.get(signal_date)["research_combo_summary"]
    monitoring = summary["pending_monitoring"][0]

    assert monitoring["status"] == "NO_FUTURE_BAR_YET"
    assert monitoring["reason"] == "SYMBOL_DATA_NOT_AFTER_SIGNAL"
    assert monitoring["latest_market_date"] == "2098-04-02"
    assert monitoring["latest_symbol_date"] == "2098-04-01"
    assert summary["monitoring_summary"]["reason_counts"] == {"SYMBOL_DATA_NOT_AFTER_SIGNAL": 1}
    assert summary["monitoring_summary"]["recommended_action"] == "REFRESH_SYMBOL_DAILY_BARS_FOR_TRIAL_MONITORING"


def test_daily_plan_trial_monitoring_backfill_targets_symbol_lag(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 4, 3)
    monkeypatch.setattr("app.services.daily_plan_service.beijing_today", lambda: date(2098, 4, 4))
    db.add(
        DailyPlanRunRecord(
            run_id="research-combo-targeted-backfill-run",
            trade_date=signal_date,
            status="COMPLETED",
            completed_steps_json=["STRATEGY_SCAN"],
            summary_json={"signal_date": signal_date.isoformat(), "scan": {"selected": 1}},
        )
    )
    item = thesis("research-combo-targeted-backfill", "009947", sector="空运")
    item.signal_date = signal_date
    item.origin = "DAILY_PLAN"
    item.strategy_key = "DEFENSIVE_REPLACEMENT"
    item.strategy_family = "DEFENSIVE_REPLACEMENT"
    item.status = "WAITING"
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "DEFENSIVE_REPLACEMENT",
        "forward_validation_eligible": False,
        "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
    }
    db.add_all(
        [
            item,
            DailyBarRecord(
                symbol="009947",
                trade_date=signal_date,
                open=10,
                high=10.2,
                low=9.8,
                close=10,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
            ),
            DailyBarRecord(
                symbol="009999",
                trade_date=date(2098, 4, 4),
                open=10,
                high=10.2,
                low=9.8,
                close=10,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
            ),
        ]
    )
    db.flush()
    calls = []

    def fake_backfill_recent_daily(**kwargs):
        calls.append(kwargs)
        return {
            "requested": 1,
            "completed": 1,
            "failed": 0,
            "inserted": 1,
            "updated": 0,
            "symbols": [{"symbol": "009947", "inserted": 1}],
        }

    monkeypatch.setattr(service.data, "backfill_recent_daily", fake_backfill_recent_daily)

    result = service.backfill_trial_monitoring_daily_bars(signal_date)

    assert calls == [
        {
            "days": 1,
            "limit": 1,
            "dates": [date(2098, 4, 4)],
            "symbols": ["009947"],
        }
    ]
    assert result["status"] == "COMPLETED"
    assert result["symbols"] == ["009947"]
    assert result["target_dates"] == ["2098-04-04"]
    assert result["before_monitoring_summary"]["recommended_action"] == "REFRESH_SYMBOL_DAILY_BARS_FOR_TRIAL_MONITORING"
    assert result["backfill"]["inserted"] == 1


def test_daily_plan_research_combo_review_schedule_flags_due_trials():
    queue = [
        {
            "symbol": "009944",
            "name": "到期行业",
            "research_sleeve": "SECTOR_ROUTE",
            "expected_maturity_date": "2098-03-05",
            "maturity_status": "PENDING",
            "review_ready": True,
        },
        {
            "symbol": "009945",
            "name": "未到期防守",
            "research_sleeve": "DEFENSIVE_REPLACEMENT",
            "expected_maturity_date": "2098-03-20",
            "maturity_status": "PENDING",
            "review_ready": False,
        },
    ]

    schedule = DailyPlanService._research_combo_review_schedule(queue, today=date(2098, 3, 6))

    assert schedule["status"] == "REVIEW_DUE"
    assert schedule["next_review_date"] == "2098-03-05"
    assert schedule["days_to_next_review"] == 0
    assert schedule["due_count"] == 1
    assert schedule["pending_count"] == 2
    assert schedule["due_symbols"][0]["symbol"] == "009944"
    assert schedule["recommended_action"] == "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS"


def test_daily_plan_research_combo_review_schedule_uses_weekday_review_date(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 6, 25)
    item = thesis("research-combo-weekend-review", "009963", strategy_key="SECTOR_ROUTE_RESEARCH")
    item.signal_date = signal_date
    item.origin = "DAILY_PLAN"
    item.max_holding_days = 10
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "SECTOR_ROUTE",
        "forward_validation_eligible": False,
        "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
    }

    maturity = service._research_combo_maturity_item(item, None, today=date(2098, 6, 27))
    schedule = DailyPlanService._research_combo_review_schedule(
        [{**maturity, "research_sleeve": "SECTOR_ROUTE"}],
        today=date(2098, 6, 27),
    )

    assert maturity["expected_maturity_date"] == "2098-07-05"
    assert maturity["review_available_date"] == "2098-07-07"
    assert maturity["review_date_source"] == "WEEKDAY_FALLBACK"
    assert maturity["review_ready"] is False
    assert schedule["next_review_date"] == "2098-07-07"
    assert schedule["days_to_next_review"] == 10
    assert schedule["next_symbols"][0]["expected_maturity_date"] == "2098-07-05"
    assert schedule["next_symbols"][0]["review_available_date"] == "2098-07-07"
    assert schedule["next_symbols"][0]["review_date_source"] == "WEEKDAY_FALLBACK"


def test_daily_plan_research_combo_review_date_uses_local_market_data(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 28)
    item = thesis("research-combo-local-market-review", "009964", strategy_key="SECTOR_ROUTE_RESEARCH")
    item.signal_date = signal_date
    item.origin = "DAILY_PLAN"
    item.max_holding_days = 10
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "SECTOR_ROUTE",
        "forward_validation_eligible": False,
        "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
    }
    db.add(
        DailyBarRecord(
            symbol="000001",
            trade_date=date(2098, 4, 10),
            open=10,
            high=10.5,
            low=9.8,
            close=10.2,
            pre_close=10,
            volume=1000,
            amount=10200,
            trade_status="TRADING",
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.flush()

    maturity = service._research_combo_maturity_item(item, None, today=date(2098, 4, 8))
    schedule = DailyPlanService._research_combo_review_schedule(
        [{**maturity, "research_sleeve": "SECTOR_ROUTE"}],
        today=date(2098, 4, 8),
    )

    assert maturity["expected_maturity_date"] == "2098-04-07"
    assert maturity["review_available_date"] == "2098-04-10"
    assert maturity["review_date_source"] == "LOCAL_MARKET_DATA"
    assert maturity["review_ready"] is False
    assert schedule["next_review_date"] == "2098-04-10"
    assert schedule["next_symbols"][0]["review_date_source"] == "LOCAL_MARKET_DATA"


def test_daily_plan_combo_summary_warns_from_recent_historical_replay(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 4, 20)
    run = DailyPlanRunRecord(
        run_id="research-combo-historical-warning-run",
        trade_date=signal_date,
        status="COMPLETED",
        completed_steps_json=["STRATEGY_SCAN"],
        summary_json={"signal_date": signal_date.isoformat()},
    )
    current = thesis("research-combo-current-weak", "009946", strategy_key="WEAK_SUPPORT_RECLAIM")
    current.signal_date = signal_date
    current.origin = "DAILY_PLAN"
    current.status = "WAITING"
    current.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "WEAK_REPAIR",
        "forward_validation_eligible": False,
        "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
    }
    db.add_all([run, current])
    for index, managed_return in enumerate([-2.0, -1.0, -3.0, 1.0, -0.5]):
        historical = thesis(
            f"research-combo-historical-weak-{index}",
            f"00894{index}",
            strategy_key="WEAK_SUPPORT_RECLAIM",
        )
        historical.signal_date = signal_date - timedelta(days=10 - index)
        historical.origin = "DAILY_PLAN"
        historical.status = "WAITING"
        historical.features_json = {
            "recommendation_tier": "RESEARCH_TRIAL",
            "forward_validation_eligible": False,
            "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
        }
        db.add(historical)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=historical.thesis_id,
                return_20d=managed_return,
                maturity_status="MATURE",
                details_json={"managed_return": managed_return, "managed_exit_reason": "TIME_EXIT"},
            )
        )
    db.flush()

    plan = service.get(signal_date)
    sleeve = next(
        item for item in plan["research_combo_summary"]["sleeves"]
        if item["research_sleeve"] == "WEAK_REPAIR"
    )

    assert sleeve["research_sleeve"] == "WEAK_REPAIR"
    assert sleeve["historical_replay_context"]["status"] == "HISTORICAL_REPLAY_REWORK_WARNING"
    assert sleeve["historical_replay_context"]["first_day_context"]["status"] == "NO_FIRST_DAY_CONTEXT"
    assert sleeve["historical_replay_context"]["managed_sample_count"] == 5
    assert sleeve["iteration_decision"]["quality_status"] == "TRIAL_HISTORICAL_REPLAY_WARNING"
    assert sleeve["iteration_decision"]["next_action"] == "PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL"


def test_daily_plan_historical_context_links_first_day_loss_to_managed_outcome(db):
    service = DailyPlanService(db)
    start = date(2098, 4, 1)
    for index, managed_return in enumerate([-3.0, -2.0, -4.0, -1.0, -5.0]):
        item = thesis(
            f"research-combo-first-day-loss-{index}",
            f"00897{index}",
            strategy_key="SECTOR_ROUTE_RESEARCH",
        )
        item.signal_date = start + timedelta(days=index)
        item.origin = "DAILY_PLAN"
        item.status = "WAITING"
        item.features_json = {
            "recommendation_tier": "RESEARCH_TRIAL",
            "research_sleeve": "SECTOR_ROUTE",
            "forward_validation_eligible": False,
            "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
        }
        db.add(item)
        db.add(
            DailyBarRecord(
                symbol=item.symbol,
                trade_date=item.signal_date + timedelta(days=1),
                open=9.8,
                high=10.0,
                low=9.2,
                close=9.5,
                qfq_close=9.5,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
            )
        )
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=managed_return,
                maturity_status="MATURE",
                details_json={"managed_return": managed_return, "managed_exit_reason": "STOP_LOSS"},
            )
        )
    db.flush()

    context = service._historical_research_replay_first_day_context(start=start, end=start + timedelta(days=10))
    sector = context["SECTOR_ROUTE"]

    assert sector["status"] == "FIRST_DAY_LOSS_HISTORICAL_WEAKNESS"
    assert sector["first_day_loss"]["sample_count"] == 5
    assert sector["first_day_loss"]["managed_win_rate"] == pytest.approx(0.0)
    assert sector["first_day_loss"]["managed_average_return"] == pytest.approx(-3.0)
    assert sector["first_day_loss_exit_experiment"]["first_day_exit_average_return"] == pytest.approx(-5.0)
    assert sector["first_day_loss_exit_experiment"]["average_return_delta_vs_managed_loss"] == pytest.approx(-2.0)
    assert sector["first_day_loss_exit_experiment"]["gate"] == "DO_NOT_ADOPT_EXIT_RULE_YET"
    assert sector["first_day_loss_exit_experiment"]["recommended_action"] == "WAIT_FOR_LIVE_MATURITY_BEFORE_EXIT_RULE"
    assert sector["first_day_reclaim_wait_experiment"]["gate"] == "SAMPLE_THIN"
    assert sector["first_day_reclaim_wait_experiment"]["reclaim_sample_count"] == 0
    assert sector["first_day_reclaim_wait_experiment"]["forward_validation_eligible"] is False
    assert sector["recommended_action"] == "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS"


def test_daily_plan_rework_experiment_plan_structures_sector_warning():
    plan = DailyPlanService._research_combo_rework_experiment_plan(
        {
            "research_sleeve": "SECTOR_ROUTE",
            "historical_replay_context": {
                "status": "HISTORICAL_REPLAY_REWORK_WARNING",
                "managed_sample_count": 12,
                "managed_win_rate": 41.67,
                "managed_average_return": 3.12,
            },
            "monitoring_summary": {
                "historical_first_day_context": {
                    "status": "FIRST_DAY_LOSS_HISTORICAL_WEAKNESS",
                    "first_day_loss_exit_experiment": {
                        "gate": "DO_NOT_ADOPT_EXIT_RULE_YET",
                        "recommended_action": "WAIT_FOR_LIVE_MATURITY_BEFORE_EXIT_RULE",
                        "sample_count": 6,
                        "first_day_exit_average_return": -3.14,
                        "average_return_delta_vs_managed_loss": 0.66,
                    },
                    "first_day_reclaim_wait_experiment": {
                        "gate": "SAMPLE_THIN",
                        "recommended_action": "KEEP_OBSERVING_FIRST_DAY_PATH",
                        "sample_count": 6,
                        "reclaim_rate": 33.33,
                        "reclaim_managed_average_return": 4.79,
                        "failed_reclaim_managed_average_return": -8.09,
                    },
                }
            },
        }
    )

    assert plan["status"] == "REWORK_EXPERIMENT_READY_AFTER_MATURE"
    assert plan["primary_action"] == "PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL"
    assert plan["priority"] == "HIGH"
    assert [item["code"] for item in plan["tasks"]] == [
        "COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING",
        "TEST_FIRST_DAY_LOSS_EXIT_RULE",
        "TEST_REFERENCE_RECLAIM_WAIT_RULE",
        "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION",
    ]
    assert plan["tasks"][1]["gate"] == "DO_NOT_ADOPT_EXIT_RULE_YET"
    assert plan["tasks"][2]["reclaim_rate"] == 33.33
    assert plan["tasks"][3]["target_endpoint"] == "/api/strategy-research/combo-allocation-evidence"
    assert plan["safe_to_trade"] is False
    assert plan["forward_validation_eligible"] is False


def test_daily_plan_first_day_loss_exit_experiment_can_flag_candidate(db):
    service = DailyPlanService(db)
    start = date(2098, 4, 1)
    for index, managed_return in enumerate([-7.0, -6.0, -8.0, -9.0, -5.0]):
        item = thesis(
            f"research-combo-first-day-exit-candidate-{index}",
            f"00896{index}",
            strategy_key="SECTOR_ROUTE_RESEARCH",
        )
        item.signal_date = start + timedelta(days=index)
        item.origin = "DAILY_PLAN"
        item.status = "WAITING"
        item.features_json = {
            "recommendation_tier": "RESEARCH_TRIAL",
            "research_sleeve": "SECTOR_ROUTE",
            "forward_validation_eligible": False,
            "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
        }
        db.add_all(
            [
                item,
                DailyBarRecord(
                    symbol=item.symbol,
                    trade_date=item.signal_date + timedelta(days=1),
                    open=9.95,
                    high=10.0,
                    low=9.8,
                    close=9.9,
                    qfq_close=9.9,
                    volume=1_000_000,
                    source="TEST",
                    quality_status="VALID",
                ),
                RecommendationOutcomeRecord(
                    thesis_id=item.thesis_id,
                    return_20d=managed_return,
                    maturity_status="MATURE",
                    details_json={"managed_return": managed_return, "managed_exit_reason": "STOP_LOSS"},
                ),
            ]
        )
    db.flush()

    context = service._historical_research_replay_first_day_context(start=start, end=start + timedelta(days=10))
    experiment = context["SECTOR_ROUTE"]["first_day_loss_exit_experiment"]

    assert experiment["gate"] == "EXIT_EXPERIMENT_CANDIDATE"
    assert experiment["recommended_action"] == "TEST_FIRST_DAY_LOSS_EXIT_RULE_AFTER_LIVE_MATURITY"
    assert experiment["first_day_exit_average_return"] == pytest.approx(-1.0)
    assert experiment["managed_loss_average_return"] == pytest.approx(-7.0)
    assert experiment["average_return_delta_vs_managed_loss"] == pytest.approx(6.0)
    assert experiment["forward_validation_eligible"] is False


def test_daily_plan_first_day_reclaim_wait_experiment_can_flag_candidate(db):
    service = DailyPlanService(db)
    start = date(2098, 4, 1)
    for index, managed_return in enumerate([5.0, 4.0, 6.0, 7.0, 3.5]):
        item = thesis(
            f"research-combo-first-day-reclaim-candidate-{index}",
            f"00895{index}",
            strategy_key="SECTOR_ROUTE_RESEARCH",
        )
        item.signal_date = start + timedelta(days=index * 5)
        item.origin = "DAILY_PLAN"
        item.status = "WAITING"
        item.features_json = {
            "recommendation_tier": "RESEARCH_TRIAL",
            "research_sleeve": "SECTOR_ROUTE",
            "forward_validation_eligible": False,
            "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
        }
        db.add(item)
        db.add_all(
            [
                DailyBarRecord(
                    symbol=item.symbol,
                    trade_date=item.signal_date + timedelta(days=1),
                    open=9.7,
                    high=9.9,
                    low=9.5,
                    close=9.7,
                    qfq_close=9.7,
                    volume=1_000_000,
                    source="TEST",
                    quality_status="VALID",
                ),
                DailyBarRecord(
                    symbol=item.symbol,
                    trade_date=item.signal_date + timedelta(days=2),
                    open=9.9,
                    high=10.3,
                    low=9.8,
                    close=10.1,
                    qfq_close=10.1,
                    volume=1_000_000,
                    source="TEST",
                    quality_status="VALID",
                ),
                RecommendationOutcomeRecord(
                    thesis_id=item.thesis_id,
                    return_20d=managed_return,
                    maturity_status="MATURE",
                    details_json={"managed_return": managed_return, "managed_exit_reason": "TIME_EXIT"},
                ),
            ]
        )
    db.flush()

    context = service._historical_research_replay_first_day_context(start=start, end=start + timedelta(days=30))
    experiment = context["SECTOR_ROUTE"]["first_day_reclaim_wait_experiment"]

    assert experiment["gate"] == "ENTRY_RECLAIM_EXPERIMENT_CANDIDATE"
    assert experiment["recommended_action"] == "TEST_ENTRY_RECLAIM_TRIGGER_AFTER_LIVE_MATURITY"
    assert experiment["sample_count"] == 5
    assert experiment["reclaim_sample_count"] == 5
    assert experiment["reclaim_rate"] == pytest.approx(100.0)
    assert experiment["reclaim_managed_win_rate"] == pytest.approx(100.0)
    assert experiment["reclaim_managed_average_return"] == pytest.approx(5.1)
    assert experiment["average_reclaim_day"] == pytest.approx(2.0)
    assert experiment["forward_validation_eligible"] is False


def test_daily_plan_iteration_queue_prioritizes_first_day_historical_weakness(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 4, 15)
    monkeypatch.setattr("app.services.daily_plan_service.beijing_today", lambda: date(2098, 4, 16))
    run = DailyPlanRunRecord(
        run_id="research-combo-iteration-queue-run",
        trade_date=signal_date,
        status="COMPLETED",
        completed_steps_json=["STRATEGY_SCAN"],
        summary_json={"signal_date": signal_date.isoformat(), "scan": {"selected": 2}},
    )
    sector = thesis("research-combo-queue-sector", "009961", sector="磁性材料")
    sector.signal_date = signal_date
    sector.origin = "DAILY_PLAN"
    sector.strategy_key = "SECTOR_ROUTE_RESEARCH"
    sector.strategy_family = "SECTOR_ROUTE_RESEARCH"
    sector.status = "WAITING"
    sector.max_holding_days = 10
    sector.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "SECTOR_ROUTE",
        "forward_validation_eligible": False,
        "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
    }
    defensive = thesis("research-combo-queue-defensive", "009962", sector="空运")
    defensive.signal_date = signal_date
    defensive.origin = "DAILY_PLAN"
    defensive.strategy_key = "DEFENSIVE_REPLACEMENT"
    defensive.strategy_family = "DEFENSIVE_REPLACEMENT"
    defensive.status = "WAITING"
    defensive.max_holding_days = 15
    defensive.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "DEFENSIVE_REPLACEMENT",
        "forward_validation_eligible": False,
        "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
    }
    db.add_all([run, sector, defensive])
    db.add_all(
        [
            DailyBarRecord(
                symbol="009961",
                trade_date=date(2098, 4, 16),
                open=10,
                high=10,
                low=9.55,
                close=9.6,
                qfq_close=9.6,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
            ),
            DailyBarRecord(
                symbol="009962",
                trade_date=date(2098, 4, 16),
                open=10,
                high=10,
                low=9.7,
                close=9.85,
                qfq_close=9.85,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
            ),
        ]
    )
    for index, managed_return in enumerate([-3.0, -2.0, -4.0, -1.0, -5.0]):
        historical = thesis(
            f"research-combo-queue-historical-sector-{index}",
            f"00898{index}",
            strategy_key="SECTOR_ROUTE_RESEARCH",
        )
        historical.signal_date = signal_date - timedelta(days=10 - index)
        historical.origin = "DAILY_PLAN"
        historical.status = "WAITING"
        historical.features_json = {
            "recommendation_tier": "RESEARCH_TRIAL",
            "research_sleeve": "SECTOR_ROUTE",
            "forward_validation_eligible": False,
            "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
        }
        db.add_all(
            [
                historical,
                DailyBarRecord(
                    symbol=historical.symbol,
                    trade_date=historical.signal_date + timedelta(days=1),
                    open=10,
                    high=10,
                    low=9.4,
                    close=9.5,
                    qfq_close=9.5,
                    volume=1_000_000,
                    source="TEST",
                    quality_status="VALID",
                ),
                RecommendationOutcomeRecord(
                    thesis_id=historical.thesis_id,
                    return_20d=managed_return,
                    maturity_status="MATURE",
                    details_json={"managed_return": managed_return, "managed_exit_reason": "STOP_LOSS"},
                ),
            ]
        )
    db.flush()

    summary = service.get(signal_date)["research_combo_summary"]
    queue = summary["iteration_queue"]

    assert queue[0]["research_sleeve"] == "SECTOR_ROUTE"
    assert queue[0]["recommended_action"] == "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS"
    assert "FIRST_DAY_LOSS_HISTORICAL_WEAKNESS" in queue[0]["reason_codes"]
    assert queue[0]["research_priority"] == "HIGH"
    assert queue[0]["rework_experiment_plan"]["status"] == "REWORK_EXPERIMENT_READY_AFTER_MATURE"
    assert queue[0]["rework_experiment_plan"]["tasks"][1]["code"] == "TEST_FIRST_DAY_LOSS_EXIT_RULE"
    assert queue[0]["forward_validation_eligible"] is False
    assert summary["next_iteration_action"] == "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS"
    assert summary["status"] == "ITERATION_REVIEW_REQUIRED"
    assert summary["readiness"] == "RUNNING_RESEARCH_TRIAL"
    assert summary["recommended_action"] == "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS"
    assert summary["priority_sleeve"] == "SECTOR_ROUTE"
    assert "FIRST_DAY_LOSS_HISTORICAL_WEAKNESS" in summary["reason_codes"]
    assert summary["portfolio_status"]["status"] == "ITERATION_REVIEW_REQUIRED"
    assert summary["portfolio_status"]["readiness"] == "RUNNING_RESEARCH_TRIAL"
    assert summary["portfolio_status"]["recommended_action"] == "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS"
    assert summary["portfolio_status"]["priority_sleeve"] == "SECTOR_ROUTE"
    assert "FIRST_DAY_LOSS_HISTORICAL_WEAKNESS" in summary["portfolio_status"]["reason_codes"]
    assert summary["portfolio_status"]["forward_validation_eligible"] is False
    progress = summary["forward_progress"]
    assert progress["status"] == "FORWARD_SAMPLE_INSUFFICIENT"
    assert progress["mature"] == 0
    assert progress["pending"] == 2
    assert progress["minimum_required_mature_samples"] == 10
    assert progress["mature_sample_gap_minimum"] == 10
    assert progress["target_required_mature_samples"] == 40
    assert progress["mature_sample_gap_target"] == 40
    assert progress["minimum_progress_ratio"] == pytest.approx(0.0)
    assert progress["forward_validation_eligible"] is False
    sample_plan = summary["sample_acquisition_plan"]
    assert sample_plan["status"] == "NEED_MORE_TRIAL_SLOTS"
    assert sample_plan["primary_action"] == "RUN_DAILY_PLAN_TO_EXPAND_TRIALS"
    assert sample_plan["can_run_now"] is True
    assert sample_plan["blocked_reason"] is None
    assert sample_plan["mature_samples"] == 0
    assert sample_plan["pending_samples"] == 2
    assert sample_plan["minimum_required_mature_samples"] == 10
    assert sample_plan["mature_sample_gap_minimum"] == 10
    sector_target = next(item for item in sample_plan["sleeve_targets"] if item["research_sleeve"] == "SECTOR_ROUTE")
    assert sector_target["acquisition_action"] == "WAIT_FOR_PENDING_TRIAL_MATURITY"
    assert sample_plan["forward_validation_eligible"] is False
    backlog = summary["iteration_backlog"]
    assert backlog[0]["research_sleeve"] == "SECTOR_ROUTE"
    assert backlog[0]["next_step"] == "WAIT_FOR_LIVE_MATURITY_THEN_TEST_ENTRY_WAIT"
    assert "入场触发" in backlog[0]["hypothesis"]
    assert "managed win rate" in backlog[0]["target_metric"]
    assert backlog[0]["execution_gate"]["can_execute_now"] is False
    assert backlog[0]["execution_gate"]["blocked_reason"] == "TRIAL_NOT_MATURE_YET"
    assert backlog[0]["evidence_snapshot"]["early_warning"] == "ALL_FLOATING_LOSS"
    assert backlog[0]["evidence_snapshot"]["reference_reclaim_status"] == "ALL_REFERENCE_RECLAIM_PENDING"
    assert backlog[0]["evidence_snapshot"]["total"] == 1
    assert backlog[0]["evidence_snapshot"]["mature"] == 0
    assert backlog[0]["evidence_snapshot"]["pending"] == 1
    assert backlog[0]["evidence_snapshot"]["mature_sample_gap_minimum"] == 5
    assert backlog[0]["evidence_snapshot"]["mature_sample_gap_target"] == 20
    assert backlog[0]["forward_validation_eligible"] is False


def test_daily_plan_iteration_backlog_marks_due_review_executable():
    backlog = DailyPlanService._research_combo_iteration_backlog(
        [
            {
                "research_sleeve": "SECTOR_ROUTE",
                "recommended_action": "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS",
                "research_priority": "HIGH",
                "priority_score": 100,
                "next_review_date": "2098-03-18",
                "reason_codes": ["REVIEW_DUE"],
                "early_warning": "NORMAL_OBSERVATION",
            }
        ],
        {"next_review_date": "2098-03-18"},
        target_slots=4,
        stock_slots=4,
        cash_reserve_slots=0,
    )

    assert backlog[0]["next_step"] == "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS"
    assert backlog[0]["execution_gate"]["status"] == "READY"
    assert backlog[0]["execution_gate"]["can_execute_now"] is True
    assert backlog[0]["execution_gate"]["target_method"] == "POST"
    assert backlog[0]["execution_gate"]["target_endpoint"] == "/api/reviews/mature"
    assert backlog[0]["execution_gate"]["blocked_reason"] is None
    assert backlog[0]["forward_validation_eligible"] is False


def test_daily_plan_mature_preview_marks_due_batch_ready():
    preview = DailyPlanService._research_combo_mature_preview(
        {
            "status": "REVIEW_DUE",
            "next_review_date": "2098-03-18",
            "days_to_next_review": 0,
            "pending_count": 3,
            "due_symbols": [
                {
                    "symbol": "009961",
                    "name": "样本A",
                    "thesis_id": "thesis-a",
                    "research_sleeve": "SECTOR_ROUTE",
                    "review_available_date": "2098-03-18",
                    "latest_symbol_date": "2098-03-18",
                    "observation_count": 10,
                },
                {
                    "symbol": "009962",
                    "name": "样本B",
                    "thesis_id": "thesis-b",
                    "research_sleeve": "SECTOR_ROUTE",
                    "review_available_date": "2098-03-18",
                    "latest_symbol_date": "2098-03-18",
                    "observation_count": 10,
                },
            ],
            "next_symbols": [],
        },
        {
            "mature": 1,
            "pending": 3,
            "minimum_required_mature_samples": 10,
            "target_required_mature_samples": 40,
            "mature_sample_gap_minimum": 9,
            "mature_sample_gap_target": 39,
        },
        today=date(2098, 3, 18),
    )

    assert preview["status"] == "MATURE_REVIEW_READY"
    assert preview["primary_action"] == "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS"
    assert preview["can_run_now"] is True
    assert preview["target_endpoint"] == "/api/reviews/mature"
    assert preview["blocked_reason"] is None
    assert preview["preview_count"] == 2
    assert preview["projected_mature_after_review"] == 3
    assert preview["projected_pending_after_review"] == 1
    assert preview["projected_mature_sample_gap_minimum"] == 7
    assert preview["projected_minimum_progress_ratio"] == pytest.approx(0.3)
    assert preview["sleeve_counts"] == {"SECTOR_ROUTE": 2}
    assert preview["data_readiness"]["status"] == "REVIEW_DATA_READY"
    assert preview["data_readiness"]["ready_count"] == 2
    assert preview["data_readiness"]["items"][0]["readiness_status"] == "REVIEW_DATA_READY"
    assert preview["execution_plan"]["status"] == "READY_TO_RUN_MATURE"
    assert preview["execution_plan"]["primary_action"] == "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS"
    assert preview["execution_plan"]["can_execute_now"] is True
    assert preview["execution_plan"]["target_endpoint"] == "/api/reviews/mature"
    assert preview["execution_plan"]["request"] == {
        "method": "POST",
        "endpoint": "/api/reviews/mature",
        "params": {"through_date": "2098-03-18", "backfill_missing": False},
        "body": None,
        "expected_symbols": ["009961", "009962"],
        "expected_thesis_ids": ["thesis-a", "thesis-b"],
        "safe_to_trade": False,
        "forward_validation_eligible": False,
    }
    assert preview["execution_plan"]["post_run_checks"][0]["code"] == "MATURE_OUTCOME_CREATED"
    assert preview["execution_plan"]["post_run_checks"][0]["expected_mature_delta"] == 2
    assert preview["execution_plan"]["post_run_checks"][1]["expected_mature_after_success"] == 3
    assert preview["execution_plan"]["post_run_checks"][2]["expected_source"] == "DAILY_PLAN_RESEARCH_TRIAL"
    assert preview["execution_plan"]["safe_to_trade"] is False
    decision_plan = preview["post_mature_decision_plan"]
    assert decision_plan["status"] == "POST_MATURE_COMPARE_READY"
    assert decision_plan["primary_action"] == "RUN_MATURE_AND_COMPARE_OUTCOME"
    assert decision_plan["can_compare_now"] is True
    assert decision_plan["projected_mature_after_review"] == 3
    assert decision_plan["projected_pending_after_review"] == 1
    assert decision_plan["sleeve_rules"][0]["research_sleeve"] == "SECTOR_ROUTE"
    assert decision_plan["sleeve_rules"][0]["incoming_samples"] == 2
    assert decision_plan["sleeve_rules"][0]["fail_action"] == "REWORK_EXIT_OR_REPLACE_SLEEVE"
    assert "managed_return" in decision_plan["required_outcome_fields"]
    assert decision_plan["forward_validation_eligible"] is False
    assert preview["forward_validation_eligible"] is False


def test_daily_plan_mature_preview_prefers_backfill_when_due_bars_missing():
    preview = DailyPlanService._research_combo_mature_preview(
        {
            "status": "REVIEW_DUE",
            "next_review_date": "2098-03-18",
            "days_to_next_review": 0,
            "pending_count": 1,
            "due_symbols": [
                {
                    "symbol": "009961",
                    "name": "样本A",
                    "thesis_id": "thesis-a",
                    "research_sleeve": "SECTOR_ROUTE",
                    "review_available_date": "2098-03-18",
                    "latest_symbol_date": "2098-03-15",
                    "observation_count": 7,
                },
            ],
            "next_symbols": [],
        },
        {
            "mature": 0,
            "pending": 1,
            "minimum_required_mature_samples": 10,
            "target_required_mature_samples": 40,
            "mature_sample_gap_minimum": 10,
            "mature_sample_gap_target": 40,
        },
        today=date(2098, 3, 18),
    )

    assert preview["status"] == "MATURE_REVIEW_READY"
    assert preview["data_readiness"]["status"] == "REVIEW_DAILY_BARS_MISSING"
    assert preview["data_readiness"]["missing_count"] == 1
    assert preview["data_readiness"]["items"][0]["readiness_status"] == "REVIEW_DAILY_BARS_MISSING"
    assert preview["execution_plan"]["status"] == "READY_TO_BACKFILL_REVIEW_BARS"
    assert preview["execution_plan"]["primary_action"] == "BACKFILL_TRIAL_MONITORING_BARS"
    assert preview["execution_plan"]["can_execute_now"] is True
    assert preview["execution_plan"]["target_endpoint"] == "/api/daily-plan/trial-monitoring/backfill-bars"
    assert preview["execution_plan"]["request"] == {
        "method": "POST",
        "endpoint": "/api/daily-plan/trial-monitoring/backfill-bars",
        "params": {},
        "body": None,
        "expected_symbols": ["009961"],
        "expected_coverage_date": "2098-03-18",
        "safe_to_trade": False,
        "forward_validation_eligible": False,
    }
    assert preview["execution_plan"]["planned_request"]["endpoint"] == "/api/reviews/mature"
    assert preview["execution_plan"]["planned_request"]["params"]["through_date"] == "2098-03-18"
    assert preview["execution_plan"]["post_run_checks"][0]["code"] == "REVIEW_DAILY_BARS_READY"
    assert preview["execution_plan"]["post_run_checks"][1]["expected_next_status"] == "READY_TO_RUN_MATURE"
    assert preview["execution_plan"]["safe_to_trade"] is False
    assert preview["forward_validation_eligible"] is False


def test_daily_plan_strategy_combo_summary_exposes_sleeve_readiness(db):
    service = DailyPlanService(db)
    gates = {
        "TREND_PULLBACK": {
            "strategy_status": "ACTIVE",
            "shadow_gate": "PASSED",
            "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
            "capital_gate_status": "PASSED",
            "recent_capital_gate_status": "PASSED",
        },
        "WEAK_SUPPORT_RECLAIM": {
            "strategy_status": "ACTIVE",
            "shadow_gate": "PASSED",
            "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
            "capital_gate_status": "PASSED",
            "recent_capital_gate_status": "PASSED",
        },
        "REPAIR_STRONG_LOWVOL_RECLAIM": {
            "strategy_status": "SHADOW",
            "shadow_gate": "HISTORICAL_REPLAY_REQUIRED",
            "trial_candidates": [{"candidate_key": "REPAIR_STRONG_LOWVOL_RECLAIM", "evidence_role": "FORWARD_TRIAL"}],
        },
    }

    combo = service._strategy_combo_summary(
        {"route_regime": "REPAIR", "breadth_60": 0.50},
        gates,
        {"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        set(),
        {"REPAIR_STRONG_LOWVOL_RECLAIM"},
    )

    by_role = {item["role"]: item for item in combo["sleeves"]}
    assert combo["current_route"] == "REPAIR"
    assert "WEAK_REPAIR" in combo["current_route_roles"]
    assert by_role["WEAK_REPAIR"]["status"] == "TRIAL_ROUTE_READY"
    assert by_role["WEAK_REPAIR"]["route_supported"] is True
    assert "REPAIR_STRONG_LOWVOL_RECLAIM" in {
        strategy["key"]
        for strategy in by_role["WEAK_REPAIR"]["strategies"]
        if strategy["trial_candidate"]
    }
    assert by_role["TREND"]["status"] == "PRODUCTION_OFF_ROUTE"
    assert by_role["RANGE_LOWVOL"]["status"] == "MISSING_SLEEVE"
    assert by_role["SECTOR_ROTATION"]["status"] == "MISSING_SLEEVE"
    assert set(combo["missing_roles"]) >= {"RANGE_LOWVOL", "SECTOR_ROTATION"}
    assert by_role["RANGE_LOWVOL"]["research_queue"][0]["candidate_key"] == "EXPANSION_CYCLICAL_RPS80_LOWVOL_PULLBACK"
    assert by_role["RANGE_LOWVOL"]["research_queue"][0]["status"] == "COVERAGE_REWORK_REQUIRED"
    assert by_role["RANGE_LOWVOL"]["research_queue"][0]["evidence_role"] == "PRIMARY_NARROW_CANDIDATE"
    assert by_role["RANGE_LOWVOL"]["research_queue"][0]["selected_managed_win_rate"] == 83.33
    assert by_role["RANGE_LOWVOL"]["research_queue"][0]["positive_context"]["sector_group"] == "周期资源"
    assert (
        by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["adjacent_band_candidate"]["candidate_key"]
        == "EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK"
    )
    assert (
        by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["adjacent_band_candidate"]["status"]
        == "CAPITAL_REWORK_REQUIRED"
    )
    assert (
        by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["adjacent_band_candidate"][
            "rank_guard_status"
        ]
        == "RANK_GUARD_VALIDATED"
    )
    assert (
        by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["adjacent_band_candidate"][
            "same_symbol_rollover_events"
        ]
        == 5
    )
    adjacent = by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["adjacent_band_candidate"]
    assert adjacent["sample_count"] == 24
    assert adjacent["best_capital_rank_mode"] == "candidate_lowvol_mid_guard"
    assert adjacent["best_capital_execution_mode"] == "hold_until_exit"
    assert adjacent["same_symbol_rollover_policy_evidence"]["status"] == "ROLLOVER_RULE_KEEP_ONLY"
    assert adjacent["same_symbol_rollover_policy_evidence"]["decision_counts"]["IGNORE_WEAK_DUPLICATE"] == 6
    assert adjacent["same_symbol_rollover_policy_evidence"]["roll_candidate_count"] == 0
    assert adjacent["same_symbol_rollover_policy_evidence"]["avoided_harmful_count"] == 3
    assert adjacent["replacement_execution_evidence"]["executed_replacement_events"] == 0
    assert (
        adjacent["replacement_execution_evidence"]["prior_120_guard_local_improvement"]["best_execution_mode"]
        == "replace_early_volume_rank_advantage"
    )
    assert adjacent["offset_counter_evidence"]["managed_win_rate"] == 28.57
    assert adjacent["rank_variant_evidence"]["all_static_rank_modes_selected_same_metrics"] is True
    assert "PERIOD_STABILITY_FAILED" in by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["blockers"]
    assert "CANDIDATE_REWORK_REQUIRED" in by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["blockers"]
    assert (
        "REPLACEMENT_EXECUTION_RULE_PENDING"
        not in by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["blockers"]
    )
    assert (
        "CAPITAL_RANK_REWORK_PENDING"
        not in by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["blockers"]
    )
    assert (
        "SAME_SYMBOL_ROLLOVER_RULE_PENDING"
        not in by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["blockers"]
    )
    sector_candidate = by_role["SECTOR_ROTATION"]["research_queue"][0]
    assert sector_candidate["candidate_key"] == "EXPANSION_ELECTRICAL_CORE_PULLBACK"
    assert sector_candidate["evidence_role"] == "SECTOR_ROUTE_PAPER_OBSERVATION"
    assert sector_candidate["status"] == "FILTERED_PAPER_PATH_EXPANDED_CAPACITY_PENDING"
    assert sector_candidate["sample_count"] == 31
    assert sector_candidate["next_action"] == "TEST_FILTERED_SECTOR_ROUTE_CAPACITY_SENSITIVITY_AND_REPLACEMENT_RULE"
    assert sector_candidate["counter_evidence"]["sector_route_paper_observation"]["sample_count"] == 24
    assert sector_candidate["counter_evidence"]["sector_route_paper_observation"]["managed_win_rate"] == 41.67
    assert sector_candidate["counter_evidence"]["sector_route_paper_observation"]["average_return_20d"] == 8.19
    assert (
        sector_candidate["counter_evidence"]["sector_route_paper_observation"]["route_segments"]["WEAK"][
            "average_return_20d"
        ]
        == 14.37
    )
    assert (
        sector_candidate["counter_evidence"]["sector_route_paper_observation"]["rank_mode_segments"][
            "cyclical_medical_manufacturing_priority"
        ]["managed_win_rate"]
        == 66.67
    )
    assert (
        sector_candidate["counter_evidence"]["sector_route_paper_observation"]["forward_validation_eligible"]
        is False
    )
    exit_diagnostic = sector_candidate["counter_evidence"]["sector_route_exit_diagnostic"]
    assert exit_diagnostic["best_variant"] == "observe_20d_time_exit"
    assert exit_diagnostic["weak_route"]["current_fixed_stop_take"]["win_rate"] == 43.75
    assert exit_diagnostic["weak_route"]["observe_20d_time_exit"]["win_rate"] == 56.25
    assert exit_diagnostic["weak_route"]["observe_20d_time_exit"]["average_return"] == 14.14
    assert exit_diagnostic["weak_route"]["observe_20d_time_exit"]["worst_mae_pct"] == -31.91
    assert exit_diagnostic["weak_route"]["observe_cat_stop_15_time_exit"]["average_return"] == 11.79
    assert exit_diagnostic["weak_route"]["observe_cat_stop_15_time_exit"]["average_holding_days"] == 16.75
    assert exit_diagnostic["weak_route"]["observe_cat_stop_15_time_exit"]["capacity_status"] == "CAPACITY_EXCEEDED"
    assert exit_diagnostic["weak_route"]["observe_cat_stop_15_time_exit"]["max_concurrent_positions"] == 9
    assert exit_diagnostic["weak_route"]["observe_cat_stop_15_time_exit"]["exit_breakdown"]["STOP_LOSS"] == 5
    assert exit_diagnostic["all_routes"]["observe_20d_time_exit"]["average_return"] == 7.97
    assert exit_diagnostic["all_routes"]["observe_cat_stop_15_time_exit"]["worst_mae_pct"] == -19.44
    assert exit_diagnostic["portfolio_occupancy"]["weak_observe_cat_stop_15_status"] == "CAPACITY_EXCEEDED"
    capacity_selector = exit_diagnostic["capacity_selector"]
    assert (
        capacity_selector["weak_observe_cat_stop_15_time_exit"]["selected_capacity_status"]
        == "CAPACITY_FULL_AT_PEAK"
    )
    assert capacity_selector["weak_observe_cat_stop_15_time_exit"]["selected_sample_count"] == 6
    assert capacity_selector["weak_observe_cat_stop_15_time_exit"]["skipped_reasons"]["CAPACITY_FULL"] == 10
    assert capacity_selector["weak_observe_cat_stop_15_time_exit"]["selected_win_rate"] == 33.33
    assert capacity_selector["weak_observe_cat_stop_15_time_exit"]["selected_average_return"] == 6.19
    assert capacity_selector["all_routes_observe_cat_stop_15_time_exit"]["selected_sample_count"] == 9
    assert capacity_selector["all_routes_observe_cat_stop_15_time_exit"]["selected_win_rate"] == 33.33
    selector_variants = exit_diagnostic["selector_variants"]
    assert selector_variants["preferred_variant"] == "sector_groups_cyclical_advanced + observe_cat_stop_15_time_exit"
    assert selector_variants["weak_cyclical_advanced_cat_stop_15"]["selected_sample_count"] == 5
    assert selector_variants["weak_cyclical_advanced_cat_stop_15"]["selected_win_rate"] == 60.0
    assert selector_variants["weak_cyclical_advanced_cat_stop_15"]["selected_average_return"] == 12.51
    assert selector_variants["weak_cyclical_advanced_cat_stop_15"]["selected_capacity_exceeded_days"] == 0
    assert selector_variants["all_routes_cyclical_advanced_cat_stop_15"]["selected_sample_count"] == 8
    assert selector_variants["all_routes_cyclical_advanced_cat_stop_15"]["selected_win_rate"] == 62.5
    filtered_path = selector_variants["filtered_paper_path"]
    assert filtered_path["matured_sample_count"] == 31
    assert filtered_path["signal_date_count"] == 16
    assert filtered_path["diagnostic_decision"]["status"] == "FILTERED_PAPER_PATH_EXPAND_SAMPLE"
    assert "CAPACITY_SAMPLE_PENDING" in filtered_path["diagnostic_decision"]["blockers"]
    assert "FULL_PATH_CAPACITY_EXCEEDED" in filtered_path["diagnostic_decision"]["blockers"]
    assert "FILTERED_SAMPLE_EXPANSION_PENDING" not in filtered_path["diagnostic_decision"]["blockers"]
    assert "SIGNAL_DATE_DIVERSITY_PENDING" not in filtered_path["diagnostic_decision"]["blockers"]
    assert filtered_path["full_path_metrics"]["win_rate"] == 61.29
    assert filtered_path["full_path_metrics"]["capacity_status"] == "CAPACITY_EXCEEDED"
    assert filtered_path["capacity_selected_metrics"]["selected_sample_count"] == 7
    assert filtered_path["capacity_selected_metrics"]["selected_win_rate"] == 85.71
    assert filtered_path["capacity_selected_metrics"]["selected_capacity_exceeded_days"] == 0
    assert filtered_path["capacity_exit_variants"]["cat_stop_15_time_exit_10d"]["selected_sample_count"] == 10
    assert filtered_path["capacity_exit_variants"]["cat_stop_15_time_exit_10d"]["selected_average_return"] == 12.04
    assert filtered_path["capacity_exit_variants"]["profit_protect_trailing_8"]["selected_sample_count"] == 15
    assert filtered_path["capacity_exit_variants"]["profit_protect_trailing_8"]["selected_average_return"] == -0.06
    assert filtered_path["capacity_exit_variants"]["profit_protect_trailing_8"]["rejection_reason"] is not None
    assert filtered_path["replay_filter"]["forward_validation_eligible"] is False
    assert (
        selector_variants["small_sample_positive_controls"]["weak_sector_visible_score_cat_stop_15"][
            "sample_warning"
        ]
        is not None
    )
    assert (
        exit_diagnostic["portfolio_occupancy"]["weak_group_capacity_notes"]["科技成长"]["max_concurrent_positions"]
        == 3
    )
    assert (
        exit_diagnostic["portfolio_occupancy"]["weak_group_capacity_notes"]["先进制造"]["capacity_status"]
        == "CAPACITY_FULL_AT_PEAK"
    )
    assert exit_diagnostic["forward_validation_eligible"] is False
    assert sector_candidate["counter_evidence"]["sector_routing_recent24"]["status"] == "SECTOR_ROUTING_ROUTE_CANDIDATE"
    assert (
        sector_candidate["counter_evidence"]["sector_routing_recent24"]["best_rank_mode"]
        == "cyclical_medical_manufacturing_priority"
    )
    assert sector_candidate["counter_evidence"]["sector_routing_recent24"]["selected_managed_win_rate"] == 60.42
    assert sector_candidate["counter_evidence"]["sector_routing_offset12"]["selected_managed_win_rate"] == 68.75
    assert sector_candidate["counter_evidence"]["electrical_recent_window"]["sample_count"] == 0
    assert (
        sector_candidate["counter_evidence"]["advanced_manufacturing_rs90_candidate"]["status"]
        == "REJECTED_BY_OFFSET_WINDOW"
    )
    assert (
        sector_candidate["counter_evidence"]["advanced_manufacturing_rs90_candidate"]["offset12_managed_win_rate"]
        == 21.43
    )
    assert (
        sector_candidate["counter_evidence"]["sector_group_momentum_lowvol_candidate"]["offset12_managed_average_return"]
        == -3.66
    )
    assert "SYMBOL_LEVEL_SECTOR_CANDIDATE_FAILED" in sector_candidate["counter_evidence"]["blockers"]
    assert "SECTOR_ROUTE_PAPER_QUALITY_FAILED" in sector_candidate["counter_evidence"]["blockers"]
    assert "FILTERED_SECTOR_ROUTE_CAPACITY_STABILITY_PENDING" in sector_candidate["counter_evidence"]["blockers"]
    assert "FILTERED_SECTOR_ROUTE_REPLACEMENT_RULE_PENDING" in sector_candidate["counter_evidence"]["blockers"]
    assert "FILTERED_SECTOR_ROUTE_SAMPLE_EXPANSION_PENDING" not in sector_candidate["counter_evidence"]["blockers"]
    assert "WEAK_ROUTE_SELECTOR_VARIANT_SAMPLE_PENDING" not in sector_candidate["counter_evidence"]["blockers"]
    assert "SECTOR_ROUTE_FILTERED_PAPER_PATH_PENDING" not in sector_candidate["counter_evidence"]["blockers"]
    assert "WEAK_ROUTE_CAPACITY_SELECTOR_QUALITY_FAILED" not in sector_candidate["counter_evidence"]["blockers"]
    assert "SECTOR_ROUTE_RANK_MODE_REWORK_PENDING" not in sector_candidate["counter_evidence"]["blockers"]
    assert "WEAK_ROUTE_OBSERVATION_EXIT_VALIDATION_PENDING" not in sector_candidate["counter_evidence"]["blockers"]
    assert "WEAK_ROUTE_EXIT_PATH_REWORK_PENDING" not in sector_candidate["counter_evidence"]["blockers"]
    assert "SECTOR_ROUTE_GROUP_FILTER_PENDING" not in sector_candidate["counter_evidence"]["blockers"]
    assert "SECTOR_CANDIDATE_REWORK_REQUIRED" not in sector_candidate["counter_evidence"]["blockers"]
