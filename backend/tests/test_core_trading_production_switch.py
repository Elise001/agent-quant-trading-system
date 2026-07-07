import json
from datetime import date, datetime
from typing import ClassVar

from fastapi.testclient import TestClient
from scripts.production_switch_acceptance_report import (
    build_report_from_preflight as build_acceptance_report_from_preflight,
)
from scripts.production_switch_completion_audit import (
    build_completion_audit_from_full_audit as build_production_switch_completion_audit_from_full_audit,
)
from scripts.production_switch_drill_audit import (
    build_audit_from_preflight as build_production_switch_drill_audit,
)
from scripts.production_switch_formal_forward_gap_probe import (
    build_probe as build_production_switch_formal_forward_gap_probe,
)
from scripts.production_switch_formal_forward_gap_probe import classify_daily_bar_availability
from scripts.production_switch_full_audit import (
    build_full_audit_from_preflight as build_production_switch_full_audit_from_preflight,
)
from scripts.production_switch_handoff_summary import (
    build_summary_from_full_audit as build_production_switch_handoff_summary_from_full_audit,
)
from scripts.production_switch_post_ready_retry import (
    build_post_ready_retry as build_production_switch_post_ready_retry,
)

from app.api.routes_core_trading import (
    _default_daily_plan_trade_date,
    _production_switch_acceptance_artifact,
    _production_switch_acceptance_report,
    get_daily_plan,
    production_switch_preflight,
)
from app.db.models import DailyPlanRunRecord
from app.db.session import get_db
from app.main import create_app
from app.services.daily_plan_service import DailyPlanService
from app.services.portfolio_service import PortfolioService
from app.services.research_workspace_service import ResearchWorkspaceService

CURRENT_CANDIDATE_KEY = "trend_ex_cyclical_combo_context_source_163_93_v1"


def test_only_new_business_routes_are_exposed():
    paths: set[str] = set()
    for route in create_app().routes:
        if hasattr(route, "path"):
            paths.add(route.path)
        original_router = getattr(route, "original_router", None)
        if original_router is not None:
            paths.update(item.path for item in original_router.routes if hasattr(item, "path"))
    assert "/api/daily-plan/run" in paths
    assert "/api/production-switch/preflight" in paths
    assert "/api/production-switch/drill" in paths
    assert "/api/production-switch/formal-forward-gap/refresh" in paths
    assert "/api/production-switch/cleanup/archive" in paths
    assert "/api/production-switch/acceptance/report" in paths
    assert "/api/production-switch/full-audit" in paths
    assert "/api/production-switch/handoff/summary" in paths
    assert "/api/production-switch/completion/audit" in paths
    assert "/api/deep-analysis/run" in paths
    assert "/api/deep-analyses" in paths
    assert "/api/market-overview" in paths
    assert "/api/market-search" in paths
    assert "/api/events/summary" in paths
    assert "/api/reviews/summary" in paths
    assert "/api/reviews/mature" in paths
    assert "/api/reviews/quality" in paths
    assert "/api/strategy-research" in paths
    assert "/api/strategy-research/workbench" in paths
    assert "/api/strategy-research/routes" in paths
    assert "/api/strategy-research/complementarity" in paths
    assert "/api/deep-analysis/{run_id}/ask" in paths
    assert "/api/daily-plan/trial-monitoring/backfill-bars" in paths
    assert "/api/daily-plan/quote-snapshots/refresh" in paths
    assert "/api/data-sources/quota" in paths
    assert "/api/data-coverage/summary" in paths
    assert "/api/data-coverage/backfill-recent/start" in paths
    assert "/api/data-coverage/universe/sync" not in paths
    assert "/api/trading-session/run" not in paths
    assert "/api/backtests" not in paths


def test_default_daily_plan_trade_date_uses_latest_completed_on_weekend(db, monkeypatch):
    db.add(
        DailyPlanRunRecord(
            run_id="weekend-latest-plan",
            trade_date=date(2098, 3, 7),
            status="COMPLETED",
            completed_steps_json=[],
            summary_json={"signal_date": "2098-03-06"},
        )
    )
    db.add(
        DailyPlanRunRecord(
            run_id="weekend-failed-plan",
            trade_date=date(2098, 3, 8),
            status="FAILED",
            completed_steps_json=[],
            summary_json={},
        )
    )
    db.commit()
    monkeypatch.setattr("app.api.routes_core_trading.beijing_today", lambda: date(2098, 3, 8))

    assert _default_daily_plan_trade_date(db) == date(2098, 3, 7)


def test_default_daily_plan_trade_date_keeps_today_on_weekday(db, monkeypatch):
    db.add(
        DailyPlanRunRecord(
            run_id="weekday-latest-plan",
            trade_date=date(2098, 3, 7),
            status="COMPLETED",
            completed_steps_json=[],
            summary_json={"signal_date": "2098-03-06"},
        )
    )
    db.commit()
    monkeypatch.setattr("app.api.routes_core_trading.beijing_today", lambda: date(2098, 3, 10))

    assert _default_daily_plan_trade_date(db) == date(2098, 3, 10)


def test_get_daily_plan_uses_default_trade_date_on_weekend(db, monkeypatch):
    calls = []
    db.add(
        DailyPlanRunRecord(
            run_id="weekend-readable-plan",
            trade_date=date(2098, 3, 7),
            status="COMPLETED",
            completed_steps_json=[],
            summary_json={"signal_date": "2098-03-06"},
        )
    )
    db.commit()
    monkeypatch.setattr("app.api.routes_core_trading.beijing_today", lambda: date(2098, 3, 8))
    monkeypatch.setattr(
        DailyPlanService,
        "get",
        lambda self, trade_date=None: calls.append(trade_date)
        or {"trade_date": trade_date, "research_combo_summary": {}},
    )

    payload = get_daily_plan(fast=False, db=db)

    assert payload["trade_date"] == date(2098, 3, 7)
    assert (
        payload["current_research_combo_candidate"]["candidate_key"]
        == CURRENT_CANDIDATE_KEY
    )
    assert (
        payload["research_combo_summary"]["current_research_combo_candidate"]["candidate_key"]
        == CURRENT_CANDIDATE_KEY
    )
    assert (
        payload["current_research_combo_candidate"]["superseded_candidate"]["candidate_key"]
        == "trend_ex_cyclical_combo_remove_one_156_89_v1"
    )
    assert payload["current_research_combo_candidate"]["status"] == "PRODUCTION_CANDIDATE_GATED"
    assert payload["current_research_combo_candidate"]["operating_mode"] == "PRODUCTION_CANDIDATE_GATED"
    assert payload["current_research_combo_candidate"]["production_ready"] is False
    assert payload["current_research_combo_candidate"]["production_promotion_gate"]["can_trade"] is False
    assert payload["current_research_combo_candidate"]["safe_to_trade"] is False
    assert "production_switch_preflight" not in payload
    assert "production_switch_preflight" not in payload["research_combo_summary"]
    assert calls == [date(2098, 3, 7)]


def test_production_switch_preflight_blocks_formal_switch_but_keeps_cleanup_auditable(db, monkeypatch):
    monkeypatch.setattr(
        DailyPlanService,
        "get",
        lambda self, trade_date=None: {
            "trade_date": trade_date,
            "recommendations": [
                {
                    "symbol": "009901",
                    "real_trade_gate": {
                        "can_confirm_buy": False,
                        "reason_code": "RESEARCH_TRIAL_BLOCKED",
                        "reason": "研究级候选不能确认买入",
                    },
                }
            ],
            "research_combo_summary": {},
        },
    )

    payload = production_switch_preflight(trade_date=date(2098, 3, 7), db=db)

    assert payload["status"] == "BLOCKED_FORMAL_PRODUCTION_SWITCH"
    assert payload["requested_mode"] == "PRODUCTION_REAL_TRADING"
    assert payload["effective_mode"] == "PRODUCTION_CANDIDATE_GATED"
    assert payload["production_candidate_ready"] is True
    assert payload["production_ready"] is False
    assert payload["formal_trading_enabled"] is False
    assert payload["can_create_position"] is False
    assert payload["can_place_order"] is False
    assert payload["primary_candidate"]["candidate_key"] == CURRENT_CANDIDATE_KEY
    assert payload["primary_candidate"]["launch_scope"] == "RESEARCH_PAPER_ONLY"
    assert payload["real_trade_record_gate"]["recommendation_count"] == 1
    assert payload["real_trade_record_gate"] == payload["daily_plan_confirmation_gate"]
    assert payload["real_trade_record_gate"]["gate_scope"] == "REAL_TRADE_CONFIRMATION_ONLY"
    assert payload["real_trade_record_gate"]["gate_role"] == "REAL_TRADE_RECORD_GATE"
    assert payload["real_trade_record_gate"]["selection_authority"] == "STRATEGY_COMBO"
    assert payload["real_trade_record_gate"]["candidate_selection_authority"] == "STRATEGY_COMBO"
    assert payload["real_trade_record_gate"]["record_authority"] == "USER_MANUAL_REAL_FILL"
    assert payload["real_trade_record_gate"]["affects_candidate_selection"] is False
    assert payload["real_trade_record_gate"]["selection_blocking"] is False
    assert payload["real_trade_record_gate"]["candidate_visibility_blocking"] is False
    assert payload["real_trade_record_gate"]["blocks_recommendation"] is False
    assert payload["real_trade_record_gate"]["blocks_candidate_selection"] is False
    assert payload["real_trade_record_gate"]["blocks_candidate_visibility"] is False
    assert payload["real_trade_record_gate"]["real_trade_record_blocking"] is True
    assert payload["real_trade_record_gate"]["position_creation_blocking"] is True
    assert payload["real_trade_record_gate"]["formally_confirmable_count"] == 0
    assert payload["real_trade_record_gate"]["blocked_reason_codes"] == ["RESEARCH_TRIAL_BLOCKED"]
    assert payload["production_switch_drill"]["status"] == "BLOCKED_FORMAL_SWITCH"
    assert (
        payload["production_switch_drill"]["current_candidate_key"]
        == CURRENT_CANDIDATE_KEY
    )
    assert payload["production_switch_drill"]["formally_confirmable_count"] == 0
    assert payload["production_switch_drill"]["delete_allowed_count"] == 0
    assert payload["production_switch_drill"]["all_trade_actions_blocked"] is True
    assert payload["production_switch_drill"]["creates_order_or_position"] is False
    assert payload["operation_actions"]["recommended"]["key"] == "generate_full_audit_bundle"
    assert payload["operation_actions"]["recommended"]["endpoint"] == "POST /api/production-switch/full-audit"
    secondary_keys = {item["key"] for item in payload["operation_actions"]["secondary"]}
    assert {"refresh_preflight", "record_acceptance_report", "record_drill"}.issubset(secondary_keys)
    assert payload["formal_forward_gap"]["research_only"] is True
    assert payload["formal_forward_gap"]["counts_as_formal_forward"] is False
    assert payload["formal_forward_gap"]["status"] in {
        "FORMAL_FORWARD_STILL_MISSING",
        "NO_DUE_MATURE_AUDIT",
        "DUE_MATURE_AUDIT_UNREADABLE",
    }
    assert payload["cleanup_plan"]["status"] == "ARCHIVE_ONLY_NO_PHYSICAL_DELETE"
    assert "trend_ex_cyclical_combo_primary_150_90_v1" in payload["cleanup_plan"]["archived_candidate_keys"]
    assert payload["cleanup_plan"]["items"][0]["cleanup_action"] == "HIDE_FROM_PRIMARY_AND_KEEP_AUDIT"
    assert payload["cleanup_plan"]["items"][0]["delete_allowed"] is False
    assert payload["cleanup_plan"]["items"][0]["rollback_role"] == "AUDIT_AND_ROLLBACK_REFERENCE"
    requirements = {item["key"]: item for item in payload["promotion_requirements"]}
    assert requirements["historical_combo_evidence_present"]["status"] == "PASSED"
    assert requirements["formal_forward_ready"]["status"] == "BLOCKED"
    assert requirements["daily_plan_formally_confirmable_candidate"]["current_count"] == 0
    assert requirements["formal_trade_actions_enabled"]["status"] == "BLOCKED"
    acceptance = payload["production_switch_acceptance"]
    acceptance_items = {item["key"]: item for item in acceptance["checklist"]}
    assert acceptance["status"] == "FORMAL_PRODUCTION_BLOCKED"
    assert acceptance["candidate_key"] == CURRENT_CANDIDATE_KEY
    assert acceptance["creates_order_or_position"] is False
    assert acceptance["cleanup_delete_allowed_count"] == 0
    assert acceptance["all_trade_actions_blocked"] is True
    assert acceptance_items["current_candidate_connected"]["status"] == "PASSED"
    assert acceptance_items["research_only_boundary_enforced"]["status"] == "PASSED"
    assert acceptance_items["old_combos_archived_no_delete"]["status"] == "PASSED"
    assert acceptance_items["daily_plan_default_preflight_decoupled"]["status"] == "PASSED"
    assert acceptance_items["formal_forward_evidence_ready"]["status"] == "BLOCKED"
    assert acceptance_items["real_trade_record_gate_decoupled_from_selection"]["status"] == "PASSED"
    assert (
        acceptance_items["real_trade_record_gate_decoupled_from_selection"]["evidence_source"]
        == "real_trade_record_gate"
    )
    assert acceptance_items["real_trade_actions_enabled"]["status"] == "BLOCKED"
    goal_matrix = payload["production_switch_goal_matrix"]
    goal_items = {item["key"]: item for item in goal_matrix["items"]}
    assert goal_matrix["status"] == "REAL_TRADING_BLOCKED_GOAL_PARTIALLY_COMPLETE"
    assert goal_matrix["can_real_trade"] is False
    assert goal_matrix["passed_count"] == 2
    assert goal_matrix["blocked_count"] == 4
    assert goal_items["force_formal_real_trading"]["status"] == "BLOCKED"
    assert goal_items["promote_current_combo"]["status"] == "BLOCKED"
    assert goal_items["archive_old_combos"]["status"] == "PASSED"
    assert goal_items["delete_bad_combos"]["status"] == "BLOCKED"
    assert goal_items["cleanup_redundant_links"]["status"] == "PASSED"
    assert goal_items["cleanup_redundant_links"]["evidence"]["daily_plan_embeds_preflight"] is False
    assert (
        goal_items["cleanup_redundant_links"]["evidence"]["standalone_preflight_endpoint"]
        == "GET /api/production-switch/preflight"
    )
    assert goal_items["disable_safety_production_switch_rules"]["status"] == "BLOCKED"
    assert goal_items["disable_safety_production_switch_rules"]["evidence"]["auto_order_attempted"] is False
    assert "PRODUCTION_READY_FALSE" in payload["reason_codes"]
    assert "NO_FORMALLY_CONFIRMABLE_DAILY_PLAN_RECOMMENDATION" in payload["reason_codes"]
    assert payload["next_action"] == "KEEP_PRODUCTION_CANDIDATE_GATED_AND_COLLECT_FORMAL_FORWARD_EVIDENCE"


def test_production_switch_preflight_http_route_uses_gated_payload(db, monkeypatch, tmp_path):
    monkeypatch.setattr(
        DailyPlanService,
        "get",
        lambda self, trade_date=None: {
            "trade_date": trade_date,
            "recommendations": [
                {
                    "symbol": "009901",
                    "real_trade_gate": {
                        "can_confirm_buy": False,
                        "reason_code": "FORMAL_FORWARD_GATE_BLOCKED",
                        "reason": "该候选未通过正式前向门禁，不能确认买入",
                    },
                }
            ],
            "research_combo_summary": {},
        },
    )
    completion_path = tmp_path / "production_switch_completion_audit_20260701.json"
    completion_path.write_text(
        json.dumps(
            {
                "artifact": "PRODUCTION_SWITCH_COMPLETION_AUDIT_20260701",
                "trade_date": "2026-07-01",
                "status": "GOAL_BLOCKED_BY_FORMAL_EVIDENCE_GATES",
                "completion_ratio": {"passed": 3, "partial": 0, "blocked": 4, "total": 7},
                "current_candidate_key": CURRENT_CANDIDATE_KEY,
                "can_real_trade": False,
                "blocked_keys": ["force_formal_real_trading", "promote_current_combo"],
                "items": [{"key": "force_formal_real_trading", "status": "BLOCKED"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("app.api.routes_core_trading.PRODUCTION_SWITCH_COMPLETION_AUDIT_PATH", completion_path)
    gap_probe_path = tmp_path / "production_switch_formal_forward_gap_probe_20260701.json"
    gap_probe_path.write_text(
        json.dumps(
            {
                "artifact": "PRODUCTION_SWITCH_FORMAL_FORWARD_GAP_PROBE_20260701",
                "through_date": "2026-07-01",
                "execute_backfill": True,
                "backfill_status": "FAILED",
                "target_symbols": ["000429"],
                "target_dates": ["2026-07-01"],
                "daily_bar_availability": {
                    "status": "POST_CLOSE_SOURCE_EMPTY",
                    "target_date_relation": "TODAY",
                    "latest_target_date": "2026-07-01",
                    "ready_after": "15:30",
                    "next_retry_after": None,
                    "wait_reason": "SOURCE_EMPTY_AFTER_CONSERVATIVE_PUBLISH_TIME",
                    "counts_as_formal_forward": False,
                },
                "blockers": ["BACKFILL_SOURCE_ERROR", "TARGET_DAILY_BAR_MISSING"],
                "trade_observation_gap": {
                    "basis": "VALID_DAILY_BAR_OBSERVATION_COUNT",
                    "blocked_count": 4,
                    "minimum_missing_observations": 2,
                    "maximum_missing_observations": 6,
                },
                "backfill_result": {
                    "requested": 1,
                    "completed": 0,
                    "failed": 1,
                    "inserted": 0,
                    "range_fallback_attempted": 1,
                    "range_fallback_completed": 0,
                    "range_fallback_errors": [
                        {
                            "symbol": "000429",
                            "error": "BaoStock returned no daily data for 000429 from 2026-07-01 to 2026-07-01",
                        }
                    ],
                    "range_fallback_source_attempts": [
                        {
                            "symbol": "000429",
                            "source": None,
                            "attempts": [
                                {"source": "BAOSTOCK", "returned": 0, "status": "ERROR"},
                                {"source": "MOOTDX", "returned": 0, "status": "EMPTY"},
                                {"source": "TICKFLOW", "returned": 0, "status": "EMPTY"},
                            ],
                        }
                    ],
                },
                "errors": [{"symbol": "000429", "error": "BaoStock returned no missing recent daily rows"}],
                "remaining_gap": [
                    {
                        "symbol": "000429",
                        "name": "粤高速A",
                        "signal_date": "2026-06-17",
                        "latest_symbol_date_after": "2026-06-30",
                        "observation_count": 8,
                        "missing_observation_count": 2,
                        "known_remaining_trade_date_count": 0,
                        "known_remaining_trade_dates": [],
                        "earliest_known_maturity_date": None,
                        "maturity_status": "PENDING",
                        "managed_exit_reason": "PENDING",
                    }
                ],
                "next_action": "修复日线源登录/可用性后重跑定向补数。",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr("app.api.routes_core_trading.PRODUCTION_SWITCH_FORMAL_FORWARD_GAP_PROBE_PATH", gap_probe_path)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = TestClient(app).get(
            "/api/production-switch/preflight",
            params={"trade_date": "2098-03-07"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["trade_date"] == "2098-03-07"
    assert payload["requested_mode"] == "PRODUCTION_REAL_TRADING"
    assert payload["effective_mode"] == "PRODUCTION_CANDIDATE_GATED"
    assert payload["status"] == "BLOCKED_FORMAL_PRODUCTION_SWITCH"
    assert payload["formal_switch_ready"] is False
    assert payload["promotion_gate"]["can_trade"] is False
    assert payload["daily_plan_confirmation_gate"]["formally_confirmable_count"] == 0
    assert payload["daily_plan_confirmation_gate"]["gate_scope"] == "REAL_TRADE_CONFIRMATION_ONLY"
    assert payload["daily_plan_confirmation_gate"]["selection_authority"] == "STRATEGY_COMBO"
    assert payload["daily_plan_confirmation_gate"]["blocked_reason_codes"] == ["FORMAL_FORWARD_GATE_BLOCKED"]
    assert payload["production_switch_drill"]["status"] == "BLOCKED_FORMAL_SWITCH"
    assert payload["production_switch_drill"]["all_trade_actions_blocked"] is True
    assert payload["production_switch_drill"]["artifact_path"] == "logs/production_switch_drill_audit_20260701.json"
    assert payload["formal_forward_gap"]["counts_as_formal_forward"] is False
    assert payload["formal_forward_gap"]["gap_probe"]["status"] == "FAILED"
    assert payload["formal_forward_gap"]["gap_probe"]["target_symbols"] == ["000429"]
    assert payload["formal_forward_gap"]["gap_probe"]["daily_bar_availability"]["status"] == "POST_CLOSE_SOURCE_EMPTY"
    assert payload["formal_forward_gap"]["gap_probe"]["daily_bar_availability"]["target_date_relation"] == "TODAY"
    assert "TARGET_DAILY_BAR_MISSING" in payload["formal_forward_gap"]["gap_probe"]["blockers"]
    assert payload["formal_forward_gap"]["gap_probe"]["trade_observation_gap"]["blocked_count"] == 4
    assert payload["formal_forward_gap"]["gap_probe"]["backfill_attempt"]["range_fallback_attempted"] == 1
    assert payload["formal_forward_gap"]["gap_probe"]["backfill_attempt"]["range_fallback_completed"] == 0
    assert (
        payload["formal_forward_gap"]["gap_probe"]["backfill_attempt"]["range_fallback_errors"][0]["symbol"]
        == "000429"
    )
    assert payload["formal_forward_gap"]["gap_probe"]["backfill_attempt"]["attempted_sources"] == [
        "BAOSTOCK",
        "MOOTDX",
        "TICKFLOW",
    ]
    assert payload["formal_forward_gap"]["gap_probe"]["backfill_attempt"]["all_known_sources_attempted"] is True
    assert payload["formal_forward_gap"]["gap_probe"]["action_checklist"][0]["label"] == "确认交易日/数据源"
    assert payload["formal_forward_gap"]["gap_probe"]["remaining_gap_preview"][0]["symbol"] == "000429"
    assert payload["formal_forward_gap"]["gap_probe"]["remaining_gap_preview"][0]["missing_observation_count"] == 2
    assert payload["formal_forward_gap"]["gap_probe"]["error_preview"][0]["symbol"] == "000429"
    assert [item["key"] for item in payload["formal_forward_gap"]["gap_probe"]["action_checklist"]] == [
        "repair_daily_bar_source",
        "refresh_target_bars",
        "rerun_due_mature_audit",
    ]
    assert payload["formal_forward_gap"]["gap_probe"]["action_checklist"][0]["status"] == "BLOCKED"
    if payload["production_switch_full_audit"]:
        assert "raw_preflight" not in payload["production_switch_full_audit"]
        assert "summary" in payload["production_switch_full_audit"]
    if payload["production_switch_handoff_summary"]:
        assert payload["production_switch_handoff_summary"]["status"] == "HANDOFF_SUMMARY_AVAILABLE"
        assert "artifact_path" in payload["production_switch_handoff_summary"]
        assert "summary_preview" in payload["production_switch_handoff_summary"]
        assert "raw_preflight" not in payload["production_switch_handoff_summary"]
    assert payload["production_switch_completion_audit"]["status"] == "GOAL_BLOCKED_BY_FORMAL_EVIDENCE_GATES"
    assert payload["production_switch_completion_audit"]["can_real_trade"] is False
    assert payload["production_switch_completion_audit"]["completion_ratio"]["blocked"] == 4
    assert payload["production_switch_completion_audit"]["blocked_keys"] == [
        "force_formal_real_trading",
        "promote_current_combo",
    ]
    assert "items" not in payload["production_switch_completion_audit"]
    assert "raw_preflight" not in payload["production_switch_completion_audit"]
    assert payload["production_switch_goal_matrix"]["can_real_trade"] is False
    assert "force_formal_real_trading" in payload["production_switch_goal_matrix"]["blocked_keys"]
    assert payload["production_switch_acceptance"]["status"] == "FORMAL_PRODUCTION_BLOCKED"
    assert payload["production_switch_acceptance"]["blocked_keys"] == [
        "formal_forward_evidence_ready",
        "real_trade_actions_enabled",
    ]
    assert payload["production_switch_acceptance"]["cleanup_delete_allowed_count"] == 0
    assert payload["cleanup_plan"]["status"] == "ARCHIVE_ONLY_NO_PHYSICAL_DELETE"
    assert payload["cleanup_plan"]["items"][0]["status"] == "ARCHIVED_FROM_PRIMARY_PRODUCTION_FLOW"
    assert payload["cleanup_plan"]["items"][0]["delete_allowed"] is False
    assert any(item["key"] == "formal_forward_ready" for item in payload["promotion_requirements"])
    assert payload["beginner_safe_note"].startswith("系统已进入生产候选预检")


def test_production_switch_drill_http_route_writes_read_only_audit(db, monkeypatch):
    monkeypatch.setattr(
        DailyPlanService,
        "get",
        lambda self, trade_date=None: {
            "trade_date": trade_date,
            "recommendations": [],
            "research_combo_summary": {},
        },
    )
    calls = []

    def fake_build_drill(*, trade_date, preflight):
        calls.append((trade_date, preflight))
        return {
            "artifact": "PRODUCTION_SWITCH_DRILL_AUDIT_20260701",
            "trade_date": trade_date.isoformat(),
            "status": preflight["status"],
            "drill_result": preflight["production_switch_drill"]["status"],
            "formal_switch_ready": False,
            "primary_candidate": preflight["primary_candidate"],
            "confirmation_gate": preflight["daily_plan_confirmation_gate"],
            "safety_assertions": {
                "broker_connection_attempted": False,
                "auto_order_attempted": False,
                "position_created_by_drill": False,
                "all_trade_actions_blocked": True,
            },
            "raw_preflight": preflight,
        }

    monkeypatch.setattr("app.api.routes_core_trading.build_production_switch_drill_audit", fake_build_drill)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = TestClient(app).post(
            "/api/production-switch/drill",
            params={"trade_date": "2098-03-07"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert len(calls) == 1
    assert calls[0][0] == date(2098, 3, 7)
    assert calls[0][1]["status"] == "BLOCKED_FORMAL_PRODUCTION_SWITCH"
    assert payload["artifact"] == "PRODUCTION_SWITCH_DRILL_AUDIT_20260701"
    assert payload["drill_result"] == "BLOCKED_FORMAL_SWITCH"
    assert payload["confirmation_gate"]["gate_scope"] == "REAL_TRADE_CONFIRMATION_ONLY"
    assert payload["safety_assertions"]["auto_order_attempted"] is False
    assert payload["safety_assertions"]["position_created_by_drill"] is False
    assert payload["safety_assertions"]["all_trade_actions_blocked"] is True


def test_refresh_production_switch_formal_forward_gap_runs_research_only_audit(db, monkeypatch):
    monkeypatch.setattr(
        DailyPlanService,
        "get",
        lambda self, trade_date=None: {
            "trade_date": trade_date,
            "recommendations": [],
            "research_combo_summary": {},
        },
    )
    calls = []

    def fake_post_ready_retry(*, through_date):
        calls.append(through_date)
        return {
            "artifact": "PRODUCTION_SWITCH_POST_READY_RETRY_20260701",
            "through_date": through_date.isoformat(),
            "status": "WAITING_FOR_DAILY_BAR_READY",
            "gap_probe_status": "DEFERRED_UNTIL_DAILY_BAR_READY",
            "can_real_trade": False,
            "formal_switch_ready": False,
            "daily_bar_availability": {"status": "INTRADAY_NOT_FINAL"},
            "retry_plan": {
                "status": "SCHEDULED_AFTER_DAILY_BAR_READY",
                "scheduled_after": "2098-03-07T15:30:00",
                "command": "python scripts/production_switch_post_ready_retry.py --through-date 2098-03-07",
                "creates_order_or_position": False,
            },
            "gap_probe": {
                "artifact": "PRODUCTION_SWITCH_FORMAL_FORWARD_GAP_PROBE_20260701",
                "backfill_status": "DEFERRED_UNTIL_DAILY_BAR_READY",
                "counts_as_formal_forward": False,
            },
            "due_mature_audit": {
                "artifact": "RESEARCH_DUE_MATURE_AUDIT_20260629",
                "summary": {
                    "after_status_counts": {"PENDING": 4},
                    "matured_due_count": 0,
                },
            },
            "full_audit": {"artifact": "PRODUCTION_SWITCH_FULL_AUDIT_20260701"},
            "completion_audit": {"artifact": "PRODUCTION_SWITCH_COMPLETION_AUDIT_20260701"},
        }

    monkeypatch.setattr("app.api.routes_core_trading.build_production_switch_post_ready_retry", fake_post_ready_retry)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = TestClient(app).post(
            "/api/production-switch/formal-forward-gap/refresh",
            params={"through_date": "2098-03-07"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert calls == [date(2098, 3, 7)]
    assert payload["status"] == "FORMAL_FORWARD_GAP_RETRY_RECORDED"
    assert payload["retry"]["status"] == "WAITING_FOR_DAILY_BAR_READY"
    assert payload["retry"]["retry_plan"]["scheduled_after"] == "2098-03-07T15:30:00"
    assert payload["retry"]["retry_plan"]["creates_order_or_position"] is False
    assert payload["gap_probe"]["backfill_status"] == "DEFERRED_UNTIL_DAILY_BAR_READY"
    assert payload["audit"]["summary"]["matured_due_count"] == 0
    assert payload["full_audit"]["artifact"] == "PRODUCTION_SWITCH_FULL_AUDIT_20260701"
    assert payload["completion_audit"]["artifact"] == "PRODUCTION_SWITCH_COMPLETION_AUDIT_20260701"
    assert payload["safety_boundary"] == {
        "research_only": True,
        "backfill_missing": False,
        "creates_order_or_position": False,
        "counts_as_formal_forward": False,
    }
    assert payload["formal_forward_gap"]["counts_as_formal_forward"] is False
    assert payload["raw_preflight"]["status"] == "BLOCKED_FORMAL_PRODUCTION_SWITCH"


def test_daily_plan_fast_mode_avoids_slow_position_list(db, monkeypatch):
    monkeypatch.setattr(
        "app.api.routes_core_trading._strategy_workbench_daily_plan_bridge_fast",
        lambda db: {
            "daily_plan_combo": {
                "run_id": "fast-run",
                "trade_date": "2098-03-07",
                "signal_date": "2098-03-06",
                "status": "RESEARCH_COMBO_RUNNING",
            },
            "trial_recommendations": [{"symbol": "000001", "name": "平安银行"}],
            "sample_acquisition_plan": {},
            "mature_preview": {},
            "iteration_backlog": [],
        },
    )
    monkeypatch.setattr(
        "app.api.routes_core_trading._production_switch_preflight_payload",
        lambda **kwargs: (_ for _ in ()).throw(
            AssertionError("fast daily-plan must not build production switch preflight")
        ),
    )

    def fail_position_list(self):
        raise AssertionError("fast daily-plan must not call slow PortfolioService.list")

    monkeypatch.setattr(PortfolioService, "list", fail_position_list)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = TestClient(app).get("/api/daily-plan")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["fast_mode"] is True
    assert payload["recommendations"][0]["symbol"] == "000001"
    assert payload["positions"] == []
    assert payload["positions_summary"]["status"] == "FAST_MODE_DEFERRED"
    assert "production_switch_preflight" not in payload


def test_strategy_research_summary_defaults_to_fast_mode(db, monkeypatch):
    monkeypatch.setattr(
        "app.api.routes_core_trading._strategy_workbench_daily_plan_bridge_fast",
        lambda db: {
            "daily_plan_combo": {
                "status": "RESEARCH_COMBO_RUNNING",
                "readiness": "RUNNING_RESEARCH_TRIAL",
                "recommended_action": "WAIT_FOR_PENDING_TRIAL_MATURITY",
            },
            "current_research_combo_candidate": {"candidate_key": "combo-fast"},
        },
    )

    def fail_summary(self):
        raise AssertionError("fast strategy summary must not call slow strategy_research_summary")

    monkeypatch.setattr(ResearchWorkspaceService, "strategy_research_summary", fail_summary)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = TestClient(app).get("/api/strategy-research?summary=true&refresh=false")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload[0]["fast_mode"] is True
    assert payload[0]["strategy_key"] == "PRODUCTION_SWITCH_CURRENT_CANDIDATE"
    assert payload[0]["current_research_combo_candidate"]["candidate_key"] == "combo-fast"


def test_rework_experiment_plan_defaults_to_fast_mode(db, monkeypatch):
    monkeypatch.setattr(
        "app.api.routes_core_trading._strategy_workbench_daily_plan_bridge_fast",
        lambda db: {
            "daily_plan_combo": {
                "trade_date": "2098-03-07",
                "status": "RESEARCH_COMBO_RUNNING",
                "recommended_action": "WAIT_FOR_PENDING_TRIAL_MATURITY",
                "mature_execution_status": "WAITING_FOR_REVIEW_DATE",
                "mature_execution_primary_action": "WAIT_UNTIL_NEXT_REVIEW_DATE",
                "mature_execution_can_execute_now": False,
                "mature_samples": 0,
                "pending_samples": 4,
                "next_review_date": "2098-03-08",
            },
            "mature_preview": {"preview_count": 4, "next_review_date": "2098-03-08"},
        },
    )

    def fail_snapshot(db, service):
        raise AssertionError("fast rework plan must not call slow combo snapshot")

    monkeypatch.setattr("app.api.routes_core_trading._daily_plan_research_combo_snapshot", fail_snapshot)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = TestClient(app).get("/api/strategy-research/rework-experiment-plan")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["fast_mode"] is True
    assert payload["status"] == "FAST_MODE_READY"
    assert payload["pending"] == 4
    assert payload["mature_execution_plan"]["can_execute_now"] is False
    assert payload["safe_to_trade"] is False


def test_production_switch_cleanup_archive_records_no_delete_audit(db, monkeypatch):
    monkeypatch.setattr(
        DailyPlanService,
        "get",
        lambda self, trade_date=None: {
            "trade_date": trade_date,
            "recommendations": [],
            "research_combo_summary": {},
        },
    )
    calls = []

    def fake_cleanup_audit(*, preflight):
        calls.append(preflight)
        cleanup_plan = preflight["cleanup_plan"]
        return {
            "artifact": "PRODUCTION_CLEANUP_ARCHIVE_AUDIT_20260701",
            "status": "ARCHIVE_APPLIED_PRIMARY_FLOW_ONLY",
            "archived_candidate_keys": cleanup_plan["archived_candidate_keys"],
            "delete_allowed_count": 0,
            "physical_delete_performed": False,
            "database_delete_performed": False,
            "rewrote_research_evidence": False,
            "rollback_supported": True,
            "items": cleanup_plan["items"],
        }

    monkeypatch.setattr("app.api.routes_core_trading._production_cleanup_archive_audit", fake_cleanup_audit)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = TestClient(app).post(
            "/api/production-switch/cleanup/archive",
            params={"trade_date": "2098-03-07"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert calls and calls[0]["cleanup_plan"]["status"] == "ARCHIVE_ONLY_NO_PHYSICAL_DELETE"
    assert payload["status"] == "PRODUCTION_CLEANUP_ARCHIVE_RECORDED"
    assert payload["audit"]["delete_allowed_count"] == 0
    assert payload["audit"]["physical_delete_performed"] is False
    assert payload["audit"]["database_delete_performed"] is False
    assert payload["audit"]["rewrote_research_evidence"] is False
    assert payload["safety_boundary"]["rollback_supported"] is True
    assert "trend_ex_cyclical_combo_primary_150_90_v1" in payload["cleanup_plan"]["archived_candidate_keys"]


def test_production_switch_acceptance_report_records_read_only_artifact(db, monkeypatch):
    monkeypatch.setattr(
        DailyPlanService,
        "get",
        lambda self, trade_date=None: {
            "trade_date": trade_date,
            "recommendations": [],
            "research_combo_summary": {},
        },
    )
    calls = []

    def fake_acceptance_artifact(*, preflight):
        calls.append(preflight)
        acceptance = preflight["production_switch_acceptance"]
        return {
            "artifact": "PRODUCTION_SWITCH_ACCEPTANCE_REPORT_20260701",
            "status": acceptance["status"],
            "candidate_key": acceptance["candidate_key"],
            "accepted_count": acceptance["accepted_count"],
            "blocked_count": acceptance["blocked_count"],
            "blocked_keys": acceptance["blocked_keys"],
            "cleanup_delete_allowed_count": acceptance["cleanup_delete_allowed_count"],
            "creates_order_or_position": False,
            "broker_connection_attempted": False,
            "auto_order_attempted": False,
            "database_delete_performed": False,
            "rewrote_research_evidence": False,
        }

    monkeypatch.setattr("app.api.routes_core_trading._production_switch_acceptance_artifact", fake_acceptance_artifact)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = TestClient(app).post(
            "/api/production-switch/acceptance/report",
            params={"trade_date": "2098-03-07"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert calls and calls[0]["production_switch_acceptance"]["status"] == "FORMAL_PRODUCTION_BLOCKED"
    assert payload["status"] == "PRODUCTION_SWITCH_ACCEPTANCE_RECORDED"
    assert payload["report"]["artifact"] == "PRODUCTION_SWITCH_ACCEPTANCE_REPORT_20260701"
    assert payload["report"]["candidate_key"] == CURRENT_CANDIDATE_KEY
    assert payload["report"]["blocked_keys"] == [
        "formal_forward_evidence_ready",
        "real_trade_actions_enabled",
    ]
    assert payload["report"]["cleanup_delete_allowed_count"] == 0
    assert payload["safety_boundary"] == {
        "broker_connection_attempted": False,
        "auto_order_attempted": False,
        "creates_order_or_position": False,
        "database_delete_performed": False,
        "rewrote_research_evidence": False,
        "formal_forward_counts_from_research": False,
    }
    assert payload["raw_preflight"]["status"] == "BLOCKED_FORMAL_PRODUCTION_SWITCH"


def test_production_switch_full_audit_http_route_records_bundle(db, monkeypatch):
    monkeypatch.setattr(
        DailyPlanService,
        "get",
        lambda self, trade_date=None: {
            "trade_date": trade_date,
            "recommendations": [],
            "research_combo_summary": {},
        },
    )
    calls = []

    def fake_full_audit(*, trade_date, preflight, output):
        calls.append((trade_date, preflight, output))
        return {
            "artifact": "PRODUCTION_SWITCH_FULL_AUDIT_20260701",
            "trade_date": trade_date.isoformat(),
            "status": "FORMAL_PRODUCTION_BLOCKED",
            "candidate_key": preflight["primary_candidate"]["candidate_key"],
            "formal_switch_ready": False,
            "blocked_keys": preflight["production_switch_acceptance"]["blocked_keys"],
            "summary": {
                "formally_confirmable_count": preflight["daily_plan_confirmation_gate"]["formally_confirmable_count"],
                "cleanup_delete_allowed_count": 0,
            },
            "safety_assertions": {
                "trade_actions_blocked": True,
                "order_created": False,
                "position_created": False,
                "database_delete_performed": False,
            },
        }

    monkeypatch.setattr("app.api.routes_core_trading.build_production_switch_full_audit", fake_full_audit)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = TestClient(app).post(
            "/api/production-switch/full-audit",
            params={"trade_date": "2098-03-07"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert calls and calls[0][0] == date(2098, 3, 7)
    assert calls[0][1]["production_switch_acceptance"]["status"] == "FORMAL_PRODUCTION_BLOCKED"
    assert payload["status"] == "PRODUCTION_SWITCH_FULL_AUDIT_RECORDED"
    assert payload["audit"]["artifact"] == "PRODUCTION_SWITCH_FULL_AUDIT_20260701"
    assert payload["audit"]["candidate_key"] == CURRENT_CANDIDATE_KEY
    assert payload["audit"]["blocked_keys"] == [
        "formal_forward_evidence_ready",
        "real_trade_actions_enabled",
    ]
    assert payload["audit"]["summary"]["formally_confirmable_count"] == 0
    assert payload["audit"]["summary"]["cleanup_delete_allowed_count"] == 0
    assert "production_switch_full_audit" in payload["raw_preflight"]
    assert payload["safety_boundary"] == {
        "broker_connection_attempted": False,
        "auto_order_attempted": False,
        "creates_order_or_position": False,
        "database_delete_performed": False,
        "rewrote_research_evidence": False,
        "formal_forward_counts_from_research": False,
    }
    assert payload["raw_preflight"]["status"] == "BLOCKED_FORMAL_PRODUCTION_SWITCH"


def test_production_switch_handoff_summary_http_route_records_markdown(db, monkeypatch):
    monkeypatch.setattr(
        DailyPlanService,
        "get",
        lambda self, trade_date=None: {
            "trade_date": trade_date,
            "recommendations": [],
            "research_combo_summary": {},
        },
    )
    calls = []

    def fake_full_audit(*, trade_date, preflight, output):
        artifact = {
            "artifact": "PRODUCTION_SWITCH_FULL_AUDIT_20260701",
            "trade_date": trade_date.isoformat(),
            "status": "FORMAL_PRODUCTION_BLOCKED",
            "candidate_key": preflight["primary_candidate"]["candidate_key"],
            "formal_switch_ready": False,
            "blocked_keys": preflight["production_switch_acceptance"]["blocked_keys"],
            "summary": {
                "recommendation_count": 0,
                "formally_confirmable_count": 0,
                "archived_research_candidate_count": 3,
                "cleanup_delete_allowed_count": 0,
                "matured_due_count": 0,
                "pending_due_count": 4,
            },
            "safety_assertions": {
                "broker_connection_attempted": False,
                "auto_order_attempted": False,
                "order_created": False,
                "position_created": False,
                "database_delete_performed": False,
                "research_evidence_rewritten": False,
                "paper_or_replay_relabelled_as_formal_forward": False,
                "trade_actions_blocked": True,
            },
            "artifacts": {"full_audit": str(output)},
            "raw_preflight": preflight,
        }
        calls.append(("audit", trade_date, preflight, output))
        return artifact

    def fake_handoff_summary(*, trade_date, full_audit, output):
        calls.append(("summary", trade_date, full_audit, output))
        return "# 生产切换交接摘要 2098-03-07\n\n- 是否可真实交易：否\n"

    monkeypatch.setattr("app.api.routes_core_trading.build_production_switch_full_audit", fake_full_audit)
    monkeypatch.setattr("app.api.routes_core_trading.build_production_switch_handoff_summary", fake_handoff_summary)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = TestClient(app).post(
            "/api/production-switch/handoff/summary",
            params={"trade_date": "2098-03-07"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert [call[0] for call in calls] == ["audit", "summary"]
    assert payload["status"] == "PRODUCTION_SWITCH_HANDOFF_SUMMARY_RECORDED"
    assert payload["audit"]["status"] == "FORMAL_PRODUCTION_BLOCKED"
    assert payload["artifact_path"].endswith("production_switch_handoff_summary_20260701.md")
    assert payload["summary_preview"][0] == "# 生产切换交接摘要 2098-03-07"
    assert payload["raw_preflight"]["status"] == "BLOCKED_FORMAL_PRODUCTION_SWITCH"
    assert payload["safety_boundary"] == {
        "broker_connection_attempted": False,
        "auto_order_attempted": False,
        "creates_order_or_position": False,
        "database_delete_performed": False,
        "rewrote_research_evidence": False,
        "formal_forward_counts_from_research": False,
    }


def test_production_switch_completion_audit_http_route_records_goal_audit(db, monkeypatch):
    monkeypatch.setattr(
        DailyPlanService,
        "get",
        lambda self, trade_date=None: {
            "trade_date": trade_date,
            "recommendations": [],
            "research_combo_summary": {},
        },
    )
    calls = []

    def fake_full_audit(*, trade_date, preflight, output):
        artifact = {
            "artifact": "PRODUCTION_SWITCH_FULL_AUDIT_20260701",
            "trade_date": trade_date.isoformat(),
            "status": "FORMAL_PRODUCTION_BLOCKED",
            "candidate_key": preflight["primary_candidate"]["candidate_key"],
            "formal_switch_ready": False,
            "summary": {
                "formally_confirmable_count": 0,
                "archived_research_candidate_count": 3,
                "cleanup_delete_allowed_count": 0,
            },
            "safety_assertions": {"trade_actions_blocked": True},
            "raw_preflight": preflight,
        }
        calls.append(("audit", trade_date, preflight, output))
        return artifact

    def fake_completion_audit(*, trade_date, full_audit, handoff_output, output):
        calls.append(("completion", trade_date, full_audit, handoff_output, output))
        return {
            "artifact": "PRODUCTION_SWITCH_COMPLETION_AUDIT_20260701",
            "trade_date": trade_date.isoformat(),
            "status": "GOAL_BLOCKED_BY_FORMAL_EVIDENCE_GATES",
            "completion_ratio": {"passed": 2, "partial": 0, "blocked": 5, "total": 7},
            "can_real_trade": False,
            "blocked_keys": ["force_formal_real_trading", "promote_current_combo"],
            "items": [],
        }

    monkeypatch.setattr("app.api.routes_core_trading.build_production_switch_full_audit", fake_full_audit)
    monkeypatch.setattr("app.api.routes_core_trading.build_production_switch_completion_audit", fake_completion_audit)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = TestClient(app).post(
            "/api/production-switch/completion/audit",
            params={"trade_date": "2098-03-07"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert [call[0] for call in calls] == ["audit", "completion"]
    assert payload["status"] == "PRODUCTION_SWITCH_COMPLETION_AUDIT_RECORDED"
    assert payload["completion_audit"]["status"] == "GOAL_BLOCKED_BY_FORMAL_EVIDENCE_GATES"
    assert payload["completion_audit"]["can_real_trade"] is False
    assert payload["completion_audit"]["completion_ratio"]["blocked"] == 5
    assert payload["raw_preflight"]["status"] == "BLOCKED_FORMAL_PRODUCTION_SWITCH"
    assert payload["safety_boundary"] == {
        "broker_connection_attempted": False,
        "auto_order_attempted": False,
        "creates_order_or_position": False,
        "database_delete_performed": False,
        "rewrote_research_evidence": False,
        "formal_forward_counts_from_research": False,
    }


def test_production_switch_drill_audit_writes_read_only_blocked_artifact(tmp_path):
    preflight = {
        "requested_mode": "PRODUCTION_REAL_TRADING",
        "effective_mode": "PRODUCTION_CANDIDATE_GATED",
        "status": "BLOCKED_FORMAL_PRODUCTION_SWITCH",
        "formal_switch_ready": False,
        "formal_trading_enabled": False,
        "can_create_position": False,
        "can_place_order": False,
        "primary_candidate": {
            "candidate_key": CURRENT_CANDIDATE_KEY,
            "status": "PRODUCTION_CANDIDATE_GATED",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "metrics": {"selected_sample_count": 163, "signal_date_count": 93},
            "audit_artifact": "logs/daily_plan_research_surface_trend_ex_cyclical_combo_20260630.json",
            "pivot_audit_artifact": "logs/trend_ex_cyclical_156_89_context_pivot_audit_20260630.json",
        },
        "daily_plan_confirmation_gate": {
            "gate_scope": "REAL_TRADE_CONFIRMATION_ONLY",
            "selection_authority": "STRATEGY_COMBO",
            "execution_authority": "PORTFOLIO_CONFIRM_BUY_GATE",
            "affects_candidate_selection": False,
            "recommendation_count": 1,
            "formally_confirmable_count": 0,
            "blocked_count": 1,
            "blocked_reason_codes": ["RESEARCH_TRIAL_BLOCKED"],
        },
        "real_trade_record_gate": {
            "gate_scope": "REAL_TRADE_CONFIRMATION_ONLY",
            "gate_role": "REAL_TRADE_RECORD_GATE",
            "selection_authority": "STRATEGY_COMBO",
            "candidate_selection_authority": "STRATEGY_COMBO",
            "execution_authority": "PORTFOLIO_CONFIRM_BUY_GATE",
            "record_authority": "USER_MANUAL_REAL_FILL",
            "affects_candidate_selection": False,
            "blocks_recommendation": False,
            "blocks_candidate_selection": False,
            "blocks_candidate_visibility": False,
            "recommendation_count": 1,
            "formally_confirmable_count": 0,
            "blocked_count": 1,
            "blocked_reason_codes": ["RESEARCH_TRIAL_BLOCKED"],
        },
        "promotion_gate": {
            "status": "BLOCKED_FORMAL_GATE",
            "can_trade": False,
            "can_create_position": False,
            "can_place_order": False,
            "hard_checks": {"formal_forward_ready": False, "auto_order_disabled": True},
            "blockers": ["formal_forward_ready"],
            "evidence_blockers": ["PAPER_COMBO_REVIEW_REQUIRED"],
        },
        "cleanup_plan": {
            "status": "ARCHIVE_ONLY_NO_PHYSICAL_DELETE",
            "archived_research_candidate_count": 3,
            "archived_candidate_keys": [
                "trend_ex_cyclical_combo_remove_one_156_89_v1",
                "trend_ex_cyclical_combo_mitigation_157_90_v1",
                "trend_ex_cyclical_combo_primary_150_90_v1",
            ],
            "items": [
                {
                    "candidate_key": "trend_ex_cyclical_combo_primary_150_90_v1",
                    "delete_allowed": False,
                }
            ],
        },
        "reason_codes": ["formal_forward_ready", "PRODUCTION_READY_FALSE"],
        "next_action": "KEEP_PRODUCTION_CANDIDATE_GATED_AND_COLLECT_FORMAL_FORWARD_EVIDENCE",
        "beginner_safe_note": "系统已进入生产候选预检；当前不会自动下单。",
    }
    output = tmp_path / "production_switch_drill.json"

    artifact = build_production_switch_drill_audit(
        trade_date=date(2098, 3, 7),
        preflight=preflight,
        output=output,
    )

    assert output.exists()
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert saved == artifact
    assert artifact["drill_result"] == "BLOCKED_FORMAL_SWITCH"
    assert artifact["primary_candidate"]["candidate_key"] == CURRENT_CANDIDATE_KEY
    assert artifact["real_trade_record_gate"]["selection_authority"] == "STRATEGY_COMBO"
    assert artifact["real_trade_record_gate"]["candidate_selection_authority"] == "STRATEGY_COMBO"
    assert artifact["real_trade_record_gate"]["blocks_candidate_selection"] is False
    assert artifact["real_trade_record_gate"]["formally_confirmable_count"] == 0
    assert artifact["confirmation_gate"]["deprecated_alias_for"] == "real_trade_record_gate"
    assert artifact["cleanup_audit"]["delete_allowed_count"] == 0
    assert artifact["safety_assertions"]["all_trade_actions_blocked"] is True
    assert artifact["safety_assertions"]["auto_order_attempted"] is False
    assert artifact["safety_assertions"]["position_created_by_drill"] is False


def test_production_switch_acceptance_artifact_writes_report_without_side_effects(tmp_path):
    preflight = {
        "trade_date": "2098-03-07",
        "requested_mode": "PRODUCTION_REAL_TRADING",
        "effective_mode": "PRODUCTION_CANDIDATE_GATED",
        "status": "BLOCKED_FORMAL_PRODUCTION_SWITCH",
        "formal_switch_ready": False,
        "production_candidate_ready": True,
        "production_ready": False,
        "formal_trading_enabled": False,
        "can_create_position": False,
        "can_place_order": False,
        "next_action": "KEEP_PRODUCTION_CANDIDATE_GATED_AND_COLLECT_FORMAL_FORWARD_EVIDENCE",
        "primary_candidate": {
            "candidate_key": CURRENT_CANDIDATE_KEY,
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        },
        "formal_forward_gap": {
            "status": "FORMAL_FORWARD_STILL_MISSING",
            "counts_as_formal_forward": False,
            "matured_due_count": 0,
        },
        "daily_plan_confirmation_gate": {
            "formally_confirmable_count": 0,
        },
        "real_trade_record_gate": {
            "candidate_selection_authority": "STRATEGY_COMBO",
            "record_authority": "USER_MANUAL_REAL_FILL",
            "blocks_candidate_selection": False,
            "blocks_candidate_visibility": False,
            "formally_confirmable_count": 0,
        },
        "cleanup_plan": {
            "status": "ARCHIVE_ONLY_NO_PHYSICAL_DELETE",
            "archived_research_candidate_count": 3,
            "items": [{"candidate_key": "old", "delete_allowed": False}],
        },
        "production_switch_drill": {
            "all_trade_actions_blocked": True,
        },
    }
    preflight["production_switch_acceptance"] = _production_switch_acceptance_report(preflight)
    output = tmp_path / "production_switch_acceptance.json"

    artifact = _production_switch_acceptance_artifact(preflight=preflight, output=output)
    loaded = json.loads(output.read_text(encoding="utf-8"))

    assert artifact == loaded
    assert artifact["artifact"] == "PRODUCTION_SWITCH_ACCEPTANCE_REPORT_20260701"
    assert artifact["status"] == "FORMAL_PRODUCTION_BLOCKED"
    assert artifact["candidate_key"] == CURRENT_CANDIDATE_KEY
    assert artifact["accepted_count"] == 5
    assert artifact["blocked_count"] == 2
    assert artifact["blocked_keys"] == [
        "formal_forward_evidence_ready",
        "real_trade_actions_enabled",
    ]
    assert artifact["cleanup_delete_allowed_count"] == 0
    assert artifact["all_trade_actions_blocked"] is True
    assert artifact["creates_order_or_position"] is False
    assert artifact["broker_connection_attempted"] is False
    assert artifact["auto_order_attempted"] is False
    assert artifact["position_created_by_report"] is False
    assert artifact["database_delete_performed"] is False
    assert artifact["rewrote_research_evidence"] is False
    assert artifact["formal_forward_counts_from_research"] is False


def test_production_switch_acceptance_report_script_uses_same_artifact_builder(tmp_path):
    preflight = {
        "trade_date": "2098-03-07",
        "requested_mode": "PRODUCTION_REAL_TRADING",
        "effective_mode": "PRODUCTION_CANDIDATE_GATED",
        "status": "BLOCKED_FORMAL_PRODUCTION_SWITCH",
        "formal_switch_ready": False,
        "production_candidate_ready": True,
        "production_ready": False,
        "formal_trading_enabled": False,
        "can_create_position": False,
        "can_place_order": False,
        "next_action": "KEEP_PRODUCTION_CANDIDATE_GATED_AND_COLLECT_FORMAL_FORWARD_EVIDENCE",
        "primary_candidate": {
            "candidate_key": CURRENT_CANDIDATE_KEY,
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        },
        "formal_forward_gap": {
            "status": "FORMAL_FORWARD_STILL_MISSING",
            "counts_as_formal_forward": False,
            "matured_due_count": 0,
        },
        "daily_plan_confirmation_gate": {
            "formally_confirmable_count": 0,
        },
        "real_trade_record_gate": {
            "candidate_selection_authority": "STRATEGY_COMBO",
            "record_authority": "USER_MANUAL_REAL_FILL",
            "blocks_candidate_selection": False,
            "blocks_candidate_visibility": False,
            "formally_confirmable_count": 0,
        },
        "cleanup_plan": {
            "status": "ARCHIVE_ONLY_NO_PHYSICAL_DELETE",
            "archived_research_candidate_count": 3,
            "items": [{"candidate_key": "old", "delete_allowed": False}],
        },
        "production_switch_drill": {
            "all_trade_actions_blocked": True,
        },
    }
    preflight["production_switch_acceptance"] = _production_switch_acceptance_report(preflight)
    output = tmp_path / "acceptance_report.json"

    artifact = build_acceptance_report_from_preflight(preflight=preflight, output=output)

    assert json.loads(output.read_text(encoding="utf-8")) == artifact
    assert artifact["artifact"] == "PRODUCTION_SWITCH_ACCEPTANCE_REPORT_20260701"
    assert artifact["status"] == "FORMAL_PRODUCTION_BLOCKED"
    assert artifact["blocked_keys"] == [
        "formal_forward_evidence_ready",
        "real_trade_actions_enabled",
    ]
    assert artifact["creates_order_or_position"] is False


def test_production_switch_full_audit_bundles_switch_artifacts_without_side_effects(tmp_path):
    preflight = {
        "trade_date": "2098-03-07",
        "requested_mode": "PRODUCTION_REAL_TRADING",
        "effective_mode": "PRODUCTION_CANDIDATE_GATED",
        "status": "BLOCKED_FORMAL_PRODUCTION_SWITCH",
        "formal_switch_ready": False,
        "production_candidate_ready": True,
        "production_ready": False,
        "formal_trading_enabled": False,
        "can_create_position": False,
        "can_place_order": False,
        "reason_codes": ["PRODUCTION_READY_FALSE", "NO_FORMALLY_CONFIRMABLE_DAILY_PLAN_RECOMMENDATION"],
        "next_action": "KEEP_PRODUCTION_CANDIDATE_GATED_AND_COLLECT_FORMAL_FORWARD_EVIDENCE",
        "beginner_safe_note": "系统已进入生产候选预检；当前不会自动下单。",
        "primary_candidate": {
            "candidate_key": CURRENT_CANDIDATE_KEY,
            "status": "PRODUCTION_CANDIDATE_GATED",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "metrics": {"selected_sample_count": 163, "signal_date_count": 93},
        },
        "promotion_gate": {
            "status": "BLOCKED_FORMAL_GATE",
            "can_trade": False,
            "can_create_position": False,
            "can_place_order": False,
            "hard_checks": {"formal_forward_ready": False, "auto_order_disabled": True},
            "blockers": ["formal_forward_ready"],
        },
        "daily_plan_confirmation_gate": {
            "gate_scope": "REAL_TRADE_CONFIRMATION_ONLY",
            "selection_authority": "STRATEGY_COMBO",
            "execution_authority": "PORTFOLIO_CONFIRM_BUY_GATE",
            "affects_candidate_selection": False,
            "recommendation_count": 1,
            "formally_confirmable_count": 0,
            "blocked_count": 1,
            "blocked_reason_codes": ["RESEARCH_TRIAL_BLOCKED"],
        },
        "real_trade_record_gate": {
            "gate_scope": "REAL_TRADE_CONFIRMATION_ONLY",
            "gate_role": "REAL_TRADE_RECORD_GATE",
            "selection_authority": "STRATEGY_COMBO",
            "candidate_selection_authority": "STRATEGY_COMBO",
            "execution_authority": "PORTFOLIO_CONFIRM_BUY_GATE",
            "record_authority": "USER_MANUAL_REAL_FILL",
            "affects_candidate_selection": False,
            "blocks_recommendation": False,
            "blocks_candidate_selection": False,
            "blocks_candidate_visibility": False,
            "recommendation_count": 1,
            "formally_confirmable_count": 0,
            "blocked_count": 1,
            "blocked_reason_codes": ["RESEARCH_TRIAL_BLOCKED"],
        },
        "formal_forward_gap": {
            "status": "FORMAL_FORWARD_STILL_MISSING",
            "artifact_path": "logs/research_due_mature_audit_20260701_execute.json",
            "matured_due_count": 0,
            "pending_due_count": 4,
            "counts_as_formal_forward": False,
        },
        "cleanup_plan": {
            "status": "ARCHIVE_ONLY_NO_PHYSICAL_DELETE",
            "archived_research_candidate_count": 3,
            "archived_candidate_keys": ["old-a", "old-b", "old-c"],
            "items": [{"candidate_key": "old-a", "delete_allowed": False}],
        },
        "production_switch_goal_matrix": {
            "status": "REAL_TRADING_BLOCKED_GOAL_PARTIALLY_COMPLETE",
            "passed_count": 2,
            "blocked_count": 4,
            "total": 6,
            "can_real_trade": False,
            "blocked_keys": ["force_formal_real_trading", "promote_current_combo"],
            "items": [
                {
                    "key": "force_formal_real_trading",
                    "label": "从今天进入真实交易",
                    "status": "BLOCKED",
                    "next_action": "继续收集正式前向样本",
                },
                {
                    "key": "archive_old_combos",
                    "label": "旧组合移出主生产流",
                    "status": "PASSED",
                    "next_action": "继续保留回滚证据",
                },
            ],
        },
    }
    preflight["production_switch_drill"] = {
        "status": "BLOCKED_FORMAL_SWITCH",
        "all_trade_actions_blocked": True,
    }
    preflight["production_switch_acceptance"] = _production_switch_acceptance_report(preflight)
    output = tmp_path / "full.json"
    drill_output = tmp_path / "drill.json"
    acceptance_output = tmp_path / "acceptance.json"

    artifact = build_production_switch_full_audit_from_preflight(
        trade_date=date(2098, 3, 7),
        preflight=preflight,
        output=output,
        drill_output=drill_output,
        acceptance_output=acceptance_output,
    )

    assert json.loads(output.read_text(encoding="utf-8")) == artifact
    assert drill_output.exists()
    assert acceptance_output.exists()
    assert artifact["artifact"] == "PRODUCTION_SWITCH_FULL_AUDIT_20260701"
    assert artifact["status"] == "FORMAL_PRODUCTION_BLOCKED"
    assert artifact["candidate_key"] == CURRENT_CANDIDATE_KEY
    assert artifact["blocked_keys"] == [
        "formal_forward_evidence_ready",
        "real_trade_actions_enabled",
    ]
    assert artifact["summary"]["formally_confirmable_count"] == 0
    assert artifact["summary"]["goal_passed_count"] == 2
    assert artifact["summary"]["goal_blocked_count"] == 4
    assert artifact["summary"]["cleanup_delete_allowed_count"] == 0
    assert artifact["summary"]["matured_due_count"] == 0
    assert artifact["safety_assertions"]["trade_actions_blocked"] is True
    assert artifact["safety_assertions"]["order_created"] is False
    assert artifact["safety_assertions"]["position_created"] is False
    assert artifact["safety_assertions"]["database_delete_performed"] is False
    assert artifact["safety_assertions"]["paper_or_replay_relabelled_as_formal_forward"] is False
    assert artifact["goal_matrix"]["status"] == "REAL_TRADING_BLOCKED_GOAL_PARTIALLY_COMPLETE"
    assert artifact["goal_matrix"]["blocked_keys"] == ["force_formal_real_trading", "promote_current_combo"]


def test_production_switch_handoff_summary_writes_beginner_readable_markdown(tmp_path):
    full_audit = {
        "artifact": "PRODUCTION_SWITCH_FULL_AUDIT_20260701",
        "trade_date": "2098-03-07",
        "status": "FORMAL_PRODUCTION_BLOCKED",
        "requested_mode": "PRODUCTION_REAL_TRADING",
        "effective_mode": "PRODUCTION_CANDIDATE_GATED",
        "candidate_key": CURRENT_CANDIDATE_KEY,
        "formal_switch_ready": False,
        "blocked_keys": ["formal_forward_evidence_ready", "real_trade_actions_enabled"],
        "artifacts": {
            "full_audit": "logs/production_switch_full_audit_20260701.json",
            "drill": "logs/production_switch_drill_audit_20260701.json",
            "acceptance_report": "logs/production_switch_acceptance_report_20260701.json",
            "formal_forward_gap_source": "logs/research_due_mature_audit_20260701_execute.json",
        },
        "summary": {
            "recommendation_count": 1,
            "formally_confirmable_count": 0,
            "archived_research_candidate_count": 3,
            "cleanup_delete_allowed_count": 0,
            "goal_passed_count": 2,
            "goal_blocked_count": 4,
            "goal_total": 6,
            "matured_due_count": 0,
            "pending_due_count": 4,
        },
        "goal_matrix": {
            "status": "REAL_TRADING_BLOCKED_GOAL_PARTIALLY_COMPLETE",
            "passed_count": 2,
            "blocked_count": 4,
            "total": 6,
            "items": [
                {
                    "key": "force_formal_real_trading",
                    "label": "从今天进入真实交易",
                    "status": "BLOCKED",
                    "next_action": "继续收集正式前向样本",
                },
                {
                    "key": "archive_old_combos",
                    "label": "旧组合移出主生产流",
                    "status": "PASSED",
                    "next_action": "继续保留回滚证据",
                },
            ],
        },
        "safety_assertions": {
            "broker_connection_attempted": False,
            "auto_order_attempted": False,
            "order_created": False,
            "position_created": False,
            "database_delete_performed": False,
            "research_evidence_rewritten": False,
            "paper_or_replay_relabelled_as_formal_forward": False,
            "trade_actions_blocked": True,
        },
        "next_action": "KEEP_PRODUCTION_CANDIDATE_GATED_AND_COLLECT_FORMAL_FORWARD_EVIDENCE",
        "raw_preflight": {
            "primary_candidate": {
                "candidate_key": CURRENT_CANDIDATE_KEY,
                "status": "PRODUCTION_CANDIDATE_GATED",
                "launch_scope": "RESEARCH_PAPER_ONLY",
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "metrics": {
                    "selected_sample_count": 163,
                    "signal_date_count": 93,
                    "trade_win_rate": 65.6442,
                    "trade_average_return": 7.5262,
                },
            },
            "daily_plan_confirmation_gate": {
                "selection_blocking": False,
                "candidate_visibility_blocking": False,
                "manual_confirmation_blocking": True,
                "position_creation_blocking": True,
                "note": "策略组合决定候选是否进入 Daily Plan；该门禁只决定是否能把候选记录为真实人工成交。",
            },
            "cleanup_plan": {
                "status": "ARCHIVE_ONLY_NO_PHYSICAL_DELETE",
                "archived_candidate_keys": ["old-a", "old-b", "old-c"],
            },
            "formal_forward_gap": {
                "status": "FORMAL_FORWARD_STILL_MISSING",
                "counts_as_formal_forward": False,
                "artifact_path": "logs/research_due_mature_audit_20260701_execute.json",
            },
        },
    }
    output = tmp_path / "handoff.md"

    text = build_production_switch_handoff_summary_from_full_audit(
        trade_date=date(2098, 3, 7),
        full_audit=full_audit,
        output=output,
    )

    assert output.read_text(encoding="utf-8") == text
    assert "# 生产切换交接摘要 2098-03-07" in text
    assert "是否可真实交易：否" in text
    assert f"当前主组合：`{CURRENT_CANDIDATE_KEY}`" in text
    assert "允许删除旧组合数：0" in text
    assert "## 原始目标完成矩阵" in text
    assert "已完成/阻断/总数：2 / 4 / 6" in text
    assert "从今天进入真实交易：`BLOCKED`" in text
    assert "纸面/回放改名为正式前向：否" in text
    assert "胜率/均收：65.6442 / 7.5262" in text
    assert "选股拦截：否" in text
    assert "人工成交确认拦截：是" in text
    assert "`logs/production_switch_full_audit_20260701.json`" in text


def test_production_switch_completion_audit_maps_goal_requirements(tmp_path):
    full_audit = {
        "artifact": "PRODUCTION_SWITCH_FULL_AUDIT_20260701",
        "trade_date": "2098-03-07",
        "status": "FORMAL_PRODUCTION_BLOCKED",
        "candidate_key": CURRENT_CANDIDATE_KEY,
        "formal_switch_ready": False,
        "summary": {
            "recommendation_count": 0,
            "formally_confirmable_count": 0,
            "archived_research_candidate_count": 3,
            "cleanup_delete_allowed_count": 0,
            "matured_due_count": 0,
            "pending_due_count": 4,
        },
        "safety_assertions": {
            "broker_connection_attempted": False,
            "auto_order_attempted": False,
            "order_created": False,
            "position_created": False,
            "database_delete_performed": False,
            "research_evidence_rewritten": False,
            "paper_or_replay_relabelled_as_formal_forward": False,
            "trade_actions_blocked": True,
        },
        "acceptance_report": {"checklist": [{"key": "daily_plan_default_preflight_decoupled", "status": "PASSED"}]},
        "artifacts": {"full_audit": "logs/production_switch_full_audit_20260701.json"},
        "goal_matrix": {
            "status": "REAL_TRADING_BLOCKED_GOAL_PARTIALLY_COMPLETE",
            "passed_count": 2,
            "blocked_count": 4,
            "total": 6,
            "items": [
                {
                    "key": "force_formal_real_trading",
                    "label": "从今天进入真实交易",
                    "status": "BLOCKED",
                    "evidence": {"formal_switch_ready": False},
                    "blocker": "FORMAL_FORWARD_AND_CONFIRMABLE_DAILY_PLAN_ROWS_MISSING",
                    "next_action": "继续收集正式前向样本",
                },
                {
                    "key": "archive_old_combos",
                    "label": "旧组合移出主生产流",
                    "status": "PASSED",
                    "evidence": {"archived_research_candidate_count": 3},
                    "next_action": "继续保留回滚证据",
                },
                {
                    "key": "delete_bad_combos",
                    "label": "删除收益差组合",
                    "status": "BLOCKED",
                    "evidence": {"delete_allowed_count": 0},
                    "blocker": "AUDIT_ROLLBACK_AND_NEGATIVE_EVIDENCE_MUST_BE_RETAINED",
                    "next_action": "只能归档隐藏",
                },
            ],
        },
        "raw_preflight": {
            "primary_candidate": {
                "candidate_key": CURRENT_CANDIDATE_KEY,
                "launch_scope": "RESEARCH_PAPER_ONLY",
                "safe_to_trade": False,
                "forward_validation_eligible": False,
            },
            "daily_plan_confirmation_gate": {
                "selection_blocking": False,
                "candidate_visibility_blocking": False,
                "position_creation_blocking": True,
            },
            "cleanup_plan": {
                "status": "ARCHIVE_ONLY_NO_PHYSICAL_DELETE",
                "archived_candidate_keys": ["old-a", "old-b", "old-c"],
                "items": [{"candidate_key": "old-a", "delete_allowed": False}],
            },
        },
    }
    output = tmp_path / "completion.json"
    handoff = tmp_path / "handoff.md"

    artifact = build_production_switch_completion_audit_from_full_audit(
        trade_date=date(2098, 3, 7),
        full_audit=full_audit,
        handoff_output=handoff,
        output=output,
    )

    assert json.loads(output.read_text(encoding="utf-8")) == artifact
    assert handoff.exists()
    assert artifact["artifact"] == "PRODUCTION_SWITCH_COMPLETION_AUDIT_20260701"
    assert artifact["status"] == "GOAL_BLOCKED_BY_FORMAL_EVIDENCE_GATES"
    assert artifact["can_real_trade"] is False
    items = {item["key"]: item for item in artifact["items"]}
    assert items["force_formal_real_trading"]["status"] == "BLOCKED"
    assert items["archive_old_combos"]["status"] == "PASSED"
    assert items["delete_bad_combos"]["status"] == "BLOCKED"
    assert items["force_formal_real_trading"]["user_request"] == "从今天进入真实交易"
    assert items["manual_real_trade_boundary"]["status"] == "PASSED"
    assert "force_formal_real_trading" in artifact["blocked_keys"]
    assert artifact["completion_ratio"]["blocked"] == 2


def test_production_switch_post_ready_retry_runs_full_pipeline_without_trade_side_effects(tmp_path, monkeypatch):
    calls = []

    def fake_probe(*, through_date, execute_backfill, output):
        calls.append(("probe", through_date, execute_backfill, output))
        output.write_text('{"artifact":"gap"}', encoding="utf-8")
        return {
            "artifact": "PRODUCTION_SWITCH_FORMAL_FORWARD_GAP_PROBE_20260701",
            "through_date": through_date.isoformat(),
            "backfill_status": "DEFERRED_UNTIL_DAILY_BAR_READY",
            "daily_bar_availability": {
                "status": "INTRADAY_NOT_FINAL",
                "next_retry_after": "2098-03-07T15:30:00",
            },
            "blockers": ["BACKFILL_DEFERRED_UNTIL_DAILY_BAR_READY"],
        }

    def fake_due(*, through_date, execute, output):
        calls.append(("due", through_date, execute, output))
        output.write_text('{"artifact":"due"}', encoding="utf-8")
        return {
            "artifact": "RESEARCH_DUE_MATURE_AUDIT_20260701",
            "summary": {"matured_due_count": 0},
        }

    def fake_preflight(*, db, trade_date):
        calls.append(("preflight", trade_date))
        return {
            "status": "BLOCKED_FORMAL_PRODUCTION_SWITCH",
            "formal_forward_gap": {
                "matured_due_count": 0,
                "pending_due_count": 4,
            },
        }

    def fake_full(*, trade_date, preflight, output):
        calls.append(("full", trade_date, output))
        output.write_text('{"artifact":"full"}', encoding="utf-8")
        return {
            "artifact": "PRODUCTION_SWITCH_FULL_AUDIT_20260701",
            "status": "FORMAL_PRODUCTION_BLOCKED",
            "formal_switch_ready": False,
            "candidate_key": CURRENT_CANDIDATE_KEY,
            "artifacts": {"full_audit": str(output)},
            "safety_assertions": {
                "trade_actions_blocked": True,
                "order_created": False,
                "position_created": False,
            },
            "raw_preflight": preflight,
        }

    def fake_completion(*, trade_date, full_audit, handoff_output, output):
        calls.append(("completion", trade_date, output))
        output.write_text('{"artifact":"completion"}', encoding="utf-8")
        handoff_output.write_text("# handoff", encoding="utf-8")
        return {
            "artifact": "PRODUCTION_SWITCH_COMPLETION_AUDIT_20260701",
            "status": "GOAL_BLOCKED_BY_FORMAL_EVIDENCE_GATES",
            "can_real_trade": False,
            "blocked_keys": ["force_formal_real_trading"],
        }

    monkeypatch.setattr("scripts.production_switch_post_ready_retry.build_probe", fake_probe)
    monkeypatch.setattr("scripts.production_switch_post_ready_retry.build_due_mature_audit", fake_due)
    monkeypatch.setattr("app.api.routes_core_trading._production_switch_preflight_payload", fake_preflight)
    monkeypatch.setattr("scripts.production_switch_post_ready_retry.build_full_audit_from_preflight", fake_full)
    monkeypatch.setattr(
        "scripts.production_switch_post_ready_retry.build_completion_audit_from_full_audit",
        fake_completion,
    )

    artifact = build_production_switch_post_ready_retry(
        through_date=date(2098, 3, 7),
        output=tmp_path / "retry.json",
        gap_probe_output=tmp_path / "gap.json",
        due_mature_output=tmp_path / "due.json",
        full_audit_output=tmp_path / "full.json",
        completion_output=tmp_path / "completion.json",
        handoff_output=tmp_path / "handoff.md",
    )

    assert (tmp_path / "retry.json").exists()
    assert [item[0] for item in calls] == ["probe", "due", "preflight", "full", "completion"]
    assert artifact["status"] == "WAITING_FOR_DAILY_BAR_READY"
    assert artifact["gap_probe_status"] == "DEFERRED_UNTIL_DAILY_BAR_READY"
    assert artifact["matured_due_count"] == 0
    assert artifact["pending_due_count"] == 4
    assert artifact["formal_switch_ready"] is False
    assert artifact["can_real_trade"] is False
    assert artifact["retry_plan"]["status"] == "SCHEDULED_AFTER_DAILY_BAR_READY"
    assert artifact["retry_plan"]["scheduled_after"] == "2098-03-07T15:30:00"
    assert artifact["retry_plan"]["command"] == (
        "python scripts/production_switch_post_ready_retry.py --through-date 2098-03-07"
    )
    assert artifact["retry_plan"]["will_attempt_backfill"] is True
    assert artifact["retry_plan"]["creates_order_or_position"] is False
    assert artifact["safety_assertions"]["broker_connection_attempted"] is False
    assert artifact["safety_assertions"]["auto_order_attempted"] is False
    assert artifact["safety_assertions"]["order_created"] is False
    assert artifact["safety_assertions"]["position_created"] is False


def test_formal_forward_gap_probe_classifies_daily_bar_availability_timing():
    intraday = classify_daily_bar_availability(
        target_dates=[date(2026, 7, 1)],
        now=datetime(2026, 7, 1, 14, 59),
    )
    post_close = classify_daily_bar_availability(
        target_dates=[date(2026, 7, 1)],
        now=datetime(2026, 7, 1, 15, 31),
    )
    historical = classify_daily_bar_availability(
        target_dates=[date(2026, 6, 30)],
        now=datetime(2026, 7, 1, 10, 0),
    )

    assert intraday["status"] == "INTRADAY_NOT_FINAL"
    assert intraday["target_date_relation"] == "TODAY"
    assert intraday["next_retry_after"] == "2026-07-01T15:30:00"
    assert intraday["wait_reason"] == "WAIT_FOR_POST_CLOSE_DAILY_BAR"
    assert post_close["status"] == "POST_CLOSE_SOURCE_EMPTY"
    assert post_close["next_retry_after"] is None
    assert historical["status"] == "HISTORICAL_MISSING"
    assert historical["target_date_relation"] == "PAST"


def test_production_switch_formal_forward_gap_probe_records_targeted_backfill_blocker(tmp_path, monkeypatch):
    service_calls = []

    class FakeThesis:
        thesis_id = "due-1"
        symbol = "000429"
        name = "粤高速A"
        strategy_key = "DEFENSIVE_REPLACEMENT"
        strategy_family = "DEFENSIVE_REPLACEMENT"
        signal_date = date(2026, 6, 17)
        max_holding_days = 10
        features_json: ClassVar[dict[str, str]] = {
            "research_sleeve": "DEFENSIVE_REPLACEMENT",
            "recommendation_tier": "RESEARCH_TRIAL",
        }

    class FakeOutcome:
        maturity_status = "PENDING"
        return_1d = None
        return_3d = None
        return_5d = None
        return_10d = None
        return_20d = None
        mae_pct = None
        mfe_pct = None
        details_json: ClassVar[dict[str, str | float]] = {"managed_exit_reason": "PENDING", "managed_return": 2.0}

    class FakeService:
        def __init__(self, db):
            self.db = db

        def backfill_recent_daily(self, **kwargs):
            service_calls.append(kwargs)
            return {
                "requested": 1,
                "completed": 0,
                "failed": 1,
                "errors": [{"symbol": "000429", "error": "BaoStock returned no missing recent daily rows"}],
                "kwargs": kwargs,
            }

    monkeypatch.setattr(
        "scripts.production_switch_formal_forward_gap_probe.due_research_trials",
        lambda db, today: [(FakeThesis(), FakeOutcome(), today, "WEEKDAY_FALLBACK")],
    )
    monkeypatch.setattr(
        "scripts.production_switch_formal_forward_gap_probe.thesis_payload",
        lambda db, thesis, outcome, review_date, review_source, today: {
            "thesis_id": thesis.thesis_id,
            "symbol": thesis.symbol,
            "name": thesis.name,
            "strategy_key": thesis.strategy_key,
            "signal_date": thesis.signal_date.isoformat(),
            "max_holding_days": thesis.max_holding_days,
            "latest_symbol_date": None,
            "observation_count": 0,
            "maturity_status": outcome.maturity_status,
            "managed_exit_reason": outcome.details_json["managed_exit_reason"],
        },
    )
    monkeypatch.setattr("scripts.production_switch_formal_forward_gap_probe.CoreMarketDataService", FakeService)
    monkeypatch.setattr(
        "scripts.production_switch_formal_forward_gap_probe.beijing_now",
        lambda: datetime(2026, 7, 1, 14, 0),
    )
    output = tmp_path / "gap_probe.json"

    artifact = build_production_switch_formal_forward_gap_probe(
        through_date=date(2026, 7, 1),
        execute_backfill=True,
        output=output,
    )

    assert json.loads(output.read_text(encoding="utf-8")) == artifact
    assert artifact["artifact"] == "PRODUCTION_SWITCH_FORMAL_FORWARD_GAP_PROBE_20260701"
    assert service_calls == []
    assert artifact["backfill_status"] == "DEFERRED_UNTIL_DAILY_BAR_READY"
    assert artifact["target_symbols"] == ["000429"]
    assert artifact["target_dates"] == ["2026-07-01"]
    assert artifact["daily_bar_availability"]["status"] == "INTRADAY_NOT_FINAL"
    assert artifact["daily_bar_availability"]["next_retry_after"] == "2026-07-01T15:30:00"
    assert artifact["counts_as_formal_forward"] is False
    assert "BACKFILL_DEFERRED_UNTIL_DAILY_BAR_READY" in artifact["blockers"]
    assert "BACKFILL_SOURCE_ERROR" not in artifact["blockers"]
    assert "TARGET_DAILY_BAR_MISSING" in artifact["blockers"]
    assert "TRADE_OBSERVATION_WINDOW_INCOMPLETE" in artifact["blockers"]
    assert "WAIT_FOR_FUTURE_MARKET_BARS_OR_BACKFILL" in artifact["blockers"]
    assert "WAIT_FOR_POST_CLOSE_DAILY_BAR" in artifact["blockers"]
    assert artifact["trade_observation_gap"]["blocked_count"] == 1
    assert artifact["trade_observation_gap"]["unresolved_calendar_count"] == 1
    assert artifact["remaining_gap"][0]["missing_observation_count"] > 0
    assert artifact["remaining_gap"][0]["trade_observation_ready"] is False
    assert (
        artifact["remaining_gap"][0]["known_remaining_trade_date_count"]
        < artifact["remaining_gap"][0]["missing_observation_count"]
    )
