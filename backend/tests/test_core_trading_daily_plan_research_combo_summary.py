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
    assert summary["target_slots"] == 2
    assert summary["stock_slots"] == 2
    assert summary["cash_reserve_slots"] == 0
    assert summary["stock_sleeve_count"] == 2
    assert summary["sleeve_count"] == 2
    allocation = summary["regime_allocation"]
    assert allocation["status"] == "FILLED"
    assert allocation["recommended_action"] == "WAIT_FOR_TRIAL_MATURITY"
    assert allocation["target_slots"] == 2
    assert allocation["planned_stock_slots"] == 2
    assert allocation["actual_stock_slots"] == 2
    assert allocation["cash_reserve_slots"] == 0
    assert allocation["missing_stock_slots"] == 0
    assert allocation["planned_sleeve_limits"] == {"DEFENSIVE_REPLACEMENT": 1, "SECTOR_ROUTE": 1}
    assert allocation["actual_sleeve_counts"] == {"SECTOR_ROUTE": 1, "WEAK_REPAIR": 1}
    allocation_sleeves = {item["research_sleeve"]: item for item in allocation["sleeves"]}
    assert allocation_sleeves["DEFENSIVE_REPLACEMENT"]["status"] == "MISSING"
    assert allocation_sleeves["DEFENSIVE_REPLACEMENT"]["missing_slots"] == 1
    assert allocation_sleeves["SECTOR_ROUTE"]["status"] == "FILLED"
    assert allocation_sleeves["SECTOR_ROUTE"]["missing_slots"] == 0
    assert allocation_sleeves["WEAK_REPAIR"]["status"] == "OVERFILLED"
    assert allocation["forward_validation_eligible"] is False
    assert summary["status"] == "RESEARCH_COMBO_RUNNING"
    assert summary["readiness"] == "RUNNING_RESEARCH_TRIAL"
    assert summary["recommended_action"] == "WAIT_FOR_TRIAL_MATURITY"
    assert summary["reason_codes"] == ["WAIT_FOR_TRIAL_MATURITY"]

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
    assert "CASH_RESERVE" not in sleeves
    assert len(summary["slot_plan"]) == 2
    assert [item["research_sleeve"] for item in summary["slot_plan"]].count("CASH_RESERVE") == 0
    cash_slots = [item for item in summary["slot_plan"] if item["research_sleeve"] == "CASH_RESERVE"]
    assert cash_slots == []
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
    assert summary["portfolio_status"]["status"] == "RESEARCH_COMBO_RUNNING"
    assert summary["portfolio_status"]["readiness"] == "RUNNING_RESEARCH_TRIAL"
    assert summary["portfolio_status"]["recommended_action"] == "WAIT_FOR_TRIAL_MATURITY"
    assert summary["portfolio_status"]["stock_slots"] == 2
    assert summary["portfolio_status"]["cash_reserve_slots"] == 0
    assert summary["portfolio_status"]["slot_fill_ratio"] == pytest.approx(1.0)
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
    assert summary["target_slots"] == 2
    assert summary["stock_slots"] == 0
    assert summary["cash_reserve_slots"] == 2
    assert summary["stock_sleeve_count"] == 0
    assert summary["actionable"] == 0
    assert summary["missed"] == 0
    assert len(summary["slot_plan"]) == 2
    assert {item["research_sleeve"] for item in summary["slot_plan"]} == {"CASH_RESERVE"}
    assert {item["slot_type"] for item in summary["slot_plan"]} == {"CASH_RESERVE"}
    assert {item["safe_to_trade"] for item in summary["slot_plan"]} == {False}
    assert summary["review_schedule"]["status"] == "NO_PENDING_TRIALS"
    assert summary["portfolio_status"]["status"] == "CASH_RESERVE_ONLY"
    assert summary["portfolio_status"]["readiness"] == "NO_ACTIVE_STOCK_TRIAL"
    assert summary["portfolio_status"]["recommended_action"] == "CREATE_DAILY_PLAN_TRIAL_SAMPLES"
    assert summary["portfolio_status"]["stock_slots"] == 0
    assert summary["portfolio_status"]["cash_reserve_slots"] == 2
    assert summary["portfolio_status"]["slot_fill_ratio"] == 0
    assert summary["portfolio_status"]["forward_validation_eligible"] is False


def test_daily_plan_research_combo_summary_keeps_crash_as_diagnostic_only(db):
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

    assert summary["status"] == "CASH_RESERVE_ONLY"
    assert summary["readiness"] == "NO_ACTIVE_STOCK_TRIAL"
    assert summary["recommended_action"] == "CREATE_DAILY_PLAN_TRIAL_SAMPLES"
    assert summary["reason_codes"] == ["NO_STOCK_TRIALS"]
    assert summary["priority_sleeve"] is None
    assert summary["regime_allocation"]["status"] == "PARTIAL"
    assert summary["regime_allocation"]["recommended_action"] == "BUILD_OR_WAIT_FOR_QUALIFIED_REPLACEMENT_SLEEVE"
    assert summary["regime_allocation"]["regime"] == "CRASH"
    assert summary["regime_allocation"]["cash_reserve_slots"] == 2
    assert summary["regime_allocation"]["reason_codes"] == ["CASH_RESERVE_SLOTS_OPEN"]
    assert summary["regime_allocation"]["forward_validation_eligible"] is False
    assert summary["stock_slots"] == 0
    assert summary["cash_reserve_slots"] == 2
    assert {item["research_sleeve"] for item in summary["slot_plan"]} == {"CASH_RESERVE"}
    assert {item["slot_type"] for item in summary["slot_plan"]} == {"CASH_RESERVE"}
    assert {item["safe_to_trade"] for item in summary["slot_plan"]} == {False}
    assert summary["portfolio_status"]["status"] == "CASH_RESERVE_ONLY"
    assert summary["forward_progress"]["status"] == "NO_ACTIVE_STOCK_TRIAL"
    assert summary["forward_progress"]["next_action"] == "CREATE_DAILY_PLAN_TRIAL_SAMPLES"
    assert summary["sample_acquisition_plan"]["status"] == "NEED_DAILY_PLAN_TRIALS"
    assert summary["sample_acquisition_plan"]["primary_action"] == "RUN_DAILY_PLAN_TO_CREATE_TRIALS"
    assert summary["sample_acquisition_plan"]["can_run_now"] is True
    assert summary["sample_acquisition_plan"]["blocked_reason"] is None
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
    assert sample_plan["status"] == "SAMPLE_ACCUMULATION_RUNNING"
    assert sample_plan["primary_action"] == "WAIT_FOR_PENDING_TRIAL_MATURITY"
    assert sample_plan["can_run_now"] is False
    assert sample_plan["blocked_reason"] == "TRIAL_NOT_MATURE_YET"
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
    assert by_role["WEAK_REPAIR"]["status"] == "FORMAL_COMPONENT_READY"
    assert by_role["WEAK_REPAIR"]["route_supported"] is True
    assert "REPAIR_STRONG_LOWVOL_RECLAIM" in {
        strategy["key"]
        for strategy in by_role["WEAK_REPAIR"]["strategies"]
        if strategy["trial_candidate"]
    }
    assert by_role["TREND"]["status"] == "FORMAL_COMPONENT_READY"
    assert by_role["RANGE_LOWVOL"]["status"] == "MISSING_SLEEVE"
    assert by_role["SECTOR_ROTATION"]["status"] == "MISSING_SLEEVE"
    assert set(combo["missing_roles"]) >= {"RANGE_LOWVOL", "SECTOR_ROTATION"}
