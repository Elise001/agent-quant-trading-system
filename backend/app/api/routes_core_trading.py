import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import beijing_today
from app.core.config import get_settings
from app.db.models import DailyBarRecord, DailyPlanRunRecord, RecommendationOutcomeRecord, StrategyVersionRecord, TradeThesisRecord
from app.db.session import get_db
from app.schemas.core_trading import (
    ConfirmBuyRequest,
    DailyPlanQuoteSnapshotRefreshRequest,
    DailyPlanRunRequest,
    DeepAnalysisQuestionRequest,
    DeepAnalysisRequest,
    EventRefreshRequest,
    PositionAdjustRequest,
)
from app.services.backtest_config import load_backtest_config
from app.services.core_market_data_service import CoreMarketDataService
from app.services.daily_plan_service import DailyPlanService
from app.services.deep_analysis_service import DeepAnalysisService
from app.services.history_backfill_worker import HistoryBackfillWorker
from app.services.news_event_service import NewsEventService
from app.services.portfolio_service import PortfolioService
from app.services.recent_daily_backfill_worker import RecentDailyBackfillWorker
from app.services.research_readiness_service import ResearchReadinessService
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.review_service import ReviewService
from app.services.strategy_config import load_strategy_document
from app.services.strategy_research_service import StrategyResearchService
from app.services.tickflow_quota_service import TickFlowQuotaService

router = APIRouter(prefix="/api", tags=["core-trading"])
STRATEGY_PROFILE = load_strategy_document().active
BACKTEST_CONFIG = load_backtest_config()
CURRENT_RESEARCH_COMBO_AUDIT_PATH = (
    Path(__file__).resolve().parents[3]
    / "logs/daily_plan_research_surface_trend_ex_cyclical_combo_20260630.json"
)
CURRENT_RESEARCH_COMBO_PIVOT_AUDIT_PATH = (
    Path(__file__).resolve().parents[3]
    / "logs/trend_ex_cyclical_combo_pivot_audit_20260630.json"
)
CURRENT_RESEARCH_COMBO_CONTEXT_PIVOT_AUDIT_PATH = (
    Path(__file__).resolve().parents[3]
    / "logs/trend_ex_cyclical_156_89_context_pivot_audit_20260630.json"
)
LATEST_RESEARCH_DUE_MATURE_AUDIT_PATH = (
    Path(__file__).resolve().parents[3]
    / "logs/research_due_mature_audit_20260701_execute.json"
)
PRODUCTION_SWITCH_FORMAL_FORWARD_GAP_PROBE_PATH = (
    Path(__file__).resolve().parents[3]
    / "logs/production_switch_formal_forward_gap_probe_20260701.json"
)
PRODUCTION_CLEANUP_ARCHIVE_AUDIT_PATH = (
    Path(__file__).resolve().parents[3]
    / "logs/production_cleanup_archive_audit_20260701.json"
)
PRODUCTION_SWITCH_ACCEPTANCE_REPORT_PATH = (
    Path(__file__).resolve().parents[3]
    / "logs/production_switch_acceptance_report_20260701.json"
)
PRODUCTION_SWITCH_FULL_AUDIT_PATH = (
    Path(__file__).resolve().parents[3]
    / "logs/production_switch_full_audit_20260701.json"
)
PRODUCTION_SWITCH_HANDOFF_SUMMARY_PATH = (
    Path(__file__).resolve().parents[3]
    / "logs/production_switch_handoff_summary_20260701.md"
)
PRODUCTION_SWITCH_COMPLETION_AUDIT_PATH = (
    Path(__file__).resolve().parents[3]
    / "logs/production_switch_completion_audit_20260701.json"
)
PRODUCTION_SWITCH_POST_READY_RETRY_PATH = (
    Path(__file__).resolve().parents[3]
    / "logs/production_switch_post_ready_retry_20260701.json"
)


def build_production_switch_full_audit(**kwargs):
    from scripts.production_switch_full_audit import build_full_audit_from_preflight

    return build_full_audit_from_preflight(**kwargs)


def build_production_switch_completion_audit(**kwargs):
    from scripts.production_switch_completion_audit import build_completion_audit_from_full_audit

    return build_completion_audit_from_full_audit(**kwargs)


def build_production_switch_handoff_summary(**kwargs):
    from scripts.production_switch_handoff_summary import build_summary_from_full_audit

    return build_summary_from_full_audit(**kwargs)


def build_production_switch_post_ready_retry(**kwargs):
    from scripts.production_switch_post_ready_retry import build_post_ready_retry

    return build_post_ready_retry(**kwargs)


def build_production_switch_drill_audit(**kwargs):
    from scripts.production_switch_drill_audit import build_audit_from_preflight

    return build_audit_from_preflight(**kwargs)


def _current_research_combo_candidate() -> dict[str, object]:
    current = _current_research_combo_candidate_from_audit()
    if current:
        return current
    return _legacy_current_research_combo_candidate()


def _current_research_combo_candidate_from_audit() -> dict[str, object] | None:
    path = CURRENT_RESEARCH_COMBO_AUDIT_PATH
    if not path.exists():
        return None
    try:
        artifact = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if artifact.get("artifact_type") != "DAILY_PLAN_RESEARCH_PREVIEW_EXECUTION_AUDIT":
        return None
    main = artifact.get("replacement_research_trial_candidate") or {}
    if main.get("candidate_key") != "trend_ex_cyclical_combo_primary_150_90_v1":
        return None
    candidates = list(artifact.get("replacement_research_trial_candidates") or [])
    backup = next(
        (
            item
            for item in candidates
            if item.get("candidate_key") == "trend_ex_cyclical_combo_mitigation_157_90_v1"
        ),
        None,
    )
    boundaries = _research_combo_paper_boundaries()
    pivot = _current_research_combo_pivot_audit()
    active = main
    superseded: dict[str, object] | None = None
    rollback_candidates: list[dict[str, object]] = []
    decision_status = "TRIAL_NOT_FORMAL_FORWARD"
    decision_action = "KEEP_VISIBLE_AND_AUDIT_CONCENTRATION_OR_SWITCH_TO_BACKUP"
    promotion_blocker = "CONCENTRATION_REVIEW_REQUIRED"
    pivot_audit_artifact: str | None = None
    if pivot and isinstance(pivot.get("active_candidate"), dict):
        active = pivot.get("active_candidate") or main
        superseded_candidate = pivot.get("superseded_candidate")
        if isinstance(superseded_candidate, dict):
            superseded = superseded_candidate
        raw_rollback = pivot.get("rollback_candidates") or []
        if isinstance(raw_rollback, list):
            rollback_candidates = [item for item in raw_rollback if isinstance(item, dict)]
        pivot_audit_artifact = (
            str(CURRENT_RESEARCH_COMBO_CONTEXT_PIVOT_AUDIT_PATH)
            if pivot.get("artifact") == "TREND_EX_CYCLICAL_156_89_CONTEXT_PIVOT_AUDIT"
            else str(CURRENT_RESEARCH_COMBO_PIVOT_AUDIT_PATH)
        )
        decision = pivot.get("decision") or {}
        decision_status = str(decision.get("status") or "SWITCH_TO_RESEARCH_PAPER_ONLY_CANDIDATE")
        decision_action = str(
            decision.get("primary_action")
            or "SHOW_PIVOT_ACTIVE_AS_CURRENT_AND_KEEP_ROLLBACK_EVIDENCE"
        )
        promotion_blocker = "PAPER_COMBO_REVIEW_REQUIRED"
    elif pivot and pivot.get("active_candidate_key") == "trend_ex_cyclical_combo_mitigation_157_90_v1":
        active = backup or main
        superseded = main
        pivot_audit_artifact = str(CURRENT_RESEARCH_COMBO_PIVOT_AUDIT_PATH)
        decision = pivot.get("decision") or {}
        decision_status = str(decision.get("status") or "SWITCH_TO_BACKUP_RISK_MITIGATION_RESEARCH_PAPER_ONLY")
        decision_action = str(
            decision.get("primary_action")
            or "SHOW_BACKUP_AS_CURRENT_RESEARCH_COMBO_AND_KEEP_PRIMARY_AS_SUPERSEDED_EVIDENCE"
        )
        promotion_blocker = "PRIMARY_CONCENTRATION_REVIEW_REQUIRED"
    legacy = _legacy_current_research_combo_candidate()
    archived_research_candidates = [
        _archived_research_candidate(item, rank)
        for rank, item in enumerate(_unique_candidate_dicts([superseded, backup, *rollback_candidates]), start=1)
    ]
    current = {
        "status": "PRODUCTION_CANDIDATE_GATED",
        "candidate_key": active.get("candidate_key"),
        "strategy_key": active.get("strategy_key"),
        "candidate_type": active.get("candidate_type"),
        "launch_scope": active.get("launch_scope") or "RESEARCH_PAPER_ONLY",
        "operating_mode": _trading_operating_mode(),
        "production_candidate": True,
        "production_ready": False,
        "production_promotion_gate": _research_combo_production_promotion_gate(active),
        "source": "DAILY_PLAN_RESEARCH_PIVOT_AUDIT" if pivot_audit_artifact else "DAILY_PLAN_RESEARCH_PREVIEW_AUDIT",
        "audit_artifact": str(path),
        "pivot_audit_artifact": pivot_audit_artifact,
        "signal_date": artifact.get("signal_date"),
        "trade_date": artifact.get("trade_date"),
        "recommended_research_slots": active.get("recommended_research_slots"),
        "max_research_slots": active.get("max_research_slots"),
        "metrics": active.get("metrics") or {},
        "slot_review": active.get("slot_review") or {},
        "concentration_warning": active.get("concentration_warning") or {},
        "historical_evidence": active.get("historical_evidence") or {},
        "failure_conditions": active.get("failure_conditions") or [],
        "blockers": active.get("blockers") or [],
        "review_flags": active.get("review_flags") or [],
        "evidence_artifacts": active.get("evidence_artifacts") or [],
        "paper_review_plan": {
            **(active.get("paper_review_plan") or {}),
            "creates_outcome": False,
            "counts_as_formal_forward": False,
        },
        "backup_candidate": backup,
        "superseded_candidate": superseded,
        "rollback_candidates": rollback_candidates,
        "archived_research_candidates": archived_research_candidates,
        "hidden_from_primary_production_flow": [
            item.get("candidate_key")
            for item in archived_research_candidates
            if item.get("candidate_key")
        ],
        "candidate_list": candidates[:6],
        "formal_daily_plan_slots": {
            "selected_stock_slots": artifact.get("selected_stock_slots") or 0,
            "cash_reserve_slots": artifact.get("cash_reserve_slots") or 0,
            "target_slots": artifact.get("target_slots") or 0,
        },
        "decision": {
            "status": "PRODUCTION_CANDIDATE_GATED",
            "previous_research_status": decision_status,
            "primary_action": "USE_AS_PRODUCTION_CANDIDATE_ONLY_AFTER_FORMAL_GATE_AND_MANUAL_CONFIRMATION",
            "previous_primary_action": decision_action,
            "promotion_blocker": promotion_blocker,
            **boundaries,
        },
        "pivot_audit": {
            "status": (pivot.get("decision") or {}).get("status"),
            "primary_action": (pivot.get("decision") or {}).get("primary_action"),
            "comparison": pivot.get("comparison") or {},
            "remove_one_comparison": pivot.get("remove_one_comparison") or {},
            "context_comparison": pivot.get("context_comparison") or {},
            "backup_improvements": pivot.get("backup_improvements") or [],
            "backup_regressions": (pivot.get("decision") or {}).get("backup_regressions") or [],
            "remove_one_improvements": pivot.get("remove_one_improvements") or [],
            "remove_one_regressions": (pivot.get("decision") or {}).get("remove_one_regressions") or [],
            "context_improvements": pivot.get("context_improvements") or [],
            "context_regressions": (pivot.get("decision") or {}).get("context_regressions") or [],
        } if pivot else None,
        "legacy_candidate": legacy,
        **boundaries,
        "note": "系统已切到生产候选审计口径；该组合是当前最强正式化候选，但未通过正式前向/人工审核前不可交易、不创建持仓、不下单。",
    }
    if superseded:
        current["rollback_plan"] = {
            "status": "SUPERSEDED_CANDIDATE_ARCHIVED",
            "candidate_key": superseded.get("candidate_key"),
            "rollback_condition": "backup_combo_level_review_regresses_or_stronger_combo_replaces_it",
            **boundaries,
        }
    return current


def _trading_operating_mode() -> str:
    return str(get_settings().trading_operating_mode or "production_candidate_gated").upper()


def _unique_candidate_dicts(candidates: list[object]) -> list[dict[str, object]]:
    seen: set[str] = set()
    unique: list[dict[str, object]] = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        key = str(candidate.get("candidate_key") or "")
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(candidate)
    return unique


def _research_combo_paper_boundaries() -> dict[str, bool]:
    return {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "full_slot_restore_supported": False,
    }


def _strategy_workbench_combo_label(candidate_key: object) -> str:
    key = str(candidate_key or "")
    labels = {
        "trend_ex_cyclical_combo_context_source_163_93_v1": "趋势轮动 163/93 生产候选",
        "trend_ex_cyclical_combo_mitigation_157_90_v1": "趋势轮动 157/90 风险缓解备选",
        "trend_ex_cyclical_combo_remove_one_156_89_v1": "趋势轮动 156/89 分散化旧证据",
        "trend_ex_cyclical_combo_primary_150_90_v1": "趋势轮动 150/90 旧主线证据",
    }
    if key in labels:
        return labels[key]
    if not key:
        return "当前生产候选"
    return key.replace("trend_ex_cyclical_combo_", "趋势轮动 ").replace("_v1", "").replace("_", " ")


def _strategy_workbench_metric_snapshot(candidate: dict[str, object]) -> dict[str, object]:
    slot_review = candidate.get("slot_review") or {}
    if not isinstance(slot_review, dict):
        slot_review = {}
    metrics = candidate.get("metrics") or slot_review.get("metrics") or {}
    if not isinstance(metrics, dict):
        return {}
    keys = [
        "selected_sample_count",
        "sample_count",
        "signal_date_count",
        "managed_win_rate",
        "managed_average_return",
        "average_date_return",
        "worst_date_return",
        "worst_mae",
        "average_return_20d",
    ]
    return {key: metrics.get(key) for key in keys if key in metrics}


def _strategy_workbench_compact_candidate(candidate: object) -> dict[str, object]:
    if not isinstance(candidate, dict):
        return {}
    slot_review = candidate.get("slot_review") or {}
    if not isinstance(slot_review, dict):
        slot_review = {}
    production_gate = candidate.get("production_promotion_gate") or {}
    if not isinstance(production_gate, dict):
        production_gate = {}
    concentration = candidate.get("concentration_warning") or slot_review.get("concentration_warning") or {}
    if not isinstance(concentration, dict):
        concentration = {}
    paper_review_plan = candidate.get("paper_review_plan") or {}
    if not isinstance(paper_review_plan, dict):
        paper_review_plan = {}
    decision = candidate.get("decision") or {}
    if not isinstance(decision, dict):
        decision = {}
    compact = {
        "status": candidate.get("status"),
        "candidate_key": candidate.get("candidate_key"),
        "strategy_key": candidate.get("strategy_key"),
        "label": candidate.get("label") or _strategy_workbench_combo_label(candidate.get("candidate_key")),
        "launch_scope": candidate.get("launch_scope"),
        "operating_mode": candidate.get("operating_mode"),
        "production_candidate": bool(candidate.get("production_candidate")),
        "production_ready": bool(candidate.get("production_ready")),
        "production_promotion_gate": {
            key: production_gate.get(key)
            for key in [
                "status",
                "can_trade",
                "can_create_position",
                "can_place_order",
                "required_next_action",
                "minimum_mature_samples",
                "target_mature_samples",
                "selected_sample_count",
                "signal_date_count",
            ]
            if key in production_gate
        },
        "source": candidate.get("source"),
        "audit_artifact": candidate.get("audit_artifact"),
        "signal_date": candidate.get("signal_date"),
        "trade_date": candidate.get("trade_date"),
        "recommended_research_slots": candidate.get("recommended_research_slots"),
        "max_research_slots": candidate.get("max_research_slots"),
        "metrics": _strategy_workbench_metric_snapshot(candidate),
        "concentration_warning": {
            key: concentration.get(key)
            for key in [
                "status",
                "max_year_share_pct",
                "max_year",
                "dates_with_two_trend_count",
                "review_required",
            ]
            if key in concentration
        },
        "failure_conditions": list(candidate.get("failure_conditions") or [])[:4],
        "blockers": list(candidate.get("blockers") or [])[:4],
        "review_flags": list(candidate.get("review_flags") or [])[:4],
        "paper_review_plan": {
            "expected_review_date": paper_review_plan.get("expected_review_date"),
            "source": paper_review_plan.get("source"),
            "creates_outcome": False,
            "counts_as_formal_forward": False,
        },
        "formal_daily_plan_slots": candidate.get("formal_daily_plan_slots") or {},
        "decision": {
            key: decision.get(key)
            for key in [
                "status",
                "primary_action",
                "promotion_blocker",
                "safe_to_trade",
                "forward_validation_eligible",
            ]
            if key in decision
        },
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "note": candidate.get("note"),
    }
    return {key: value for key, value in compact.items() if value not in (None, {}, [])}


def _research_combo_production_promotion_gate(active: dict[str, object]) -> dict[str, object]:
    metrics = active.get("metrics") or {}
    blockers = sorted(set((active.get("blockers") or []) + (active.get("review_flags") or [])))
    hard_checks = {
        "historical_combo_evidence_present": bool(metrics),
        "paper_combo_review_cleared": "PAPER_COMBO_REVIEW_REQUIRED" not in blockers,
        "left_tail_review_cleared": "LEFT_TAIL_REVIEW_REQUIRED" not in blockers,
        "concentration_review_cleared": not any("CONCENTRATION" in str(item) for item in blockers),
        "formal_forward_ready": False,
        "manual_review_approved": False,
        "auto_order_disabled": True,
    }
    return {
        "status": "BLOCKED_FORMAL_GATE",
        "can_trade": False,
        "can_create_position": False,
        "can_place_order": False,
        "hard_checks": hard_checks,
        "blockers": [key for key, passed in hard_checks.items() if not passed],
        "evidence_blockers": blockers,
        "required_next_action": "RUN_DAILY_PLAN_AND_MANUALLY_CONFIRM_ONLY_AFTER_FORMAL_GATE_PASSES",
        "note": "生产切换不等于伪造正式证据；真实持仓仍只来自用户确认成交。",
    }


def _production_switch_preflight_payload(
    db: Session,
    trade_date: date | None = None,
    plan: dict[str, object] | None = None,
    current: dict[str, object] | None = None,
    target: date | None = None,
) -> dict[str, object]:
    target = target if isinstance(target, date) else (trade_date if isinstance(trade_date, date) else _default_daily_plan_trade_date(db))
    plan = plan if isinstance(plan, dict) else DailyPlanService(db).get(target)
    current = current if isinstance(current, dict) else _current_research_combo_candidate()
    promotion_gate = current.get("production_promotion_gate") or {}
    hard_checks = promotion_gate.get("hard_checks") or {}
    recommendations = list(plan.get("recommendations") or [])
    confirmable_recommendations = [
        item
        for item in recommendations
        if ((item.get("real_trade_gate") or {}).get("can_confirm_buy") is True)
    ]
    archived = list(current.get("archived_research_candidates") or [])
    cleanup_items = [_production_cleanup_item(item) for item in archived]
    promotion_requirements = _production_promotion_requirement_items(
        hard_checks=hard_checks,
        confirmable_count=len(confirmable_recommendations),
        promotion_gate=promotion_gate,
    )
    formal_switch_ready = (
        bool(current.get("production_candidate"))
        and bool(current.get("production_ready"))
        and bool(promotion_gate.get("can_trade"))
        and bool(promotion_gate.get("can_create_position"))
        and bool(promotion_gate.get("can_place_order"))
        and all(bool(value) for value in hard_checks.values())
    )
    status = "READY_FOR_MANUAL_REAL_TRADE_CONFIRMATION" if formal_switch_ready else "BLOCKED_FORMAL_PRODUCTION_SWITCH"
    reason_codes = list(promotion_gate.get("blockers") or [])
    if not current.get("production_ready"):
        reason_codes.append("PRODUCTION_READY_FALSE")
    if not confirmable_recommendations:
        reason_codes.append("NO_FORMALLY_CONFIRMABLE_DAILY_PLAN_RECOMMENDATION")
    reason_codes = sorted({str(item) for item in reason_codes if item})
    unsafe_open_flags = {
        "formal_trading_enabled": bool(promotion_gate.get("can_trade")),
        "can_create_position": bool(promotion_gate.get("can_create_position")),
        "can_place_order": bool(promotion_gate.get("can_place_order")),
    }
    production_switch_drill = {
        "status": "READY_FOR_MANUAL_FORMAL_CONFIRMATION" if formal_switch_ready else "BLOCKED_FORMAL_SWITCH",
        "trade_date": target.isoformat() if hasattr(target, "isoformat") else target,
        "artifact_path": "logs/production_switch_drill_audit_20260701.json",
        "source_endpoint": "GET /api/production-switch/preflight",
        "formal_switch_ready": formal_switch_ready,
        "current_candidate_key": current.get("candidate_key"),
        "user_confirmable_count": len(confirmable_recommendations),
        "formally_confirmable_count": len(confirmable_recommendations),
        "recommendation_count": len(recommendations),
        "archived_cleanup_count": len(cleanup_items),
        "delete_allowed_count": sum(1 for item in cleanup_items if bool(item.get("delete_allowed"))),
        "unsafe_open_flags": unsafe_open_flags,
        "all_trade_actions_blocked": not any(unsafe_open_flags.values()),
        "creates_order_or_position": False,
        "note": "生产切换演练只读取预检链路，不连接券商、不自动下单、不创建持仓。",
    }
    formal_forward_gap = _formal_forward_gap_from_due_mature_audit()
    blocked_reason_codes = sorted(
        {
            str((item.get("real_trade_gate") or {}).get("reason_code") or "REAL_TRADE_GATE_MISSING")
            for item in recommendations
            if ((item.get("real_trade_gate") or {}).get("can_confirm_buy") is not True)
        }
    )
    if not formal_switch_ready and not blocked_reason_codes:
        blocked_reason_codes = sorted(reason_codes or ["FORMAL_FORWARD_GATE_BLOCKED"])
    real_trade_record_blocking = not formal_switch_ready or bool(blocked_reason_codes)
    real_trade_record_gate = {
        "gate_scope": "REAL_TRADE_CONFIRMATION_ONLY",
        "gate_role": "REAL_TRADE_RECORD_GATE",
        "selection_authority": "STRATEGY_COMBO",
        "candidate_selection_authority": "STRATEGY_COMBO",
        "execution_authority": "PORTFOLIO_CONFIRM_BUY_GATE",
        "record_authority": "USER_MANUAL_REAL_FILL",
        "affects_candidate_selection": False,
        "selection_blocking": False,
        "candidate_visibility_blocking": False,
        "blocks_recommendation": False,
        "blocks_candidate_selection": False,
        "blocks_candidate_visibility": False,
        "visibility_decision_source": "STRATEGY_COMBO",
        "manual_confirmation_blocking": real_trade_record_blocking,
        "real_trade_record_blocking": real_trade_record_blocking,
        "position_creation_blocking": real_trade_record_blocking,
        "note": "策略组合决定候选是否进入 Daily Plan；生产切换未就绪时，预检整体阻断真实成交记录和真实建仓。",
        "selection_note": "不拦截荐股、不改变候选排序、不隐藏组合选出的候选。",
        "record_note": "不连接券商、不自动下单；真实持仓只来自用户填写的真实成交细节。",
        "recommendation_count": len(recommendations),
        "user_confirmable_count": len(confirmable_recommendations),
        "formally_confirmable_count": len(confirmable_recommendations),
        "blocked_count": len(blocked_reason_codes),
        "blocked_reason_codes": blocked_reason_codes,
    }
    payload = {
        "status": status,
        "requested_mode": "PRODUCTION_REAL_TRADING",
        "effective_mode": current.get("operating_mode") or _trading_operating_mode(),
        "trade_date": target.isoformat() if hasattr(target, "isoformat") else target,
        "formal_switch_ready": formal_switch_ready,
        "production_candidate_ready": bool(current.get("production_candidate")),
        "production_ready": bool(current.get("production_ready")),
        "formal_trading_enabled": bool(promotion_gate.get("can_trade")),
        "can_create_position": bool(promotion_gate.get("can_create_position")),
        "can_place_order": bool(promotion_gate.get("can_place_order")),
        "primary_candidate": {
            "candidate_key": current.get("candidate_key"),
            "status": current.get("status"),
            "launch_scope": current.get("launch_scope"),
            "metrics": current.get("metrics") or {},
            "audit_artifact": current.get("audit_artifact"),
            "pivot_audit_artifact": current.get("pivot_audit_artifact"),
            "safe_to_trade": bool(current.get("safe_to_trade")),
            "forward_validation_eligible": bool(current.get("forward_validation_eligible")),
        },
        "promotion_gate": promotion_gate,
        "promotion_requirements": promotion_requirements,
        "production_switch_drill": production_switch_drill,
        "formal_forward_gap": formal_forward_gap,
        "production_switch_full_audit": _production_switch_full_audit_summary(),
        "production_switch_handoff_summary": _production_switch_handoff_summary_status(),
        "production_switch_completion_audit": _production_switch_completion_audit_status(),
        "production_switch_post_ready_retry": _production_switch_post_ready_retry_status(),
        "real_trade_record_gate": real_trade_record_gate,
        "daily_plan_confirmation_gate": real_trade_record_gate,
        "cleanup_plan": {
            "status": "ARCHIVE_ONLY_NO_PHYSICAL_DELETE",
            "archived_research_candidate_count": len(archived),
            "archived_candidate_keys": [item.get("candidate_key") for item in archived if item.get("candidate_key")],
            "items": cleanup_items,
            "delete_disallowed_reason": "旧组合和坏收益组合是审计、回滚和反证证据；只能从主生产流隐藏或归档，不能物理删除或改写。",
        },
        "test_plan": {
            "status": "PRODUCTION_CANDIDATE_PREFLIGHT_COMPLETE",
            "checks": [
                "Daily Plan 可读取当前生产候选",
                "promotion_gate 明确阻断正式交易",
                "real_trade_gate 逐条控制真实成交确认和真实建仓记录，不参与策略组合选股或候选可见性",
                "旧组合进入归档清单而非主生产流",
            ],
        },
        "operation_actions": {
            "recommended": {
                "key": "generate_full_audit_bundle",
                "label": "生成总审计包",
                "endpoint": "POST /api/production-switch/full-audit",
                "purpose": "一键生成生产切换完整审计，覆盖预检、演练、验收、前向缺口和清理证据。",
                "rank": 1,
            },
            "secondary": [
                {
                    "key": "refresh_preflight",
                    "label": "刷新预检",
                    "endpoint": "GET /api/production-switch/preflight",
                    "purpose": "只刷新页面状态，不写留档。",
                },
                {
                    "key": "record_acceptance_report",
                    "label": "验收留档",
                    "endpoint": "POST /api/production-switch/acceptance/report",
                    "purpose": "单独生成验收报告；通常已包含在总审计包内。",
                },
                {
                    "key": "write_handoff_summary",
                    "label": "交接摘要",
                    "endpoint": "POST /api/production-switch/handoff/summary",
                    "purpose": "生成小白可读的生产切换 Markdown 摘要；通常在总审计包之后使用。",
                },
                {
                    "key": "record_completion_audit",
                    "label": "完成度审计",
                    "endpoint": "POST /api/production-switch/completion/audit",
                    "purpose": "按原始上线目标逐条验收，标记已通过、部分完成和阻断项。",
                },
                {
                    "key": "record_drill",
                    "label": "生成演练留档",
                    "endpoint": "POST /api/production-switch/drill",
                    "purpose": "单独生成切换演练；通常已包含在总审计包内。",
                },
                {
                    "key": "refresh_formal_forward_gap",
                    "label": "后置重试留档",
                    "endpoint": "POST /api/production-switch/formal-forward-gap/refresh",
                    "purpose": "日线可用后重跑前向缺口、due mature、总审计和完成度审计；当前不会开放真实交易。",
                },
                {
                    "key": "archive_cleanup",
                    "label": "归档留档",
                    "endpoint": "POST /api/production-switch/cleanup/archive",
                    "purpose": "单独记录旧组合归档；通常已在总审计包中摘要呈现。",
                },
            ],
        },
        "reason_codes": reason_codes,
        "next_action": (
            "ALLOW_USER_CONFIRMED_REAL_POSITION_ONLY_FOR_FORMALLY_CONFIRMABLE_DAILY_PLAN_ROWS"
            if formal_switch_ready
            else "KEEP_PRODUCTION_CANDIDATE_GATED_AND_COLLECT_FORMAL_FORWARD_EVIDENCE"
        ),
        "beginner_safe_note": "系统已进入生产候选预检；当前不会自动下单，也不会把纸面研究组合改名成正式可交易策略。",
    }
    payload["production_switch_acceptance"] = _production_switch_acceptance_report(payload)
    payload["production_switch_goal_matrix"] = _production_switch_goal_matrix(payload)
    return payload


def _production_switch_goal_matrix(preflight: dict[str, object]) -> dict[str, object]:
    primary = preflight.get("primary_candidate") or {}
    cleanup_plan = preflight.get("cleanup_plan") or {}
    real_trade_record_gate = preflight.get("real_trade_record_gate") or preflight.get("daily_plan_confirmation_gate") or {}
    formal_forward_gap = preflight.get("formal_forward_gap") or {}
    acceptance = preflight.get("production_switch_acceptance") or {}
    acceptance_passed = {
        str(item.get("key"))
        for item in list(acceptance.get("checklist") or [])
        if item.get("passed") is True
    }
    real_trade_open = (
        bool(preflight.get("formal_switch_ready"))
        and bool(preflight.get("formal_trading_enabled"))
        and bool(preflight.get("can_create_position"))
        and bool(preflight.get("can_place_order"))
        and int(real_trade_record_gate.get("formally_confirmable_count") or 0) > 0
    )
    matrix = [
        {
            "key": "force_formal_real_trading",
            "label": "从今天进入真实交易",
            "status": "PASSED" if real_trade_open else "BLOCKED",
            "can_proceed": real_trade_open,
            "evidence": {
                "formal_switch_ready": bool(preflight.get("formal_switch_ready")),
                "formally_confirmable_count": int(real_trade_record_gate.get("formally_confirmable_count") or 0),
                "formal_forward_status": formal_forward_gap.get("status"),
            },
            "blocker": None if real_trade_open else "FORMAL_FORWARD_AND_CONFIRMABLE_DAILY_PLAN_ROWS_MISSING",
            "next_action": (
                "允许用户对正式可确认 Daily Plan 行记录真实成交"
                if real_trade_open
                else "继续收集正式前向样本和人工审核证据，当前不开放真实成交记录"
            ),
        },
        {
            "key": "promote_current_combo",
            "label": "强势切换为正式策略组合",
            "status": "PASSED" if bool(preflight.get("production_ready")) else "BLOCKED",
            "can_proceed": bool(preflight.get("production_ready")),
            "evidence": {
                "candidate_key": primary.get("candidate_key"),
                "launch_scope": primary.get("launch_scope"),
                "safe_to_trade": bool(primary.get("safe_to_trade")),
                "forward_validation_eligible": bool(primary.get("forward_validation_eligible")),
            },
            "blocker": None if bool(preflight.get("production_ready")) else "CURRENT_COMBO_REMAINS_RESEARCH_PAPER_ONLY",
            "next_action": "保留为生产候选并等待 formal gate 通过",
        },
        {
            "key": "archive_old_combos",
            "label": "旧组合移出主生产流",
            "status": "PASSED" if "old_combos_archived_no_delete" in acceptance_passed else "BLOCKED",
            "can_proceed": "old_combos_archived_no_delete" in acceptance_passed,
            "evidence": {
                "cleanup_status": cleanup_plan.get("status"),
                "archived_research_candidate_count": cleanup_plan.get("archived_research_candidate_count") or 0,
            },
            "blocker": None if "old_combos_archived_no_delete" in acceptance_passed else "OLD_COMBO_ARCHIVE_NOT_VERIFIED",
            "next_action": "旧组合仅归档隐藏，继续保留回滚与反证证据",
        },
        {
            "key": "delete_bad_combos",
            "label": "删除收益差组合",
            "status": "BLOCKED",
            "can_proceed": False,
            "evidence": {
                "delete_allowed_count": acceptance.get("cleanup_delete_allowed_count") or 0,
                "delete_policy": cleanup_plan.get("status"),
            },
            "blocker": "AUDIT_ROLLBACK_AND_NEGATIVE_EVIDENCE_MUST_BE_RETAINED",
            "next_action": "只能从主流隐藏或归档，不能物理删除研究证据",
        },
        {
            "key": "cleanup_redundant_links",
            "label": "整理冗余链路",
            "status": "PASSED" if "daily_plan_default_preflight_decoupled" in acceptance_passed else "BLOCKED",
            "can_proceed": "daily_plan_default_preflight_decoupled" in acceptance_passed,
            "evidence": {
                "daily_plan_embeds_preflight": False,
                "standalone_preflight_endpoint": "GET /api/production-switch/preflight",
                "recommended_action": ((preflight.get("operation_actions") or {}).get("recommended") or {}).get("key"),
            },
            "blocker": None if "daily_plan_default_preflight_decoupled" in acceptance_passed else "DAILY_PLAN_PREFLIGHT_STILL_ON_DEFAULT_PATH",
            "next_action": "Daily Plan 默认保持轻量；生产切换预检通过独立接口和脚本按需执行",
        },
        {
            "key": "disable_safety_production_switch_rules",
            "label": "禁用安全生产切换规则",
            "status": "BLOCKED",
            "can_proceed": False,
            "evidence": {
                "broker_connection_attempted": False,
                "auto_order_attempted": False,
                "creates_order_or_position": False,
                "formal_forward_counts_from_research": False,
            },
            "blocker": "NO_BROKER_NO_AUTO_ORDER_NO_EVIDENCE_RELABEL_BOUNDARY",
            "next_action": "保留执行闸门；策略组合只负责选股可见，不负责绕过真实成交证据",
        },
    ]
    blocked = [item for item in matrix if item["status"] == "BLOCKED"]
    passed = [item for item in matrix if item["status"] == "PASSED"]
    return {
        "status": "REAL_TRADING_BLOCKED_GOAL_PARTIALLY_COMPLETE" if blocked else "REAL_TRADING_GOAL_READY",
        "passed_count": len(passed),
        "blocked_count": len(blocked),
        "total": len(matrix),
        "can_real_trade": real_trade_open,
        "items": matrix,
        "blocked_keys": [item["key"] for item in blocked],
        "next_action": (
            "正式实盘仍缺 formal-forward 和可确认 Daily Plan 行；继续生产候选预检和正式前向采样。"
            if blocked
            else "可进入用户确认的真实成交记录流程。"
        ),
    }


def _production_switch_full_audit_summary() -> dict[str, object]:
    path = PRODUCTION_SWITCH_FULL_AUDIT_PATH
    if not path.exists():
        return {}
    try:
        artifact = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {
            "status": "FULL_AUDIT_UNREADABLE",
            "artifacts": {"full_audit": str(path)},
        }
    return {
        "artifact": artifact.get("artifact"),
        "trade_date": artifact.get("trade_date"),
        "status": artifact.get("status"),
        "candidate_key": artifact.get("candidate_key"),
        "formal_switch_ready": bool(artifact.get("formal_switch_ready")),
        "blocked_keys": artifact.get("blocked_keys") or [],
        "summary": artifact.get("summary") or {},
        "safety_assertions": artifact.get("safety_assertions") or {},
        "artifacts": artifact.get("artifacts") or {"full_audit": str(path)},
        "next_action": artifact.get("next_action"),
        "beginner_summary": artifact.get("beginner_summary"),
    }


def _production_switch_handoff_summary_status() -> dict[str, object]:
    path = PRODUCTION_SWITCH_HANDOFF_SUMMARY_PATH
    if not path.exists():
        return {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {
            "status": "HANDOFF_SUMMARY_UNREADABLE",
            "artifact_path": str(path),
        }
    lines = text.splitlines()
    return {
        "status": "HANDOFF_SUMMARY_AVAILABLE",
        "artifact_path": str(path),
        "line_count": len(lines),
        "summary_preview": lines[:12],
    }


def _production_switch_completion_audit_status() -> dict[str, object]:
    path = PRODUCTION_SWITCH_COMPLETION_AUDIT_PATH
    if not path.exists():
        return {}
    try:
        artifact = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {
            "status": "COMPLETION_AUDIT_UNREADABLE",
            "artifact_path": str(path),
        }
    items = list(artifact.get("items") or [])
    blocked_keys = list(artifact.get("blocked_keys") or [])
    if not blocked_keys:
        blocked_keys = [
            str(item.get("key"))
            for item in items
            if item.get("key") and str(item.get("status")) == "BLOCKED"
        ]
    return {
        "artifact": artifact.get("artifact"),
        "status": artifact.get("status"),
        "artifact_path": str(path),
        "trade_date": artifact.get("trade_date"),
        "can_real_trade": bool(artifact.get("can_real_trade")),
        "completion_ratio": artifact.get("completion_ratio") or {},
        "blocked_keys": blocked_keys,
        "current_candidate_key": artifact.get("current_candidate_key"),
    }


def _production_switch_post_ready_retry_status() -> dict[str, object]:
    path = PRODUCTION_SWITCH_POST_READY_RETRY_PATH
    if not path.exists():
        return {}
    try:
        artifact = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {
            "status": "POST_READY_RETRY_UNREADABLE",
            "artifact_path": str(path),
        }
    return {
        "status": artifact.get("status") or "POST_READY_RETRY_AVAILABLE",
        "artifact_path": str(path),
        "through_date": artifact.get("through_date"),
        "gap_probe_status": artifact.get("gap_probe_status"),
        "daily_bar_availability": artifact.get("daily_bar_availability") or {},
        "retry_plan": artifact.get("retry_plan") or {},
        "matured_due_count": artifact.get("matured_due_count") or 0,
        "pending_due_count": artifact.get("pending_due_count") or 0,
        "formal_switch_ready": bool(artifact.get("formal_switch_ready")),
        "can_real_trade": bool(artifact.get("can_real_trade")),
        "completion_status": artifact.get("completion_status"),
        "completion_blocked_keys": artifact.get("completion_blocked_keys") or [],
        "artifacts": artifact.get("artifacts") or {"post_ready_retry": str(path)},
        "next_action": artifact.get("next_action"),
    }


def _formal_forward_gap_from_due_mature_audit() -> dict[str, object]:
    path = LATEST_RESEARCH_DUE_MATURE_AUDIT_PATH
    if not path.exists():
        return {
            "status": "NO_DUE_MATURE_AUDIT",
            "artifact_path": str(path),
            "research_only": True,
            "counts_as_formal_forward": False,
            "message": "尚未生成到期研究样本成熟审计。",
        }
    try:
        artifact = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {
            "status": "DUE_MATURE_AUDIT_UNREADABLE",
            "artifact_path": str(path),
            "research_only": True,
            "counts_as_formal_forward": False,
            "message": "到期研究样本成熟审计无法读取。",
        }
    summary = artifact.get("summary") or {}
    after_rows = list(artifact.get("after_due_outcomes") or [])
    status_counts = summary.get("after_status_counts") or {}
    return {
        "status": "FORMAL_FORWARD_STILL_MISSING",
        "artifact_path": str(path),
        "gap_probe": _production_switch_formal_forward_gap_probe_status(),
        "through_date": artifact.get("through_date"),
        "execute": bool(artifact.get("execute")),
        "before_due_count": artifact.get("before_due_count") or 0,
        "after_remaining_due_count": artifact.get("after_remaining_due_count") or 0,
        "matured_due_count": summary.get("matured_due_count") or 0,
        "pending_due_count": int(status_counts.get("PENDING") or 0),
        "mature_result_updated": ((artifact.get("mature_result") or {}).get("updated")),
        "forward_gate": (artifact.get("mature_result") or {}).get("forward_gate") or {},
        "research_only": True,
        "counts_as_formal_forward": False,
        "sample_preview": [
            {
                "symbol": row.get("symbol"),
                "name": row.get("name"),
                "research_sleeve": row.get("research_sleeve"),
                "maturity_status": row.get("maturity_status"),
                "managed_exit_reason": row.get("managed_exit_reason"),
                "managed_return": row.get("managed_return"),
                "managed_holding_days": row.get("managed_holding_days"),
                "observation_count": row.get("observation_count"),
            }
            for row in after_rows[:4]
        ],
        "message": "到期研究样本已执行成熟审计，但仍未产生可计正式前向的成熟样本。",
    }


def _production_switch_formal_forward_gap_probe_status() -> dict[str, object]:
    path = PRODUCTION_SWITCH_FORMAL_FORWARD_GAP_PROBE_PATH
    if not path.exists():
        return {}
    try:
        artifact = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {
            "status": "FORMAL_FORWARD_GAP_PROBE_UNREADABLE",
            "artifact_path": str(path),
        }
    remaining_gap = list(artifact.get("remaining_gap") or [])
    errors = list(artifact.get("errors") or [])
    backfill_result = artifact.get("backfill_result") if isinstance(artifact.get("backfill_result"), dict) else {}
    source_attempts = list(backfill_result.get("range_fallback_source_attempts") or [])
    attempted_sources = {
        str(attempt.get("source") or "")
        for item in source_attempts
        if isinstance(item, dict)
        for attempt in list(item.get("attempts") or [])
        if isinstance(attempt, dict)
    }
    all_known_sources_attempted = {"BAOSTOCK", "MOOTDX", "TICKFLOW"}.issubset(attempted_sources)
    return {
        "status": artifact.get("backfill_status") or "FORMAL_FORWARD_GAP_PROBE_AVAILABLE",
        "artifact_path": str(path),
        "through_date": artifact.get("through_date"),
        "execute_backfill": bool(artifact.get("execute_backfill")),
        "target_symbols": artifact.get("target_symbols") or [],
        "target_dates": artifact.get("target_dates") or [],
        "daily_bar_availability": artifact.get("daily_bar_availability") or {},
        "blockers": artifact.get("blockers") or [],
        "trade_observation_gap": artifact.get("trade_observation_gap") or {},
        "backfill_attempt": {
            "status": artifact.get("backfill_status"),
            "requested": backfill_result.get("requested") or 0,
            "completed": backfill_result.get("completed") or 0,
            "failed": backfill_result.get("failed") or 0,
            "inserted": backfill_result.get("inserted") or 0,
            "range_fallback_attempted": backfill_result.get("range_fallback_attempted") or 0,
            "range_fallback_completed": backfill_result.get("range_fallback_completed") or 0,
            "range_fallback_errors": list(backfill_result.get("range_fallback_errors") or [])[:3],
            "range_fallback_source_attempts": source_attempts[:3],
            "attempted_sources": sorted(source for source in attempted_sources if source),
            "all_known_sources_attempted": all_known_sources_attempted,
        },
        "error_count": len(errors),
        "error_preview": [
            {
                "symbol": item.get("symbol"),
                "error": item.get("error"),
            }
            for item in errors[:3]
            if isinstance(item, dict)
        ],
        "remaining_gap_count": len(remaining_gap),
        "remaining_gap_preview": [
            {
                "symbol": item.get("symbol"),
                "name": item.get("name"),
                "signal_date": item.get("signal_date"),
                "latest_symbol_date_after": item.get("latest_symbol_date_after"),
                "observation_count": item.get("observation_count"),
                "missing_observation_count": item.get("missing_observation_count"),
                "known_remaining_trade_date_count": item.get("known_remaining_trade_date_count"),
                "known_remaining_trade_dates": item.get("known_remaining_trade_dates") or [],
                "earliest_known_maturity_date": item.get("earliest_known_maturity_date"),
                "maturity_status": item.get("maturity_status"),
                "managed_exit_reason": item.get("managed_exit_reason"),
            }
            for item in remaining_gap[:4]
            if isinstance(item, dict)
        ],
        "action_checklist": [
            {
                "key": "repair_daily_bar_source",
                "label": "等待收盘日线"
                if (artifact.get("daily_bar_availability") or {}).get("status") == "INTRADAY_NOT_FINAL"
                else "确认交易日/数据源"
                if all_known_sources_attempted
                else "修复日线源",
                "status": "WAITING"
                if (artifact.get("daily_bar_availability") or {}).get("status") == "INTRADAY_NOT_FINAL"
                else "BLOCKED" if errors else "READY",
                "detail": "目标日是今天且日线尚未到保守发布时间，收盘后重试定向补数。"
                if (artifact.get("daily_bar_availability") or {}).get("status") == "INTRADAY_NOT_FINAL"
                else "三源均未返回目标日线；确认目标日是否真实交易日，或接入其他可用日线源。"
                if all_known_sources_attempted and errors
                else "当前定向补数失败，需先恢复行情源登录/可用性。"
                if errors
                else "行情源未报告错误，可继续执行缺口刷新。",
            },
            {
                "key": "refresh_target_bars",
                "label": "刷新目标日线",
                "status": "BLOCKED" if artifact.get("target_dates") else "READY",
                "detail": "目标缺口日期仍缺本地有效日线。"
                if artifact.get("target_dates")
                else "本地未发现目标日线日期缺口。",
            },
            {
                "key": "rerun_due_mature_audit",
                "label": "重跑成熟审计",
                "status": "BLOCKED" if remaining_gap else "READY",
                "detail": "仍有研究样本未满足有效交易日观察数。"
                if remaining_gap
                else "缺口已清空，可以重跑 due mature 审计。",
            },
        ],
        "next_action": artifact.get("next_action"),
        "research_only": True,
        "counts_as_formal_forward": False,
    }


def _production_switch_acceptance_report(preflight: dict[str, object]) -> dict[str, object]:
    primary = preflight.get("primary_candidate") or {}
    cleanup_plan = preflight.get("cleanup_plan") or {}
    cleanup_items = list(cleanup_plan.get("items") or [])
    formal_forward_gap = preflight.get("formal_forward_gap") or {}
    drill = preflight.get("production_switch_drill") or {}
    real_trade_record_gate = preflight.get("real_trade_record_gate") or preflight.get("daily_plan_confirmation_gate") or {}
    archived_count = int(cleanup_plan.get("archived_research_candidate_count") or 0)
    delete_allowed_count = sum(1 for item in cleanup_items if bool(item.get("delete_allowed")))
    formal_forward_ready = bool(formal_forward_gap.get("counts_as_formal_forward")) and int(
        formal_forward_gap.get("matured_due_count") or 0
    ) > 0
    trade_actions_enabled = (
        bool(preflight.get("formal_trading_enabled"))
        and bool(preflight.get("can_create_position"))
        and bool(preflight.get("can_place_order"))
        and int(real_trade_record_gate.get("formally_confirmable_count") or 0) > 0
    )
    checklist = [
        {
            "key": "current_candidate_connected",
            "label": "当前最强组合接入 Daily Plan",
            "passed": bool(preflight.get("production_candidate_ready")) and bool(primary.get("candidate_key")),
            "status": "PASSED" if bool(preflight.get("production_candidate_ready")) and bool(primary.get("candidate_key")) else "BLOCKED",
            "evidence_source": "production_switch_preflight.primary_candidate",
            "evidence": primary.get("candidate_key"),
            "next_action": "继续用 Daily Plan 展示当前候选；生产切换审计保留独立预检入口",
        },
        {
            "key": "research_only_boundary_enforced",
            "label": "纸面研究边界仍被执行",
            "passed": primary.get("launch_scope") == "RESEARCH_PAPER_ONLY"
            and not bool(primary.get("safe_to_trade"))
            and not bool(primary.get("forward_validation_eligible")),
            "status": "PASSED"
            if primary.get("launch_scope") == "RESEARCH_PAPER_ONLY"
            and not bool(primary.get("safe_to_trade"))
            and not bool(primary.get("forward_validation_eligible"))
            else "BLOCKED",
            "evidence_source": "primary_candidate.launch_scope/safe_to_trade/forward_validation_eligible",
            "evidence": primary.get("launch_scope"),
            "next_action": "正式前向和人工审核通过前不得改成可交易主策略",
        },
        {
            "key": "old_combos_archived_no_delete",
            "label": "旧组合已移出主流且可回滚",
            "passed": cleanup_plan.get("status") == "ARCHIVE_ONLY_NO_PHYSICAL_DELETE"
            and archived_count > 0
            and delete_allowed_count == 0,
            "status": "PASSED"
            if cleanup_plan.get("status") == "ARCHIVE_ONLY_NO_PHYSICAL_DELETE"
            and archived_count > 0
            and delete_allowed_count == 0
            else "BLOCKED",
            "evidence_source": "cleanup_plan.items",
            "evidence": f"{archived_count} archived / {delete_allowed_count} deletable",
            "next_action": "保留回滚和反证证据，不物理删除或改写研究记录",
        },
        {
            "key": "daily_plan_default_preflight_decoupled",
            "label": "Daily Plan 默认解耦生产预检",
            "passed": True,
            "status": "PASSED",
            "evidence_source": "GET /api/production-switch/preflight",
            "evidence": "standalone_preflight_only",
            "next_action": "Daily Plan 首屏不再嵌入预检；生产切换审计走独立接口/脚本",
        },
        {
            "key": "formal_forward_evidence_ready",
            "label": "正式前向证据可上线",
            "passed": formal_forward_ready,
            "status": "PASSED" if formal_forward_ready else "BLOCKED",
            "evidence_source": "formal_forward_gap",
            "evidence": formal_forward_gap.get("status"),
            "next_action": "等待真实正式前向样本；历史 replay / paper observation 不能替代",
        },
        {
            "key": "real_trade_record_gate_decoupled_from_selection",
            "label": "成交记录门禁不参与选股",
            "passed": real_trade_record_gate.get("blocks_candidate_selection") is False
            and real_trade_record_gate.get("blocks_candidate_visibility") is False
            and real_trade_record_gate.get("candidate_selection_authority") == "STRATEGY_COMBO",
            "status": "PASSED"
            if real_trade_record_gate.get("blocks_candidate_selection") is False
            and real_trade_record_gate.get("blocks_candidate_visibility") is False
            and real_trade_record_gate.get("candidate_selection_authority") == "STRATEGY_COMBO"
            else "BLOCKED",
            "evidence_source": "real_trade_record_gate",
            "evidence": {
                "candidate_selection_authority": real_trade_record_gate.get("candidate_selection_authority"),
                "record_authority": real_trade_record_gate.get("record_authority"),
                "blocks_candidate_selection": real_trade_record_gate.get("blocks_candidate_selection"),
                "blocks_candidate_visibility": real_trade_record_gate.get("blocks_candidate_visibility"),
            },
            "next_action": "保留真实成交记录门禁；候选选择继续只由策略组合决定",
        },
        {
            "key": "real_trade_actions_enabled",
            "label": "真实交易动作开放",
            "passed": trade_actions_enabled,
            "status": "PASSED" if trade_actions_enabled else "BLOCKED",
            "evidence_source": "promotion_gate + real_trade_record_gate",
            "evidence": f"{real_trade_record_gate.get('formally_confirmable_count') or 0} confirmable",
            "next_action": "只有正式前向、人工审核和可确认候选全部通过后才开放",
        },
    ]
    blocked_keys = [item["key"] for item in checklist if not item["passed"]]
    return {
        "status": "FORMAL_PRODUCTION_BLOCKED" if blocked_keys else "FORMAL_PRODUCTION_ACCEPTED",
        "candidate_key": primary.get("candidate_key"),
        "accepted_count": sum(1 for item in checklist if item["passed"]),
        "blocked_count": len(blocked_keys),
        "blocked_keys": blocked_keys,
        "formal_switch_ready": bool(preflight.get("formal_switch_ready")),
        "cleanup_delete_allowed_count": delete_allowed_count,
        "all_trade_actions_blocked": bool(drill.get("all_trade_actions_blocked")),
        "creates_order_or_position": False,
        "checklist": checklist,
        "summary": "当前组合已接入生产候选研究面并完成归档/演练链路；正式前向证据和真实交易动作仍被阻断。",
    }


def _production_cleanup_archive_audit(
    *,
    preflight: dict[str, object],
    output: Path = PRODUCTION_CLEANUP_ARCHIVE_AUDIT_PATH,
) -> dict[str, object]:
    cleanup_plan = preflight.get("cleanup_plan") or {}
    items = list(cleanup_plan.get("items") or [])
    artifact = {
        "artifact": "PRODUCTION_CLEANUP_ARCHIVE_AUDIT_20260701",
        "generated_at": beijing_today().isoformat(),
        "status": "ARCHIVE_APPLIED_PRIMARY_FLOW_ONLY",
        "source_endpoint": "POST /api/production-switch/cleanup/archive",
        "current_candidate_key": ((preflight.get("primary_candidate") or {}).get("candidate_key")),
        "cleanup_plan_status": cleanup_plan.get("status"),
        "archived_research_candidate_count": cleanup_plan.get("archived_research_candidate_count") or 0,
        "archived_candidate_keys": cleanup_plan.get("archived_candidate_keys") or [],
        "delete_allowed_count": sum(1 for item in items if bool(item.get("delete_allowed"))),
        "physical_delete_performed": False,
        "database_delete_performed": False,
        "rewrote_research_evidence": False,
        "rollback_supported": True,
        "rollback_source": "raw_preflight.cleanup_plan.items",
        "items": items,
        "raw_preflight": preflight,
        "note": "旧组合只从主生产流隐藏并保留审计/回滚证据；未执行物理删除或证据改写。",
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact


def _production_switch_acceptance_artifact(
    *,
    preflight: dict[str, object],
    output: Path = PRODUCTION_SWITCH_ACCEPTANCE_REPORT_PATH,
) -> dict[str, object]:
    acceptance = preflight.get("production_switch_acceptance") or {}
    artifact = {
        "artifact": "PRODUCTION_SWITCH_ACCEPTANCE_REPORT_20260701",
        "generated_at": beijing_today().isoformat(),
        "source_endpoint": "POST /api/production-switch/acceptance/report",
        "trade_date": preflight.get("trade_date"),
        "status": acceptance.get("status") or "FORMAL_PRODUCTION_BLOCKED",
        "requested_mode": preflight.get("requested_mode"),
        "effective_mode": preflight.get("effective_mode"),
        "candidate_key": acceptance.get("candidate_key"),
        "formal_switch_ready": bool(preflight.get("formal_switch_ready")),
        "accepted_count": acceptance.get("accepted_count") or 0,
        "blocked_count": acceptance.get("blocked_count") or 0,
        "blocked_keys": acceptance.get("blocked_keys") or [],
        "checklist": acceptance.get("checklist") or [],
        "cleanup_delete_allowed_count": acceptance.get("cleanup_delete_allowed_count") or 0,
        "all_trade_actions_blocked": bool(acceptance.get("all_trade_actions_blocked")),
        "creates_order_or_position": False,
        "broker_connection_attempted": False,
        "auto_order_attempted": False,
        "position_created_by_report": False,
        "database_delete_performed": False,
        "rewrote_research_evidence": False,
        "formal_forward_counts_from_research": False,
        "promotion_summary": {
            "production_candidate_ready": bool(preflight.get("production_candidate_ready")),
            "production_ready": bool(preflight.get("production_ready")),
            "formal_trading_enabled": bool(preflight.get("formal_trading_enabled")),
            "can_create_position": bool(preflight.get("can_create_position")),
            "can_place_order": bool(preflight.get("can_place_order")),
            "next_action": preflight.get("next_action"),
        },
        "evidence_sources": {
            "primary_candidate": "raw_preflight.primary_candidate",
            "acceptance": "raw_preflight.production_switch_acceptance",
            "formal_forward_gap": "raw_preflight.formal_forward_gap",
            "cleanup_plan": "raw_preflight.cleanup_plan",
            "drill": "raw_preflight.production_switch_drill",
        },
        "raw_preflight": preflight,
        "note": "验收报告只固化生产切换测试结果；不连接券商、不自动下单、不创建持仓、不删除研究证据。",
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact


def _production_promotion_requirement_items(
    *,
    hard_checks: dict[str, object],
    confirmable_count: int,
    promotion_gate: dict[str, object],
) -> list[dict[str, object]]:
    labels = {
        "historical_combo_evidence_present": "历史组合证据存在",
        "paper_combo_review_cleared": "纸面组合复核通过",
        "left_tail_review_cleared": "左尾风险复核通过",
        "concentration_review_cleared": "集中度复核通过",
        "formal_forward_ready": "正式前向证据就绪",
        "manual_review_approved": "人工上线审核批准",
        "auto_order_disabled": "自动下单保持关闭",
    }
    next_actions = {
        "historical_combo_evidence_present": "保留当前 163/93 审计证据并继续对照 Daily Plan",
        "paper_combo_review_cleared": "完成组合级纸面复核并消除 PAPER_COMBO_REVIEW_REQUIRED",
        "left_tail_review_cleared": "补足左尾/MAE 复核，确认 worst date / worst MAE 未破底线",
        "concentration_review_cleared": "确认年度、季度和同日 TREND 集中度不阻断上线",
        "formal_forward_ready": "积累真实正式前向样本，不能用历史 replay 或 paper observation 代替",
        "manual_review_approved": "由用户完成上线审核并接受真实交易风险后再允许人工成交确认",
        "auto_order_disabled": "保持无券商连接、无自动下单，只允许人工成交记录",
    }
    requirements = [
        {
            "key": key,
            "label": labels.get(key, key),
            "passed": bool(value),
            "status": "PASSED" if bool(value) else "BLOCKED",
            "evidence_source": "production_promotion_gate.hard_checks",
            "next_action": next_actions.get(key, "补充该门禁所需证据"),
        }
        for key, value in hard_checks.items()
    ]
    requirements.extend(
        [
            {
                "key": "daily_plan_formally_confirmable_candidate",
                "label": "今日计划有可正式确认候选",
                "passed": confirmable_count > 0,
                "status": "PASSED" if confirmable_count > 0 else "BLOCKED",
                "evidence_source": "real_trade_record_gate",
                "next_action": "等待正式门禁通过后的 Daily Plan 候选；研究级候选不能确认真实持仓",
                "current_count": confirmable_count,
            },
            {
                "key": "formal_trade_actions_enabled",
                "label": "交易/建仓/下单动作开放",
                "passed": bool(promotion_gate.get("can_trade"))
                and bool(promotion_gate.get("can_create_position"))
                and bool(promotion_gate.get("can_place_order")),
                "status": "PASSED"
                if bool(promotion_gate.get("can_trade"))
                and bool(promotion_gate.get("can_create_position"))
                and bool(promotion_gate.get("can_place_order"))
                else "BLOCKED",
                "evidence_source": "production_promotion_gate.action_flags",
                "next_action": "只有上述正式证据和人工审核全部通过后才开放人工真实成交入口",
            },
        ]
    )
    return requirements


def _production_cleanup_item(candidate: dict[str, object]) -> dict[str, object]:
    metrics = candidate.get("metrics") or {}
    blockers = list(candidate.get("blockers") or [])
    review_flags = list(candidate.get("review_flags") or [])
    reason_codes = sorted(
        {str(item) for item in [*blockers, *review_flags, "SUPERSEDED_BY_CURRENT_PRODUCTION_CANDIDATE"] if item}
    )
    return {
        "candidate_key": candidate.get("candidate_key"),
        "status": "ARCHIVED_FROM_PRIMARY_PRODUCTION_FLOW",
        "cleanup_action": "HIDE_FROM_PRIMARY_AND_KEEP_AUDIT",
        "delete_allowed": False,
        "delete_blocked_reason": "保留用于回滚、反证、集中度/左尾复核和收益退化审计。",
        "reason_codes": reason_codes,
        "metrics_snapshot": {
            "selected_sample_count": metrics.get("selected_sample_count") or metrics.get("sample_count"),
            "signal_date_count": metrics.get("signal_date_count"),
            "managed_win_rate": metrics.get("managed_win_rate"),
            "managed_average_return": metrics.get("managed_average_return"),
            "worst_date_return": metrics.get("worst_date_return"),
            "worst_mae": metrics.get("worst_mae"),
        },
        "rollback_role": "AUDIT_AND_ROLLBACK_REFERENCE",
    }


def _archived_research_candidate(candidate: dict[str, object], rank: int) -> dict[str, object]:
    return {
        "archive_rank": rank,
        "status": "ARCHIVED_RESEARCH_EVIDENCE",
        "candidate_key": candidate.get("candidate_key"),
        "strategy_key": candidate.get("strategy_key"),
        "metrics": candidate.get("metrics") or {},
        "blockers": candidate.get("blockers") or [],
        "review_flags": candidate.get("review_flags") or [],
        "failure_conditions": candidate.get("failure_conditions") or [],
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "reason": "不是当前最强生产候选，仅保留为审计、回滚和反例证据。",
    }


def _current_research_combo_pivot_audit() -> dict[str, object] | None:
    candidates = [
        (
            CURRENT_RESEARCH_COMBO_CONTEXT_PIVOT_AUDIT_PATH,
            "TREND_EX_CYCLICAL_156_89_CONTEXT_PIVOT_AUDIT",
            {"SWITCH_TO_CONTEXT_SOURCE_163_93_RESEARCH_PAPER_ONLY"},
        ),
        (
            CURRENT_RESEARCH_COMBO_PIVOT_AUDIT_PATH,
            "TREND_EX_CYCLICAL_COMBO_PIVOT_AUDIT",
            {
                "SWITCH_TO_BACKUP_RISK_MITIGATION_RESEARCH_PAPER_ONLY",
                "SWITCH_TO_REMOVE_ONE_DIVERSIFIED_RESEARCH_PAPER_ONLY",
            },
        ),
    ]
    for path, artifact_name, allowed_statuses in candidates:
        if not path.exists():
            continue
        try:
            artifact = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if artifact.get("artifact") != artifact_name:
            continue
        decision = artifact.get("decision") or {}
        if decision.get("status") not in allowed_statuses:
            continue
        return artifact
    return None


def _legacy_current_research_combo_candidate() -> dict[str, object]:
    research_lines = [
        {
            "key": "stop8_controlled_proxy",
            "label": "8% 左尾控制代理",
            "objective": "不使用未来 MAE，把可执行/保守成交后的最差继续压回 -8 附近，同时保住 +6.3 以上均收。",
            "status": "EXECUTION_LEFT_TAIL_REWORK_REQUIRED",
            "primary_metric": "worst_return_under_stop_market",
            "target": {
                "minimum_average_managed_return": 6.3,
                "worst_return_floor": -8.25,
                "allow_future_mae": False,
            },
            "current_evidence": {
                "model_stop_price_average_return": 22.22,
                "model_stop_price_worst_return": -8.19,
                "stop_market_average_return": 21.71,
                "stop_market_worst_return": -13.46,
                "sample_count": 25,
                "signal_date_count": 25,
                "sector_scope": "先进制造",
            },
            "blockers": ["CONSERVATIVE_WORST_RETURN_BELOW_STOP8_TARGET"],
            "next_experiments": [
                "gap_open_stop_exit",
                "stop_gap_wait_reclaim_1d",
                "pre_stop_risk_deweight",
            ],
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        },
        {
            "key": "sector_route_convex_sleeve",
            "label": "SECTOR_ROUTE 高弹性进攻 sleeve",
            "objective": "承认 stop-market 左尾约 -13，但保留 +20 以上均收的高弹性收益特征，用小仓位、低配额和单独风险标签管理。",
            "status": "CONVEX_RESEARCH_SLEEVE_CANDIDATE",
            "primary_metric": "average_return_vs_tail_budget",
            "risk_budget": {
                "accepted_stop_market_worst_return_floor": -14.0,
                "minimum_average_return": 18.0,
                "maximum_research_position_pct": 3.0,
                "maximum_combo_slots": 1,
            },
            "current_evidence": {
                "stop_market_average_return": 21.71,
                "stop_market_worst_return": -13.46,
                "stop_market_win_rate": 44.0,
                "sample_count": 25,
                "signal_date_count": 25,
                "sector_scope": "先进制造",
            },
            "formal_blockers": [
                "NEEDS_CONVEX_SLEEVE_POSITION_SIZING_TEST",
                "NEEDS_REAL_FORWARD_MATURE_OUTCOMES",
                "NEEDS_GAP_RISK_USER_VISIBLE_LABEL",
            ],
            "recommended_research_action": "TEST_AS_SMALL_POSITION_CONVEX_SLEEVE_NOT_LEFT_TAIL_PROXY",
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        },
    ]
    return_comparison = [
        {
            "key": "left_tail_mae_guard_12",
            "label": "MAE12 诊断上限",
            "role": "DIAGNOSTIC_UPPER_BOUND",
            "uses_future_mae": True,
            "executable_proxy": False,
            "average_managed_win_rate": 69.57,
            "average_managed_return": 7.14,
            "worst_window_return": -8.87,
            "meets_average_return_target": True,
            "meets_worst_return_target": False,
            "recommendation": "KEEP_AS_DIAGNOSTIC_NOT_FORMAL_RULE",
            "reason": "依赖成熟 outcome 的未来 MAE，不能作为今日计划入场过滤器。",
        },
        {
            "key": "cat_stop_8_time_exit_20d_first_loss_wait",
            "label": "8%/20日执行止损 + 首亏等待",
            "role": "CURRENT_EXECUTABLE_PRIORITY",
            "uses_future_mae": False,
            "executable_proxy": True,
            "sector_capacity_exit_variant": "cat_stop_8_time_exit_20d",
            "average_managed_win_rate": 67.17,
            "average_managed_return": 7.84,
            "worst_window_return": -8.19,
            "average_return_delta_vs_mae12": 0.70,
            "worst_return_delta_vs_mae12": 0.68,
            "meets_average_return_target": True,
            "meets_worst_return_target": True,
            "recommendation": "USE_AS_DAILY_PLAN_RESEARCH_TRIAL_PRIORITY",
            "reason": "不使用未来 MAE，组合层 3/3 通过，均收高于 +6.3 且实现最差贴近 -8。",
        },
        {
            "key": "cat_stop_8_time_exit_20d_drawdown_floor",
            "label": "8%/20日执行止损 + drawdown floor",
            "role": "CONSERVATIVE_LEFT_TAIL_ALTERNATIVE",
            "uses_future_mae": False,
            "executable_proxy": True,
            "sector_capacity_exit_variant": "cat_stop_8_time_exit_20d",
            "average_managed_win_rate": 67.68,
            "average_managed_return": 7.72,
            "worst_window_return": -8.00,
            "average_return_delta_vs_current": -0.12,
            "meets_average_return_target": True,
            "meets_worst_return_target": True,
            "recommendation": "KEEP_AS_CONSERVATIVE_COMPARISON",
            "reason": "左尾更规整但均收略低，适合作为试运行后的保守对照。",
        },
        {
            "key": "cat_stop_8_time_exit_10d",
            "label": "8%/10日执行止损",
            "role": "SHORTER_HORIZON_ALTERNATIVE",
            "uses_future_mae": False,
            "executable_proxy": True,
            "sector_capacity_exit_variant": "cat_stop_8_time_exit_10d",
            "average_managed_win_rate_range": [68.37, 68.92],
            "average_managed_return_range": [6.80, 6.83],
            "worst_window_return": -8.19,
            "meets_average_return_target": True,
            "meets_worst_return_target": True,
            "recommendation": "KEEP_AS_FAST_EXIT_BACKUP",
            "reason": "仍满足 +6.3 和 -8 附近目标，但收益低于 8%/20日。",
        },
        {
            "key": "cat_stop_8_time_exit_12d",
            "label": "8%/12日执行止损",
            "role": "BORDERLINE_ALTERNATIVE",
            "uses_future_mae": False,
            "executable_proxy": True,
            "sector_capacity_exit_variant": "cat_stop_8_time_exit_12d",
            "average_managed_return_range": [6.23, 6.29],
            "worst_window_return": -8.19,
            "meets_average_return_target": False,
            "meets_worst_return_target": True,
            "recommendation": "DO_NOT_USE_AS_DEFAULT",
            "reason": "均收贴近或低于 +6.3 目标，抗噪声不足。",
        },
        {
            "key": "cat_stop_15_time_exit_10d_drawdown_floor",
            "label": "15%/10日旧执行口径 + drawdown floor",
            "role": "PREVIOUS_EXECUTABLE_BASELINE",
            "uses_future_mae": False,
            "executable_proxy": True,
            "sector_capacity_exit_variant": "cat_stop_15_time_exit_10d",
            "average_managed_win_rate": 69.26,
            "average_managed_return": 6.98,
            "worst_window_return": -8.87,
            "meets_average_return_target": True,
            "meets_worst_return_target": False,
            "recommendation": "REPLACED_BY_8_20_PRIORITY",
            "reason": "胜率略高，但收益和左尾均弱于 8%/20日优先候选。",
        },
        {
            "key": "cat_stop_15_time_exit_10d_first_loss_wait",
            "label": "15%/10日旧执行口径 + 首亏等待",
            "role": "LEFT_TAIL_REJECTED_BASELINE",
            "uses_future_mae": False,
            "executable_proxy": True,
            "sector_capacity_exit_variant": "cat_stop_15_time_exit_10d",
            "average_managed_win_rate": 68.70,
            "average_managed_return": 6.87,
            "worst_window_return": -15.17,
            "meets_average_return_target": True,
            "meets_worst_return_target": False,
            "recommendation": "REJECT_AS_DEFAULT_LEFT_TAIL_TOO_WIDE",
            "reason": "收益可用但保留 -15 左尾，未完成目标。",
        },
        {
            "key": "sector_reclaim_then_trail_8_12",
            "label": "浮盈8%后 12% trailing",
            "role": "STRICT_TRAILING_REJECTED_FOR_RETURN",
            "uses_future_mae": False,
            "executable_proxy": True,
            "average_managed_win_rate": 68.70,
            "average_managed_return": 5.36,
            "worst_window_return": -8.00,
            "meets_average_return_target": False,
            "meets_worst_return_target": True,
            "recommendation": "KEEP_AS_LEFT_TAIL_SHADOW_ONLY",
            "reason": "左尾达标但收益明显低于 +6.3，不作为默认。",
        },
    ]
    return {
        "status": "RESEARCH_TRIAL_PRIORITY",
        "candidate_key": "sector_stop8_20d_dynamic_defensive_first_loss_wait",
        "label": "8%/20日 SECTOR_ROUTE + 动态防守 + 首亏等待",
        "sector_capacity_exit_variant": "cat_stop_8_time_exit_20d",
        "combo_variant": (
            "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_"
            "sector_first_loss_reclaim_3d_wait"
        ),
        "risk_boundary": "8% 可执行止损把实现最差压到 -8 附近；MAE 仍按真实盘中路径单独观察。",
        "sample_scope": "Daily Plan 候选配额三窗口：2026-03-23..04-30、05-01..05-31、06-01..06-25",
        "passed_window_count": 3,
        "window_count": 3,
        "average_managed_win_rate": 67.17,
        "average_managed_return": 7.84,
        "worst_window_return": -8.19,
        "baseline": {
            "sector_capacity_exit_variant": "cat_stop_15_time_exit_10d",
            "combo_variant": (
                "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_"
                "sector_first_loss_reclaim_3d_wait_sector_signal_drawdown_floor_25"
            ),
            "average_managed_win_rate": 69.26,
            "average_managed_return": 6.98,
            "worst_window_return": -8.87,
        },
        "target": {
            "minimum_average_managed_return": 6.3,
            "target_worst_window_return_near": -8.0,
            "allow_future_mae": False,
        },
        "research_lines": research_lines,
        "return_comparison": return_comparison,
        "comparison_summary": {
            "current_vs_mae12_average_return_delta": 0.70,
            "current_vs_mae12_worst_return_delta": 0.68,
            "current_vs_previous_baseline_average_return_delta": 0.86,
            "current_vs_previous_baseline_worst_return_delta": 0.68,
            "best_executable_key": "cat_stop_8_time_exit_20d_first_loss_wait",
            "diagnostic_upper_bound_key": "left_tail_mae_guard_12",
            "line_split": "8%/20 日已拆成 left-tail controlled proxy 与 high-convexity sleeve 两条研究线。",
            "why_not_formal": "当前最优可执行代理已进入今日计划研究试样；止损口径暴露 -13.46 左尾，因此正式化前需选择继续压左尾或按高弹性小仓位策略腿管理。",
        },
        "decision": {
            "status": "TRIAL_NOT_FORMAL_FORWARD",
            "primary_action": "USE_AS_DAILY_PLAN_RESEARCH_PRIORITY_AND_ACCUMULATE_REAL_TRIALS",
            "promotion_blocker": "NEEDS_REAL_FORWARD_MATURE_OUTCOMES",
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        },
        "safe_to_trade": False,
        "forward_validation_eligible": False,
    }


def _default_daily_plan_trade_date(db: Session) -> date:
    today = beijing_today()
    if today.weekday() < 5:
        return today
    latest_completed = db.scalar(
        select(DailyPlanRunRecord.trade_date)
        .where(DailyPlanRunRecord.status == "COMPLETED")
        .order_by(DailyPlanRunRecord.trade_date.desc())
        .limit(1)
    )
    return latest_completed or today


def _daily_plan_run_signal_date(run: DailyPlanRunRecord) -> date:
    summary = run.summary_json or {}
    signal_date = summary.get("signal_date")
    if isinstance(signal_date, str):
        return date.fromisoformat(signal_date)
    return run.trade_date


def _daily_plan_research_trial_count(db: Session, run: DailyPlanRunRecord) -> int:
    signal_date = _daily_plan_run_signal_date(run)
    rows = db.scalars(
        select(TradeThesisRecord)
        .where(TradeThesisRecord.signal_date == signal_date)
        .where(TradeThesisRecord.status.in_(["WAITING", "TRIGGERABLE", "RECOMMENDED"]))
    ).all()
    return sum(
        1
        for row in rows
        if (row.features_json or {}).get("recommendation_tier") == "RESEARCH_TRIAL"
    )


def _latest_daily_plan_research_trial_run(
    db: Session,
    *,
    preferred_date: date | None = None,
) -> DailyPlanRunRecord | None:
    preferred_run = None
    if preferred_date is not None:
        preferred_run = db.scalar(
            select(DailyPlanRunRecord)
            .where(DailyPlanRunRecord.trade_date == preferred_date)
            .order_by(DailyPlanRunRecord.trade_date.desc())
            .limit(1)
        )
        if preferred_run is not None and _daily_plan_research_trial_count(db, preferred_run):
            return preferred_run

    completed_runs = db.scalars(
        select(DailyPlanRunRecord)
        .where(DailyPlanRunRecord.status == "COMPLETED")
        .order_by(DailyPlanRunRecord.trade_date.desc())
        .limit(30)
    ).all()
    for run in completed_runs:
        if preferred_run is not None and run.trade_date == preferred_run.trade_date:
            continue
        if _daily_plan_research_trial_count(db, run):
            return run
    return preferred_run


@router.post("/daily-plan/run")
def run_daily_plan(payload: DailyPlanRunRequest, db: Session = Depends(get_db)):
    trade_date = payload.trade_date or _default_daily_plan_trade_date(db)
    result = DailyPlanService(db).run(trade_date, refresh_history=payload.refresh_history)
    recent_status = (((result.get("summary") or {}).get("recent_daily_backfill") or {}).get("status"))
    if recent_status in {"MISSING", "PARTIAL", "RUNNING", "FAILED"}:
        RecentDailyBackfillWorker.ensure_started(trade_date)
    history_status = (((result.get("summary") or {}).get("backfill") or {}).get("status"))
    if history_status in {"DEFERRED", "PARTIAL", "FAILED"}:
        HistoryBackfillWorker.ensure_started(trade_date)
    return result


@router.get("/daily-plan")
def get_daily_plan(
    trade_date: date | None = Query(default=None),
    fast: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    target = trade_date if isinstance(trade_date, date) else _default_daily_plan_trade_date(db)
    if fast:
        bridge = _strategy_workbench_daily_plan_bridge_fast(db)
        combo = bridge.get("daily_plan_combo") or {}
        plan = {
            "run_id": combo.get("run_id"),
            "trade_date": combo.get("trade_date") or target.isoformat(),
            "status": "COMPLETED" if combo.get("run_id") else "NOT_RUN",
            "completed_steps": [],
            "summary": {
                "signal_date": combo.get("signal_date"),
                "fast_mode": True,
                "note": "首屏轻量模式只读取已保存计划；完整重算请使用 fast=false。",
            },
            "recommendations": bridge.get("trial_recommendations") or [],
            "research_combo_summary": {
                **combo,
                "sample_acquisition_plan": bridge.get("sample_acquisition_plan") or {},
                "mature_preview": bridge.get("mature_preview") or {},
                "iteration_backlog": bridge.get("iteration_backlog") or [],
                "summary_mode": True,
                "fast_mode": True,
            },
            "execution_audit": {
                "status": "FAST_MODE_DEFERRED",
                "triggerable_unconfirmed_count": 0,
                "no_snapshot_count": 0,
                "missed_count": 0,
            },
            "inactive_recommendations": [],
            "positions": [],
            "positions_summary": {
                "status": "FAST_MODE_DEFERRED",
                "note": "首屏轻量模式不计算完整持仓动作，避免阻塞 Daily Plan。",
            },
            "error_message": None,
            "summary_mode": True,
            "fast_mode": True,
        }
    else:
        plan = DailyPlanService(db).get(target)
    current_research_combo_candidate = _current_research_combo_candidate()
    plan["current_research_combo_candidate"] = current_research_combo_candidate
    if isinstance(plan.get("research_combo_summary"), dict):
        plan["research_combo_summary"]["current_research_combo_candidate"] = current_research_combo_candidate
    return plan


@router.get("/production-switch/preflight")
def production_switch_preflight(
    trade_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
):
    return _production_switch_preflight_payload(db=db, trade_date=trade_date)


@router.post("/production-switch/drill")
def production_switch_drill(
    trade_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
):
    target = trade_date or beijing_today()
    preflight = _production_switch_preflight_payload(db=db, trade_date=target)
    return build_production_switch_drill_audit(trade_date=target, preflight=preflight)


@router.post("/production-switch/formal-forward-gap/refresh")
def refresh_production_switch_formal_forward_gap(
    through_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
):
    target = through_date or beijing_today()
    retry = build_production_switch_post_ready_retry(
        through_date=target,
    )
    preflight = _production_switch_preflight_payload(db=db, trade_date=target)
    return {
        "status": "FORMAL_FORWARD_GAP_RETRY_RECORDED",
        "through_date": target.isoformat(),
        "retry": retry,
        "audit": retry.get("due_mature_audit") or {},
        "gap_probe": retry.get("gap_probe") or {},
        "full_audit": retry.get("full_audit") or {},
        "completion_audit": retry.get("completion_audit") or {},
        "formal_forward_gap": preflight.get("formal_forward_gap") or {},
        "raw_preflight": preflight,
        "safety_boundary": {
            "research_only": True,
            "backfill_missing": False,
            "creates_order_or_position": False,
            "counts_as_formal_forward": False,
        },
    }


@router.post("/production-switch/cleanup/archive")
def production_switch_cleanup_archive(
    trade_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
):
    target = trade_date or beijing_today()
    preflight = _production_switch_preflight_payload(db=db, trade_date=target)
    audit = _production_cleanup_archive_audit(preflight=preflight)
    return {
        "status": "PRODUCTION_CLEANUP_ARCHIVE_RECORDED",
        "trade_date": target.isoformat(),
        "audit": audit,
        "cleanup_plan": preflight.get("cleanup_plan") or {},
        "raw_preflight": preflight,
        "safety_boundary": {
            "physical_delete_performed": False,
            "database_delete_performed": False,
            "rewrote_research_evidence": False,
            "rollback_supported": True,
        },
    }


@router.post("/production-switch/acceptance/report")
def production_switch_acceptance_report(
    trade_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
):
    target = trade_date or beijing_today()
    preflight = _production_switch_preflight_payload(db=db, trade_date=target)
    report = _production_switch_acceptance_artifact(preflight=preflight)
    return {
        "status": "PRODUCTION_SWITCH_ACCEPTANCE_RECORDED",
        "trade_date": target.isoformat(),
        "report": report,
        "production_switch_acceptance": preflight.get("production_switch_acceptance") or {},
        "raw_preflight": preflight,
        "safety_boundary": {
            "broker_connection_attempted": False,
            "auto_order_attempted": False,
            "creates_order_or_position": False,
            "database_delete_performed": False,
            "rewrote_research_evidence": False,
            "formal_forward_counts_from_research": False,
        },
    }


@router.post("/production-switch/full-audit")
def production_switch_full_audit(
    trade_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
):
    target = trade_date or beijing_today()
    preflight = _production_switch_preflight_payload(db=db, trade_date=target)
    audit = build_production_switch_full_audit(
        trade_date=target,
        preflight=preflight,
        output=PRODUCTION_SWITCH_FULL_AUDIT_PATH,
    )
    return {
        "status": "PRODUCTION_SWITCH_FULL_AUDIT_RECORDED",
        "trade_date": target.isoformat(),
        "audit": audit,
        "raw_preflight": preflight,
        "safety_boundary": {
            "broker_connection_attempted": False,
            "auto_order_attempted": False,
            "creates_order_or_position": False,
            "database_delete_performed": False,
            "rewrote_research_evidence": False,
            "formal_forward_counts_from_research": False,
        },
    }


@router.post("/production-switch/handoff/summary")
def production_switch_handoff_summary(
    trade_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
):
    target = trade_date or beijing_today()
    preflight = _production_switch_preflight_payload(db=db, trade_date=target)
    audit = build_production_switch_full_audit(
        trade_date=target,
        preflight=preflight,
        output=PRODUCTION_SWITCH_FULL_AUDIT_PATH,
    )
    markdown = build_production_switch_handoff_summary(
        trade_date=target,
        full_audit=audit,
        output=PRODUCTION_SWITCH_HANDOFF_SUMMARY_PATH,
    )
    return {
        "status": "PRODUCTION_SWITCH_HANDOFF_SUMMARY_RECORDED",
        "trade_date": target.isoformat(),
        "artifact_path": str(PRODUCTION_SWITCH_HANDOFF_SUMMARY_PATH),
        "line_count": len(markdown.splitlines()),
        "summary_preview": markdown.splitlines()[:12],
        "audit": audit,
        "raw_preflight": preflight,
        "safety_boundary": {
            "broker_connection_attempted": False,
            "auto_order_attempted": False,
            "creates_order_or_position": False,
            "database_delete_performed": False,
            "rewrote_research_evidence": False,
            "formal_forward_counts_from_research": False,
        },
    }


@router.post("/production-switch/completion/audit")
def production_switch_completion_audit(
    trade_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
):
    target = trade_date or beijing_today()
    preflight = _production_switch_preflight_payload(db=db, trade_date=target)
    audit = build_production_switch_full_audit(
        trade_date=target,
        preflight=preflight,
        output=PRODUCTION_SWITCH_FULL_AUDIT_PATH,
    )
    completion = build_production_switch_completion_audit(
        trade_date=target,
        full_audit=audit,
        handoff_output=PRODUCTION_SWITCH_HANDOFF_SUMMARY_PATH,
        output=PRODUCTION_SWITCH_COMPLETION_AUDIT_PATH,
    )
    return {
        "status": "PRODUCTION_SWITCH_COMPLETION_AUDIT_RECORDED",
        "trade_date": target.isoformat(),
        "completion_audit": completion,
        "raw_preflight": preflight,
        "safety_boundary": {
            "broker_connection_attempted": False,
            "auto_order_attempted": False,
            "creates_order_or_position": False,
            "database_delete_performed": False,
            "rewrote_research_evidence": False,
            "formal_forward_counts_from_research": False,
        },
    }


@router.post("/daily-plan/trial-monitoring/backfill-bars")
def backfill_daily_plan_trial_monitoring_bars(
    trade_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
):
    return DailyPlanService(db).backfill_trial_monitoring_daily_bars(trade_date)


@router.post("/daily-plan/quote-snapshots/refresh")
def refresh_daily_plan_quote_snapshots(
    payload: DailyPlanQuoteSnapshotRefreshRequest,
    db: Session = Depends(get_db),
):
    return DailyPlanService(db).refresh_quote_snapshots(
        trade_date=payload.trade_date,
        symbols=payload.symbols,
    )


@router.post("/recommendations/{thesis_id}/confirm-buy")
def confirm_buy(thesis_id: str, payload: ConfirmBuyRequest, db: Session = Depends(get_db)):
    try:
        return PortfolioService(db).confirm_buy(
            thesis_id,
            price=payload.price,
            quantity=payload.quantity,
            position_pct=payload.position_pct,
            trade_date=payload.trade_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/positions/{position_id}/adjust")
def adjust_position(
    position_id: str,
    payload: PositionAdjustRequest,
    trade_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
):
    try:
        return PortfolioService(db).adjust(position_id, payload.model_dump(), trade_date or beijing_today())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/positions")
def positions(db: Session = Depends(get_db)):
    return PortfolioService(db).list()


@router.post("/deep-analysis/run")
async def run_deep_analysis(payload: DeepAnalysisRequest, db: Session = Depends(get_db)):
    try:
        return await DeepAnalysisService(db).run(
            payload.symbols, payload.trade_date or beijing_today(), payload.context
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/deep-analyses")
def list_deep_analyses(limit: int = Query(default=20, ge=1, le=100), db: Session = Depends(get_db)):
    return DeepAnalysisService(db).list_recent(limit)


@router.get("/deep-analysis/{run_id}")
def get_deep_analysis(run_id: str, db: Session = Depends(get_db)):
    try:
        return DeepAnalysisService(db).get(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/deep-analysis/{run_id}/ask")
async def ask_deep_analysis(run_id: str, payload: DeepAnalysisQuestionRequest, db: Session = Depends(get_db)):
    try:
        return await DeepAnalysisService(db).ask(run_id, payload.question)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/market-overview")
def market_overview(db: Session = Depends(get_db)):
    return ResearchWorkspaceService(db).market_overview()


@router.get("/sectors")
def sectors(db: Session = Depends(get_db)):
    return ResearchWorkspaceService(db).sectors()


@router.get("/market-search")
def market_search(
    query: str = Query(min_length=1, max_length=64),
    limit: int = Query(default=8, ge=1, le=20),
    db: Session = Depends(get_db),
):
    return ResearchWorkspaceService(db).market_search(query, limit)


@router.get("/sectors/{sector}/stocks")
def sector_stocks(
    sector: str,
    detail: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    return ResearchWorkspaceService(db).sector_stocks(sector, detail=detail)


@router.get("/symbols/{symbol}")
def symbol_detail(symbol: str, db: Session = Depends(get_db)):
    try:
        return ResearchWorkspaceService(db).symbol(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/symbols/{symbol}/bars")
def symbol_bars(
    symbol: str,
    limit: int = Query(
        default=STRATEGY_PROFILE.data.chart_lookback_bars,
        ge=STRATEGY_PROFILE.data.baseline_bars,
        le=STRATEGY_PROFILE.data.target_bars,
    ),
    db: Session = Depends(get_db),
):
    return ResearchWorkspaceService(db).bars(symbol, limit)


@router.get("/symbols/{symbol}/diagnostics")
def symbol_diagnostics(symbol: str, db: Session = Depends(get_db)):
    try:
        return ResearchWorkspaceService(db).symbol(symbol)["diagnostics"]
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/events/refresh")
def refresh_events(payload: EventRefreshRequest, db: Session = Depends(get_db)):
    return NewsEventService(db).refresh(payload.limit_per_source)


@router.get("/events/summary")
def event_summary(db: Session = Depends(get_db)):
    return NewsEventService(db).summary()


@router.get("/events")
def events(
    limit: int = Query(default=80, ge=1, le=300),
    source_name: str | None = Query(default=None),
    risk_level: str | None = Query(default=None),
    content_role: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    hard_risk_only: bool = Query(default=False),
    recommendation_only: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    return NewsEventService(db).list(
        limit=limit,
        source_name=source_name,
        risk_level=risk_level,
        content_role=content_role,
        verification_status=verification_status,
        hard_risk_only=hard_risk_only,
        recommendation_only=recommendation_only,
    )


@router.get("/events/recommendation-brief")
def event_recommendation_brief(limit: int = Query(default=20, ge=0, le=100), db: Session = Depends(get_db)):
    return NewsEventService(db).recommendation_brief(limit=limit)


@router.get("/events/by-symbol/{symbol}")
def events_by_symbol(symbol: str, db: Session = Depends(get_db)):
    return NewsEventService(db).by_symbol(symbol)


@router.get("/events/by-sector/{sector}")
def events_by_sector(sector: str, db: Session = Depends(get_db)):
    return NewsEventService(db).by_sector(sector)


@router.get("/events/{event_id}")
def event_detail(event_id: str, db: Session = Depends(get_db)):
    try:
        return NewsEventService(db).detail(event_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/reviews/summary")
def review_summary(db: Session = Depends(get_db)):
    return ResearchWorkspaceService(db).review_summary()


@router.post("/reviews/mature")
def mature_reviews(
    through_date: date | None = Query(default=None),
    backfill_missing: bool = False,
    db: Session = Depends(get_db),
):
    return ReviewService(db).mature(through_date or beijing_today(), backfill_missing=backfill_missing)


@router.get("/reviews/quality")
def review_quality(db: Session = Depends(get_db)):
    return ResearchWorkspaceService(db).review_quality()


@router.get("/reviews")
def reviews(limit: int = Query(default=100, ge=1, le=500), db: Session = Depends(get_db)):
    return ResearchWorkspaceService(db).reviews(limit)


@router.get("/reviews/{thesis_id}")
def review_detail(thesis_id: str, db: Session = Depends(get_db)):
    try:
        return ResearchWorkspaceService(db).review_detail(thesis_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/strategy-research")
def strategy_research(
    summary: bool = Query(default=True),
    refresh: bool = Query(default=False),
    fast: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    if refresh:
        DailyPlanService(db).seed_strategies()
    service = ResearchWorkspaceService(db)
    if summary and fast and not refresh:
        try:
            workbench = _strategy_workbench_daily_plan_bridge_fast(db)
            combo = workbench.get("daily_plan_combo") or {}
            candidate = workbench.get("current_research_combo_candidate") or _current_research_combo_candidate()
            return [
                {
                    "strategy_key": "PRODUCTION_SWITCH_CURRENT_CANDIDATE",
                    "name": "生产候选组合",
                    "status": combo.get("status") or "PRODUCTION_CANDIDATE_GATED",
                    "research_status": combo.get("readiness") or "FAST_SUMMARY",
                    "gate_tier": "PRODUCTION_CANDIDATE_GATED",
                    "next_action": combo.get("recommended_action") or "WAIT_FOR_POST_READY_RETRY",
                    "current_research_combo_candidate": candidate,
                    "safe_to_trade": False,
                    "forward_validation_eligible": False,
                    "summary_mode": True,
                    "fast_mode": True,
                }
            ]
        except Exception as exc:  # pragma: no cover - keep frontend available even if fast bridge degrades
            return [
                {
                    "strategy_key": "FAST_SUMMARY_UNAVAILABLE",
                    "name": "策略研究摘要暂不可用",
                    "status": "PARTIAL",
                    "research_status": "FAST_SUMMARY_ERROR",
                    "next_action": "USE_DAILY_PLAN_PREFLIGHT_AND_RETRY",
                    "error": str(exc),
                    "safe_to_trade": False,
                    "forward_validation_eligible": False,
                    "summary_mode": True,
                    "fast_mode": True,
                }
            ]
    return service.strategy_research_summary() if summary else service.strategy_research()


def _strategy_workbench_action_plan(combo: dict[str, object] | None) -> dict[str, object]:
    combo = combo or {}
    status = combo.get("status")
    recommended_action = combo.get("recommended_action") or combo.get("next_iteration_action")
    monitoring_warning = combo.get("monitoring_warning")
    priority_sleeve = combo.get("priority_sleeve")
    next_review_date = combo.get("next_review_date")
    reason_codes = list(combo.get("reason_codes") or [])
    has_combo = bool(status or combo.get("target_slots") or combo.get("stock_slots"))

    primary_action = "WAIT_FOR_TRIAL_MATURITY"
    can_run_now = False
    target_endpoint = None
    target_method = None
    blocked_reason = "TRIAL_NOT_MATURE_YET"
    message = "等待真实研究试样到期后复盘，再决定策略组合迭代。"
    steps = ["WAIT_FOR_NEXT_REVIEW_DATE", "KEEP_RESEARCH_TRIAL_BOUNDARY"]

    if not has_combo:
        primary_action = "NO_DAILY_PLAN_COMBO"
        can_run_now = True
        target_endpoint = "/api/daily-plan/run"
        target_method = "POST"
        blocked_reason = None
        message = "暂无可审计今日组合，先运行今日计划生成研究试样。"
        steps = ["RUN_DAILY_PLAN", "RECHECK_WORKBENCH_COMBO"]
    elif status == "REVIEW_DUE" or recommended_action == "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS":
        primary_action = "RUN_DUE_TRIAL_MATURE"
        can_run_now = True
        target_endpoint = "/api/reviews/mature"
        target_method = "POST"
        blocked_reason = None
        message = "已有到期研究试样，可运行复盘并回流组合结果。"
        steps = ["RUN_REVIEW_MATURE", "COMPARE_OUTCOME_WITH_ITERATION_QUEUE"]
    elif (
        status == "DATA_REFRESH_REQUIRED"
        or monitoring_warning == "DATA_GAP"
        or recommended_action == "REFRESH_SYMBOL_DAILY_BARS_FOR_TRIAL_MONITORING"
    ):
        primary_action = "BACKFILL_TRIAL_MONITORING_BARS"
        can_run_now = True
        target_endpoint = "/api/daily-plan/trial-monitoring/backfill-bars"
        target_method = "POST"
        blocked_reason = None
        message = "进行中 trial 缺少监控日线，先补齐标的日线再判断路径。"
        steps = ["BACKFILL_TRIAL_BARS", "RECHECK_PENDING_MONITORING"]
    elif recommended_action == "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS":
        primary_action = "PREPARE_ENTRY_WAIT_EXPERIMENT_AFTER_MATURITY"
        message = "当前优先 sleeve 已暴露早期弱势，但 trial 未成熟，先等到复盘日再做入场等待或退出实验。"
        steps = ["WAIT_FOR_TRIAL_MATURITY", "REVIEW_ENTRY_WAIT_OR_EXIT_EXPERIMENT"]
    elif status in {"CASH_RESERVE_ONLY", "PARTIAL_RESEARCH_COMBO"} or recommended_action in {
        "CREATE_DAILY_PLAN_TRIAL_SAMPLES",
        "EXPAND_DAILY_PLAN_TRIAL_SAMPLES",
    }:
        primary_action = "RUN_DAILY_PLAN_TO_CREATE_OR_EXPAND_TRIAL"
        can_run_now = True
        target_endpoint = "/api/daily-plan/run"
        target_method = "POST"
        blocked_reason = None
        message = "组合槽位未满，可显式运行今日计划扩展研究试样。"
        steps = ["RUN_DAILY_PLAN", "CHECK_SLOT_FILL_AND_CASH_RESERVE"]

    return {
        "primary_action": primary_action,
        "recommended_action": recommended_action,
        "can_run_now": can_run_now,
        "target_endpoint": target_endpoint,
        "target_method": target_method,
        "priority_sleeve": priority_sleeve,
        "next_review_date": next_review_date,
        "blocked_reason": blocked_reason,
        "reason_codes": reason_codes,
        "reference_reclaim_status": combo.get("reference_reclaim_status"),
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "message": message,
        "steps": steps,
    }


def _combo_evidence_window(
    db: Session,
    *,
    start: date | None,
    end: date | None,
) -> tuple[date, date]:
    if start is not None and end is not None:
        return start, end
    rows = db.scalars(select(TradeThesisRecord).where(TradeThesisRecord.origin == "DAILY_PLAN")).all()
    signal_dates = sorted(
        {
            row.signal_date
            for row in rows
            if (row.features_json or {}).get("recommendation_tier") == "RESEARCH_TRIAL"
        }
    )
    if not signal_dates:
        today = beijing_today()
        return start or today, end or today
    return start or signal_dates[0], end or signal_dates[-1]


def _combo_metric_digest(metrics: dict[str, object] | None) -> dict[str, object]:
    metrics = metrics or {}
    keys = (
        "sample_count",
        "managed_sample_count",
        "managed_win_rate",
        "managed_average_return",
        "managed_worst_return",
        "managed_best_return",
        "average_holding_days",
        "average_mae",
        "average_mfe",
        "exit_reasons",
    )
    return {key: metrics.get(key) for key in keys if key in metrics}


def _combo_variant_digest(item: dict[str, object] | None) -> dict[str, object]:
    item = item or {}
    return {
        "name": item.get("name"),
        "description": item.get("description"),
        "gate": item.get("gate"),
        "blockers": item.get("blockers") or [],
        "replacement_slot_count": item.get("replacement_slot_count"),
        "cash_reserve_slot_count": item.get("cash_reserve_slot_count"),
        "cash_reserve_ratio": item.get("cash_reserve_ratio"),
        "signal_date_count": item.get("signal_date_count"),
        "candidate_gate": item.get("candidate_gate"),
        "portfolio_gate": item.get("portfolio_gate"),
        "portfolio_blockers": item.get("portfolio_blockers") or [],
        "metrics": _combo_metric_digest(item.get("metrics") if isinstance(item.get("metrics"), dict) else {}),
        "active_trade_metrics": _combo_metric_digest(
            item.get("active_trade_metrics") if isinstance(item.get("active_trade_metrics"), dict) else {}
        ),
        "decision_metrics": _combo_metric_digest(
            item.get("decision_metrics") if isinstance(item.get("decision_metrics"), dict) else {}
        ),
        "sleeves": [
            {
                "research_sleeve": sleeve.get("research_sleeve"),
                **_combo_metric_digest(sleeve),
            }
            for sleeve in (item.get("sleeves") or [])
            if isinstance(sleeve, dict)
        ],
    }


def _positive_int_mapping(value: object) -> dict[str, int]:
    if not isinstance(value, dict):
        return {}
    normalized: dict[str, int] = {}
    for key, raw_count in value.items():
        if not isinstance(key, str):
            continue
        try:
            count = int(raw_count)
        except (TypeError, ValueError):
            continue
        if count > 0:
            normalized[key] = count
    return normalized


def _combo_evidence_alignment(
    top_defensive_combo: dict[str, object] | None,
    daily_plan_bridge: dict[str, object],
) -> dict[str, object]:
    combo = top_defensive_combo or {}
    planned = _positive_int_mapping(daily_plan_bridge.get("planned_sleeve_limits"))
    actual = _positive_int_mapping(daily_plan_bridge.get("actual_sleeve_counts"))
    evidence_sleeves = {
        sleeve.get("research_sleeve")
        for sleeve in (combo.get("sleeves") or [])
        if isinstance(sleeve, dict) and isinstance(sleeve.get("research_sleeve"), str)
    }
    planned_sleeves = set(planned)
    reason_codes: list[str] = []

    if combo.get("gate") != "ALLOCATION_CANDIDATE":
        return {
            "status": "EVIDENCE_REWORK_REQUIRED",
            "primary_action": "REWORK_ALLOCATION_OR_REPLACEMENT_SLEEVE",
            "reason_codes": ["HISTORICAL_COMBO_NOT_CANDIDATE"],
            "message": "历史组合证据未通过候选门槛，需要重做配额或替代 sleeve。",
            "expected_sleeves": sorted(evidence_sleeves),
            "planned_sleeve_limits": planned,
            "actual_sleeve_counts": actual,
            "forward_validation_eligible": False,
        }

    reason_codes.append("HISTORICAL_COMBO_CANDIDATE")
    sleeves_aligned = not evidence_sleeves or evidence_sleeves == planned_sleeves
    allocation_filled = daily_plan_bridge.get("allocation_status") == "FILLED" and planned and actual == planned
    if not sleeves_aligned or not allocation_filled:
        if not sleeves_aligned:
            reason_codes.append("DAILY_PLAN_SLEEVES_DIFFER_FROM_EVIDENCE")
        if not allocation_filled:
            reason_codes.append("DAILY_PLAN_ALLOCATION_NOT_FILLED")
        return {
            "status": "DAILY_PLAN_ALLOCATION_DIVERGED",
            "primary_action": "RECHECK_DAILY_PLAN_ALLOCATION_OR_REBUILD_TRIALS",
            "reason_codes": reason_codes,
            "message": "历史组合证据与当前 Daily Plan 配额或实际填充不一致，需要复查配额或重建试样。",
            "expected_sleeves": sorted(evidence_sleeves),
            "planned_sleeve_limits": planned,
            "actual_sleeve_counts": actual,
            "forward_validation_eligible": False,
        }

    reason_codes.append("DAILY_PLAN_ALLOCATION_FILLED")
    if daily_plan_bridge.get("mature_execution_can_execute_now") is True:
        reason_codes.append("MATURE_EXECUTION_READY")
        primary_action = "RUN_MATURE_AND_COMPARE_OUTCOME"
        message = "历史组合证据与当前 Daily Plan 配额对齐，且复盘条件已到；先运行 mature 再对照真实 outcome。"
    else:
        if (daily_plan_bridge.get("pending_samples") or 0) > 0:
            reason_codes.append("DAILY_PLAN_TRIAL_PENDING")
        primary_action = "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
        message = "历史组合证据与当前 Daily Plan 2+2 配额对齐；继续等待真实 trial mature 后复核。"
    return {
        "status": "EVIDENCE_ALIGNED_WITH_DAILY_PLAN",
        "primary_action": primary_action,
        "reason_codes": reason_codes,
        "message": message,
        "expected_sleeves": sorted(evidence_sleeves),
        "planned_sleeve_limits": planned,
        "actual_sleeve_counts": actual,
        "forward_validation_eligible": False,
    }


def _daily_plan_combo_bridge(db: Session, service: DailyPlanService) -> dict[str, object]:
    plan = service.get(beijing_today())
    combo = plan.get("research_combo_summary") or {}
    if not combo.get("status") and not combo.get("portfolio_status"):
        latest_combo_date = db.scalar(
            select(DailyPlanRunRecord.trade_date)
            .where(DailyPlanRunRecord.status == "COMPLETED")
            .order_by(DailyPlanRunRecord.trade_date.desc())
            .limit(1)
        )
        if latest_combo_date:
            plan = service.get(latest_combo_date)
            combo = plan.get("research_combo_summary") or {}
    allocation = combo.get("regime_allocation") or {}
    forward_progress = combo.get("forward_progress") or {}
    sample_plan = combo.get("sample_acquisition_plan") or {}
    mature_preview = combo.get("mature_preview") or {}
    mature_execution = mature_preview.get("execution_plan") or {}
    current_research_combo_candidate = _current_research_combo_candidate()
    return {
        "trade_date": plan.get("trade_date").isoformat()
        if hasattr(plan.get("trade_date"), "isoformat")
        else plan.get("trade_date"),
        "combo_status": combo.get("status") or (combo.get("portfolio_status") or {}).get("status"),
        "recommended_action": combo.get("recommended_action") or (combo.get("portfolio_status") or {}).get("recommended_action"),
        "allocation_status": allocation.get("status"),
        "allocation_action": allocation.get("recommended_action"),
        "planned_sleeve_limits": allocation.get("planned_sleeve_limits") or {},
        "actual_sleeve_counts": allocation.get("actual_sleeve_counts") or {},
        "stock_slots": combo.get("stock_slots"),
        "cash_reserve_slots": combo.get("cash_reserve_slots"),
        "mature_samples": forward_progress.get("mature"),
        "pending_samples": forward_progress.get("pending"),
        "mature_sample_gap_minimum": forward_progress.get("mature_sample_gap_minimum"),
        "mature_sample_gap_target": forward_progress.get("mature_sample_gap_target"),
        "sample_plan_status": sample_plan.get("status"),
        "sample_plan_primary_action": sample_plan.get("primary_action"),
        "sample_plan_can_run_now": sample_plan.get("can_run_now"),
        "next_review_date": mature_preview.get("review_date") or (combo.get("review_schedule") or {}).get("next_review_date"),
        "mature_preview_status": mature_preview.get("status"),
        "mature_preview_count": mature_preview.get("preview_count"),
        "mature_execution_status": mature_execution.get("status"),
        "mature_execution_primary_action": mature_execution.get("primary_action"),
        "mature_execution_can_execute_now": mature_execution.get("can_execute_now"),
        "current_research_combo_candidate": current_research_combo_candidate,
        "forward_validation_eligible": False,
    }


def _strategy_workbench_daily_plan_bridge(db: Session) -> dict[str, object]:
    combo_service = DailyPlanService(db)
    plan = combo_service.get(beijing_today())
    combo = plan.get("research_combo_summary") or {}
    if not combo.get("total") and not combo.get("portfolio_status"):
        latest_combo_date = db.scalar(
            select(DailyPlanRunRecord.trade_date)
            .where(DailyPlanRunRecord.status == "COMPLETED")
            .order_by(DailyPlanRunRecord.trade_date.desc())
            .limit(1)
        )
        if latest_combo_date:
            plan = combo_service.get(latest_combo_date)
            combo = plan.get("research_combo_summary") or {}
    portfolio_status = combo.get("portfolio_status") or {}
    forward_progress = combo.get("forward_progress") or {}
    sample_plan = combo.get("sample_acquisition_plan") or {}
    mature_preview = combo.get("mature_preview") or {}
    mature_data_readiness = mature_preview.get("data_readiness") or {}
    mature_execution_plan = mature_preview.get("execution_plan") or {}
    iteration_queue = combo.get("iteration_queue") or []
    leader = iteration_queue[0] if iteration_queue else {}
    current_research_combo_candidate = _current_research_combo_candidate()
    daily_plan_combo = {
        "trade_date": plan.get("trade_date").isoformat()
        if hasattr(plan.get("trade_date"), "isoformat")
        else plan.get("trade_date"),
        "run_id": plan.get("run_id"),
        "status": combo.get("status") or portfolio_status.get("status"),
        "readiness": combo.get("readiness") or portfolio_status.get("readiness"),
        "recommended_action": combo.get("recommended_action") or portfolio_status.get("recommended_action"),
        "priority_sleeve": combo.get("priority_sleeve")
        or portfolio_status.get("priority_sleeve")
        or leader.get("research_sleeve"),
        "priority_score": combo.get("priority_score") or portfolio_status.get("priority_score") or leader.get("priority_score"),
        "target_slots": combo.get("target_slots"),
        "stock_slots": combo.get("stock_slots"),
        "cash_reserve_slots": combo.get("cash_reserve_slots"),
        "slot_fill_ratio": portfolio_status.get("slot_fill_ratio"),
        "observed_ratio": portfolio_status.get("observed_ratio"),
        "next_review_date": portfolio_status.get("next_review_date") or leader.get("next_review_date"),
        "monitoring_warning": portfolio_status.get("monitoring_warning") or leader.get("early_warning"),
        "average_floating_return_pct": portfolio_status.get("average_floating_return_pct"),
        "reference_reclaim_status": (combo.get("monitoring_summary") or {}).get("reference_reclaim_status"),
        "reference_reclaimed_count": (combo.get("monitoring_summary") or {}).get("reference_reclaimed_count"),
        "reference_reclaim_pending_count": (combo.get("monitoring_summary") or {}).get("reference_reclaim_pending_count"),
        "next_iteration_action": combo.get("next_iteration_action") or leader.get("recommended_action"),
        "reason_codes": combo.get("reason_codes") or portfolio_status.get("reason_codes") or leader.get("reason_codes") or [],
        "forward_progress_status": forward_progress.get("status"),
        "forward_progress_next_action": forward_progress.get("next_action"),
        "mature_samples": forward_progress.get("mature"),
        "pending_samples": forward_progress.get("pending"),
        "mature_sample_gap_minimum": forward_progress.get("mature_sample_gap_minimum"),
        "mature_sample_gap_target": forward_progress.get("mature_sample_gap_target"),
        "minimum_progress_ratio": forward_progress.get("minimum_progress_ratio"),
        "target_progress_ratio": forward_progress.get("target_progress_ratio"),
        "sample_plan_status": sample_plan.get("status"),
        "sample_plan_primary_action": sample_plan.get("primary_action"),
        "sample_plan_can_run_now": sample_plan.get("can_run_now"),
        "sample_plan_blocked_reason": sample_plan.get("blocked_reason"),
        "sample_plan_message": sample_plan.get("message"),
        "mature_preview_status": mature_preview.get("status"),
        "mature_preview_count": mature_preview.get("preview_count"),
        "mature_preview_data_status": mature_data_readiness.get("status"),
        "mature_execution_status": mature_execution_plan.get("status"),
        "mature_execution_primary_action": mature_execution_plan.get("primary_action"),
        "mature_execution_can_execute_now": mature_execution_plan.get("can_execute_now"),
        "projected_mature_after_review": mature_preview.get("projected_mature_after_review"),
        "projected_mature_sample_gap_minimum": mature_preview.get("projected_mature_sample_gap_minimum"),
        "current_research_combo_candidate": current_research_combo_candidate,
        "forward_validation_eligible": False,
    }
    return {
        "daily_plan_combo": daily_plan_combo,
        "action_plan": _strategy_workbench_action_plan(daily_plan_combo),
        "sample_acquisition_plan": sample_plan,
        "mature_preview": mature_preview,
        "iteration_backlog": list(combo.get("iteration_backlog") or [])[:5],
        "current_research_combo_candidate": current_research_combo_candidate,
        "summary_mode": True,
        "safe_to_trade": False,
        "forward_validation_eligible": False,
    }


def _strategy_workbench_fast_strategy_rows(bridge: dict[str, object]) -> list[dict[str, object]]:
    combo = bridge.get("daily_plan_combo") or {}
    candidate = bridge.get("current_research_combo_candidate") or combo.get("current_research_combo_candidate") or {}
    compact_candidate = _strategy_workbench_compact_candidate(candidate)
    metrics = {}
    if isinstance(candidate, dict):
        slot_review = candidate.get("slot_review") or {}
        if not isinstance(slot_review, dict):
            slot_review = {}
        metrics = candidate.get("metrics") or slot_review.get("metrics") or {}
    selected_sample_count = (
        metrics.get("selected_sample_count")
        or metrics.get("sample_count")
        or (candidate.get("selected_sample_count") if isinstance(candidate, dict) else None)
        or 0
    )
    managed_win_rate = metrics.get("managed_win_rate")
    managed_average_return = metrics.get("managed_average_return")
    return [
        {
            "strategy_key": "PRODUCTION_SWITCH_CURRENT_CANDIDATE",
            "name": "生产候选组合",
            "status": (candidate.get("status") if isinstance(candidate, dict) else None)
            or combo.get("status")
            or "FAST_WORKBENCH",
            "research_status": combo.get("readiness") or "FAST_WORKBENCH",
            "gate_tier": (candidate.get("gate_tier") if isinstance(candidate, dict) else None)
            or "PRODUCTION_CANDIDATE_GATED",
            "next_action": combo.get("recommended_action") or combo.get("next_iteration_action"),
            "replay_sample_count": selected_sample_count,
            "forward_sample_count": 0,
            "replay_metrics": {
                "managed_sample_count": selected_sample_count,
                "managed_win_rate": managed_win_rate,
                "managed_average_return": managed_average_return,
                "average_return_20d": metrics.get("average_return_20d") or managed_average_return,
            },
            "shadow_gate": "FAST_SUMMARY",
            "publish_gate": "FORMAL_GATE_REQUIRED",
            "current_research_combo_candidate": compact_candidate,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "summary_mode": True,
            "fast_mode": True,
        }
    ]


def _fast_pending_monitoring_summary(db: Session, research_rows: list[TradeThesisRecord]) -> dict[str, object]:
    items: list[dict[str, object]] = []
    for thesis in research_rows:
        bars = list(
            db.scalars(
                select(DailyBarRecord)
                .where(
                    DailyBarRecord.symbol == thesis.symbol,
                    DailyBarRecord.trade_date > thesis.signal_date,
                    DailyBarRecord.quality_status == "VALID",
                )
                .order_by(DailyBarRecord.trade_date)
                .limit(3)
            ).all()
        )
        if not bars:
            items.append(
                {
                    "thesis_id": thesis.thesis_id,
                    "symbol": thesis.symbol,
                    "name": thesis.name,
                    "status": "NO_FUTURE_BAR_YET",
                    "reason": "SYMBOL_DATA_NOT_AFTER_SIGNAL",
                    "floating_return_pct": None,
                    "reference_reclaim_status": "REFERENCE_RECLAIM_PENDING" if thesis.reference_price else "REFERENCE_RECLAIM_NOT_APPLICABLE",
                    "forward_validation_eligible": False,
                }
            )
            continue
        latest = bars[-1]
        latest_close = float(latest.qfq_close or latest.close or 0)
        reference_price = float(thesis.reference_price or 0)
        floating_return = (latest_close / reference_price - 1) * 100 if latest_close > 0 and reference_price > 0 else None
        reclaimed_day = next(
            (
                index + 1
                for index, bar in enumerate(bars)
                if reference_price > 0 and float(bar.qfq_close or bar.close or 0) >= reference_price
            ),
            None,
        )
        if not reference_price:
            reclaim_status = "REFERENCE_RECLAIM_NOT_APPLICABLE"
        elif reclaimed_day is not None:
            reclaim_status = "REFERENCE_RECLAIMED"
        elif len(bars) >= 3:
            reclaim_status = "REFERENCE_NOT_RECLAIMED_3D"
        else:
            reclaim_status = "REFERENCE_RECLAIM_PENDING"
        status = "OBSERVED_FUTURE_BAR"
        if floating_return is not None and floating_return > 0:
            status = "FLOATING_GAIN"
        elif floating_return is not None and floating_return < 0:
            status = "FLOATING_LOSS"
        items.append(
            {
                "thesis_id": thesis.thesis_id,
                "symbol": thesis.symbol,
                "name": thesis.name,
                "status": status,
                "signal_date": thesis.signal_date.isoformat(),
                "latest_trade_date": latest.trade_date.isoformat(),
                "latest_close": latest_close,
                "reference_price": reference_price or None,
                "floating_return_pct": floating_return,
                "reference_reclaim_status": reclaim_status,
                "reference_reclaim_day": reclaimed_day,
                "observed_days": len(bars),
                "forward_validation_eligible": False,
            }
        )
    observed = [item for item in items if item.get("floating_return_pct") is not None]
    returns = [float(item["floating_return_pct"]) for item in observed]
    negative_count = sum(1 for value in returns if value < 0)
    positive_count = sum(1 for value in returns if value > 0)
    reclaim_items = [
        item
        for item in items
        if item.get("reference_reclaim_status") not in {None, "REFERENCE_RECLAIM_NOT_APPLICABLE"}
    ]
    reclaimed_count = sum(1 for item in reclaim_items if item.get("reference_reclaim_status") == "REFERENCE_RECLAIMED")
    reclaim_pending_count = sum(1 for item in reclaim_items if item.get("reference_reclaim_status") == "REFERENCE_RECLAIM_PENDING")
    not_reclaimed_count = sum(1 for item in reclaim_items if item.get("reference_reclaim_status") == "REFERENCE_NOT_RECLAIMED_3D")
    if reclaim_items and reclaimed_count == len(reclaim_items):
        reference_reclaim_status = "ALL_REFERENCE_RECLAIMED"
    elif reclaim_items and not_reclaimed_count == len(reclaim_items):
        reference_reclaim_status = "ALL_REFERENCE_NOT_RECLAIMED_3D"
    elif reclaim_items and reclaim_pending_count == len(reclaim_items):
        reference_reclaim_status = "ALL_REFERENCE_RECLAIM_PENDING"
    elif reclaim_items and not_reclaimed_count:
        reference_reclaim_status = "MIXED_REFERENCE_RECLAIM_WEAKNESS"
    elif reclaim_items and reclaimed_count:
        reference_reclaim_status = "MIXED_REFERENCE_RECLAIM"
    else:
        reference_reclaim_status = "REFERENCE_RECLAIM_NOT_APPLICABLE"
    if observed and negative_count == len(observed):
        early_warning = "ALL_FLOATING_LOSS"
    elif observed and negative_count:
        early_warning = "MIXED_FLOATING_WEAKNESS"
    elif observed:
        early_warning = "NORMAL_OBSERVATION"
    else:
        early_warning = "NO_FUTURE_BAR_YET"
    return {
        "status": "FAST_PENDING_MONITORING_READY",
        "source": "FAST_BRIDGE_DAILY_BARS",
        "scope": "PENDING_TRIAL_MONITORING_ONLY",
        "outcome_status": "PENDING_OBSERVATION_NOT_MATURE_OUTCOME",
        "message": "轻量观察只读取当前待成熟试样的少量后续日线；不是成熟结果，不计正式前向。",
        "total_pending": len(research_rows),
        "observed": len(observed),
        "negative_count": negative_count,
        "positive_count": positive_count,
        "average_floating_return_pct": (sum(returns) / len(returns) if returns else None),
        "worst_floating_return_pct": min(returns) if returns else None,
        "best_floating_return_pct": max(returns) if returns else None,
        "reference_reclaim_status": reference_reclaim_status,
        "reference_reclaimed_count": reclaimed_count,
        "reference_reclaim_pending_count": reclaim_pending_count,
        "early_warning": early_warning,
        "items": items,
        "safe_to_trade": False,
        "forward_validation_eligible": False,
    }


def _strategy_workbench_daily_plan_bridge_fast(db: Session) -> dict[str, object]:
    today = beijing_today()
    run = _latest_daily_plan_research_trial_run(db, preferred_date=today)
    current_research_combo_candidate = _current_research_combo_candidate()
    if run is None:
        daily_plan_combo = {
            "status": "NO_DAILY_PLAN_COMBO",
            "readiness": "NO_ACTIVE_STOCK_TRIAL",
            "recommended_action": "RUN_DAILY_PLAN_TO_CREATE_OR_EXPAND_TRIAL",
            "target_slots": DailyPlanService.RESEARCH_TRIAL_RECOMMENDATION_LIMIT,
            "stock_slots": 0,
            "cash_reserve_slots": DailyPlanService.RESEARCH_TRIAL_RECOMMENDATION_LIMIT,
            "current_research_combo_candidate": current_research_combo_candidate,
            "forward_validation_eligible": False,
        }
        return {
            "daily_plan_combo": daily_plan_combo,
            "action_plan": _strategy_workbench_action_plan(daily_plan_combo),
            "sample_acquisition_plan": {
                "status": "NO_DAILY_PLAN_COMBO",
                "primary_action": "RUN_DAILY_PLAN_TO_CREATE_OR_EXPAND_TRIAL",
                "can_run_now": True,
                "target_endpoint": "/api/daily-plan/run",
                "target_method": "POST",
                "forward_validation_eligible": False,
            },
            "mature_preview": {},
            "iteration_backlog": [],
            "trial_recommendations": [],
            "current_research_combo_candidate": current_research_combo_candidate,
            "summary_mode": True,
            "bridge_mode": "FAST_SUMMARY",
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        }

    run_summary = run.summary_json or {}
    signal_date = run_summary.get("signal_date")
    if isinstance(signal_date, str):
        signal_date_value = date.fromisoformat(signal_date)
    else:
        signal_date_value = run.trade_date
        signal_date = run.trade_date.isoformat()
    rows = db.scalars(
        select(TradeThesisRecord)
        .where(TradeThesisRecord.signal_date == signal_date_value)
        .order_by(TradeThesisRecord.score.desc())
    ).all()
    research_rows = [
        row
        for row in rows
        if (row.features_json or {}).get("recommendation_tier") == "RESEARCH_TRIAL"
        and row.status in {"WAITING", "TRIGGERABLE", "RECOMMENDED"}
    ]
    target_slots = DailyPlanService.RESEARCH_TRIAL_RECOMMENDATION_LIMIT
    stock_slots = len(research_rows)
    pending_samples = stock_slots
    mature_samples = 0
    cash_reserve_slots = max(0, target_slots - stock_slots)
    observation_boundary = {
        "status": "PENDING_OBSERVATION_NOT_MATURE_OUTCOME",
        "source": "FAST_BRIDGE_DAILY_BARS",
        "scope": "PENDING_TRIAL_MONITORING_ONLY",
        "message": "轻量观察只读取当前待成熟试样的少量后续日线；不是成熟结果，不计正式前向。",
        "safe_to_trade": False,
        "forward_validation_eligible": False,
    }
    sleeve_counts = Counter(
        DailyPlanService._research_sleeve_key((row.features_json or {}).get("research_sleeve"), row.strategy_key)
        for row in research_rows
    )
    sleeve_targets = [
        {
            "research_sleeve": sleeve,
            "current_mature": 0,
            "current_pending": count,
            "minimum_gap": max(0, 5 - count),
            "target_gap": max(0, 20 - count),
            "acquisition_action": "WAIT_FOR_PENDING_TRIAL_MATURITY" if count else "GENERATE_MORE_DAILY_PLAN_TRIALS",
            "forward_validation_eligible": False,
        }
        for sleeve, count in sorted(sleeve_counts.items())
    ]
    priority_sleeve = next(
        (sleeve for sleeve in DailyPlanService.RESEARCH_TRIAL_SLEEVE_PRIORITY if sleeve_counts.get(sleeve)),
        next(iter(sleeve_counts), None),
    )
    monitoring_summary = _fast_pending_monitoring_summary(db, research_rows)
    monitoring_by_thesis_id = {
        item.get("thesis_id"): item
        for item in (monitoring_summary.get("items") or [])
        if item.get("thesis_id")
    }
    planned_limits = dict(DailyPlanService.RESEARCH_TRIAL_SLEEVE_LIMITS)
    allocation_status = "FILLED" if stock_slots >= target_slots and cash_reserve_slots == 0 else "PARTIAL_RESEARCH_COMBO"
    next_review_date = None
    preview_symbols = []
    trial_recommendations = []
    for row in research_rows:
        max_days = int(row.max_holding_days or 20)
        expected = row.signal_date + timedelta(days=max_days)
        review_date = DailyPlanService._next_weekday(expected)
        if next_review_date is None or review_date.isoformat() < next_review_date:
            next_review_date = review_date.isoformat()
        features = row.features_json or {}
        research_sleeve = DailyPlanService._research_sleeve_key(features.get("research_sleeve"), row.strategy_key)
        monitoring_item = monitoring_by_thesis_id.get(row.thesis_id) or {}
        preview_symbols.append(
            {
                "thesis_id": row.thesis_id,
                "symbol": row.symbol,
                "name": row.name,
                "research_sleeve": research_sleeve,
                "expected_maturity_date": expected.isoformat(),
                "review_available_date": review_date.isoformat(),
                "review_date_source": "WEEKDAY_FAST_SUMMARY",
                "forward_validation_eligible": False,
            }
        )
        trial_recommendations.append(
            {
                "thesis_id": row.thesis_id,
                "symbol": row.symbol,
                "name": row.name,
                "sector": row.sector,
                "status": row.status,
                "strategy_key": row.strategy_key,
                "strategy_version": row.strategy_version,
                "research_sleeve": research_sleeve,
                "route_regime": row.route_regime,
                "score": row.score,
                "signal_date": row.signal_date.isoformat(),
                "valid_until": row.valid_until.isoformat() if hasattr(row.valid_until, "isoformat") else row.valid_until,
                "reference_price": row.reference_price,
                "entry_low": row.entry_low,
                "entry_high": row.entry_high,
                "stop_loss": row.stop_loss,
                "take_profit_1": row.take_profit_1,
                "take_profit_2": row.take_profit_2,
                "max_holding_days": row.max_holding_days,
                "expected_return": row.expected_return,
                "historical_win_rate": row.historical_win_rate,
                "forward_validation_source": features.get("forward_validation_source"),
                "recommendation_tier": features.get("recommendation_tier"),
                "observation_status": observation_boundary["status"],
                "monitoring_status": monitoring_item.get("status"),
                "latest_trade_date": monitoring_item.get("latest_trade_date"),
                "latest_close": monitoring_item.get("latest_close"),
                "floating_return_pct": monitoring_item.get("floating_return_pct"),
                "reference_reclaim_status": monitoring_item.get("reference_reclaim_status"),
                "reference_reclaim_day": monitoring_item.get("reference_reclaim_day"),
                "observed_days": monitoring_item.get("observed_days"),
                "forward_validation_eligible": False,
            }
        )
    status = "RESEARCH_COMBO_RUNNING" if stock_slots == target_slots else "PARTIAL_RESEARCH_COMBO"
    if stock_slots == 0:
        status = "CASH_RESERVE_ONLY"
    sample_status = "SAMPLE_ACCUMULATION_RUNNING" if pending_samples else "NO_PENDING_TRIALS"
    daily_plan_combo = {
        "trade_date": run.trade_date.isoformat() if hasattr(run.trade_date, "isoformat") else run.trade_date,
        "run_id": run.run_id,
        "signal_date": signal_date,
        "status": status,
        "readiness": "RUNNING_RESEARCH_TRIAL" if stock_slots else "NO_ACTIVE_STOCK_TRIAL",
        "recommended_action": "WAIT_FOR_PENDING_TRIAL_MATURITY" if pending_samples else "RUN_DAILY_PLAN_TO_CREATE_OR_EXPAND_TRIAL",
        "priority_sleeve": priority_sleeve,
        "target_slots": target_slots,
        "stock_slots": stock_slots,
        "cash_reserve_slots": cash_reserve_slots,
        "slot_fill_ratio": round(stock_slots / target_slots, 4) if target_slots else None,
        "observed_ratio": (
            round(float(monitoring_summary.get("observed") or 0) / stock_slots, 4)
            if stock_slots
            else None
        ),
        "next_review_date": next_review_date,
        "monitoring_warning": monitoring_summary.get("early_warning"),
        "average_floating_return_pct": monitoring_summary.get("average_floating_return_pct"),
        "reference_reclaim_status": monitoring_summary.get("reference_reclaim_status"),
        "reference_reclaimed_count": monitoring_summary.get("reference_reclaimed_count"),
        "reference_reclaim_pending_count": monitoring_summary.get("reference_reclaim_pending_count"),
        "observation_status": observation_boundary["status"],
        "observation_source": observation_boundary["source"],
        "observation_scope": observation_boundary["scope"],
        "next_iteration_action": "WAIT_FOR_PENDING_TRIAL_MATURITY" if pending_samples else "RUN_DAILY_PLAN_TO_CREATE_OR_EXPAND_TRIAL",
        "reason_codes": ["FAST_SUMMARY_FROM_TRADE_THESES"],
        "forward_progress_status": "FORWARD_SAMPLE_INSUFFICIENT" if stock_slots else "NO_PENDING_TRIALS",
        "forward_progress_next_action": "ACCUMULATE_AND_MATURE_RESEARCH_TRIALS",
        "mature_samples": mature_samples,
        "pending_samples": pending_samples,
        "mature_sample_gap_minimum": max(0, 10 - mature_samples),
        "mature_sample_gap_target": max(0, 40 - mature_samples),
        "sample_plan_status": sample_status,
        "sample_plan_primary_action": "WAIT_FOR_PENDING_TRIAL_MATURITY" if pending_samples else "RUN_DAILY_PLAN_TO_CREATE_OR_EXPAND_TRIAL",
        "sample_plan_can_run_now": not pending_samples,
        "sample_plan_blocked_reason": "TRIAL_NOT_MATURE_YET" if pending_samples else None,
        "mature_preview_status": "FAST_SUMMARY_REVIEW_UPCOMING" if preview_symbols else None,
        "mature_preview_count": len(preview_symbols),
        "mature_preview_data_status": "FAST_SUMMARY_DATA_READINESS_DEFERRED" if preview_symbols else None,
        "mature_execution_status": "WAITING_FOR_REVIEW_DATE" if preview_symbols else None,
        "mature_execution_primary_action": "WAIT_UNTIL_NEXT_REVIEW_DATE" if preview_symbols else None,
        "mature_execution_can_execute_now": False,
        "projected_mature_after_review": len(preview_symbols),
        "projected_mature_sample_gap_minimum": max(0, 10 - len(preview_symbols)),
        "current_research_combo_candidate": current_research_combo_candidate,
        "forward_validation_eligible": False,
    }
    sample_plan = {
        "status": sample_status,
        "primary_action": daily_plan_combo["sample_plan_primary_action"],
        "can_run_now": daily_plan_combo["sample_plan_can_run_now"],
        "blocked_reason": daily_plan_combo["sample_plan_blocked_reason"],
        "priority_sleeve": priority_sleeve,
        "next_review_date": next_review_date,
        "target_slots": target_slots,
        "stock_slots": stock_slots,
        "cash_reserve_slots": cash_reserve_slots,
        "mature_samples": mature_samples,
        "pending_samples": pending_samples,
        "minimum_required_mature_samples": 10,
        "target_required_mature_samples": 40,
        "mature_sample_gap_minimum": daily_plan_combo["mature_sample_gap_minimum"],
        "mature_sample_gap_target": daily_plan_combo["mature_sample_gap_target"],
        "sleeve_targets": sleeve_targets,
        "message": "轻量桥只读取已保存今日计划研究试样和最小后续日线，不计算完整准备度或真实成熟结果。",
        "monitoring_summary": monitoring_summary,
        "forward_validation_eligible": False,
    }
    mature_preview = {
        "status": "FAST_SUMMARY_REVIEW_UPCOMING" if preview_symbols else "NO_PENDING_TRIALS",
        "primary_action": "WAIT_UNTIL_NEXT_REVIEW_DATE" if preview_symbols else "RUN_DAILY_PLAN_TO_CREATE_OR_EXPAND_TRIAL",
        "can_run_now": False,
        "blocked_reason": "TRIAL_NOT_MATURE_YET" if preview_symbols else "NO_PENDING_TRIALS",
        "next_review_date": next_review_date,
        "preview_count": len(preview_symbols),
        "current_mature": mature_samples,
        "projected_mature_after_review": len(preview_symbols),
        "current_mature_sample_gap_minimum": daily_plan_combo["mature_sample_gap_minimum"],
        "projected_mature_sample_gap_minimum": daily_plan_combo["projected_mature_sample_gap_minimum"],
        "data_readiness": {
            "status": "FAST_SUMMARY_DATA_READINESS_DEFERRED" if preview_symbols else "NO_PENDING_TRIALS",
            "ready_count": 0,
            "waiting_count": len(preview_symbols),
            "missing_count": 0,
            "items": [],
            "forward_validation_eligible": False,
        },
        "execution_plan": {
            "status": "WAITING_FOR_REVIEW_DATE" if preview_symbols else "NO_PENDING_TRIALS",
            "primary_action": "WAIT_UNTIL_NEXT_REVIEW_DATE" if preview_symbols else "RUN_DAILY_PLAN_TO_CREATE_OR_EXPAND_TRIAL",
            "can_execute_now": False,
            "blocked_reason": "TRIAL_NOT_MATURE_YET" if preview_symbols else "NO_PENDING_TRIALS",
            "forward_validation_eligible": False,
        },
        "preview_symbols": preview_symbols,
        "message": "轻量桥使用工作日估算复盘日；完整日线准备度请打开今日计划或使用完整桥。",
        "forward_validation_eligible": False,
    }
    return {
        "trade_date": daily_plan_combo["trade_date"],
        "run_id": daily_plan_combo["run_id"],
        "signal_date": daily_plan_combo["signal_date"],
        "status": daily_plan_combo["status"],
        "combo_status": daily_plan_combo["status"],
        "readiness": daily_plan_combo["readiness"],
        "trial_count": stock_slots,
        "target_slots": target_slots,
        "stock_slots": stock_slots,
        "cash_reserve_slots": cash_reserve_slots,
        "pending_samples": pending_samples,
        "mature_samples": mature_samples,
        "next_review_date": next_review_date,
        "priority_sleeve": priority_sleeve,
        "recommended_action": daily_plan_combo["recommended_action"],
        "observation_status": observation_boundary["status"],
        "daily_plan_combo": daily_plan_combo,
        "action_plan": _strategy_workbench_action_plan(daily_plan_combo),
        "sample_acquisition_plan": sample_plan,
        "mature_preview": mature_preview,
        "iteration_backlog": [],
        "trial_recommendations": trial_recommendations,
        "pending_monitoring": monitoring_summary.get("items") or [],
        "monitoring_summary": monitoring_summary,
        "observation_boundary": observation_boundary,
        "current_research_combo_candidate": current_research_combo_candidate,
        "regime_allocation": {
            "status": allocation_status,
            "planned_sleeve_limits": planned_limits,
            "actual_sleeve_counts": dict(sorted(sleeve_counts.items())),
            "stock_slots": stock_slots,
            "cash_reserve_slots": cash_reserve_slots,
            "forward_validation_eligible": False,
        },
        "summary_mode": True,
        "bridge_mode": "FAST_SUMMARY",
        "safe_to_trade": False,
        "forward_validation_eligible": False,
    }


def _daily_plan_research_combo_snapshot(db: Session, service: DailyPlanService) -> dict[str, object]:
    active_run = _latest_daily_plan_research_trial_run(db, preferred_date=beijing_today())
    plan = service.get(active_run.trade_date if active_run is not None else _default_daily_plan_trade_date(db))
    combo = plan.get("research_combo_summary") or {}
    if not combo.get("status") and not combo.get("portfolio_status"):
        latest_combo_date = db.scalar(
            select(DailyPlanRunRecord.trade_date)
            .where(DailyPlanRunRecord.status == "COMPLETED")
            .order_by(DailyPlanRunRecord.trade_date.desc())
            .limit(1)
        )
        if latest_combo_date:
            plan = service.get(latest_combo_date)
            combo = plan.get("research_combo_summary") or {}
    return {"plan": plan, "combo": combo}


def _rework_task_digest(task: dict[str, object]) -> dict[str, object]:
    return {
        "code": task.get("code"),
        "label": task.get("label"),
        "trigger": task.get("trigger"),
        "gate": task.get("gate"),
        "recommended_action": task.get("recommended_action"),
        "target_endpoint": task.get("target_endpoint"),
        "target_method": task.get("target_method"),
        "metric_focus": task.get("metric_focus") or [],
        "sample_count": task.get("sample_count"),
        "reclaim_rate": task.get("reclaim_rate"),
        "reclaim_managed_average_return": task.get("reclaim_managed_average_return"),
        "failed_reclaim_managed_average_return": task.get("failed_reclaim_managed_average_return"),
        "first_day_exit_average_return": task.get("first_day_exit_average_return"),
        "average_return_delta_vs_managed_loss": task.get("average_return_delta_vs_managed_loss"),
        "historical_recommended_action": task.get("historical_recommended_action"),
        "forward_validation_eligible": False,
    }


def _sleeve_by_name(combo: dict[str, object], research_sleeve: object) -> dict[str, object]:
    for sleeve in combo.get("sleeves") or []:
        if isinstance(sleeve, dict) and sleeve.get("research_sleeve") == research_sleeve:
            return sleeve
    return {}


def _pending_watch_decision(comparison: dict[str, object]) -> dict[str, object]:
    def as_int(value: object) -> int:
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    pending = as_int(comparison.get("pending_total"))
    observed = as_int(comparison.get("observed"))
    negative = as_int(comparison.get("negative_count"))
    historical_status = comparison.get("historical_status")
    first_day_status = comparison.get("first_day_status")
    reclaim_status = comparison.get("reference_reclaim_status")
    reason_codes: list[str] = []

    if historical_status == "HISTORICAL_REPLAY_REWORK_WARNING":
        reason_codes.append("HISTORICAL_REPLAY_REWORK_WARNING")
    if first_day_status == "FIRST_DAY_LOSS_HISTORICAL_WEAKNESS":
        reason_codes.append("FIRST_DAY_LOSS_HISTORICAL_WEAKNESS")
    if observed and negative == observed:
        reason_codes.append("ALL_PENDING_FLOATING_LOSS")
    elif negative > 0:
        reason_codes.append("SOME_PENDING_FLOATING_LOSS")
    if reclaim_status == "ALL_REFERENCE_RECLAIM_PENDING":
        reason_codes.append("ALL_REFERENCE_RECLAIM_PENDING")
    elif reclaim_status == "MIXED_REFERENCE_RECLAIM_WEAKNESS":
        reason_codes.append("MIXED_REFERENCE_RECLAIM_WEAKNESS")

    if pending <= 0:
        status = "WATCH_NO_PENDING_TRIAL"
        primary_action = "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
        priority = "LOW"
        message = "当前没有待成熟研究试样，等待新试样或成熟反馈。"
    elif {"ALL_PENDING_FLOATING_LOSS", "ALL_REFERENCE_RECLAIM_PENDING"} <= set(reason_codes) and historical_status:
        status = "WATCH_PRIORITY_RECLAIM_AND_FLOATING_LOSS"
        primary_action = "WAIT_FOR_MATURE_AND_MONITOR_RECLAIM"
        priority = "HIGH"
        message = "待成熟表现与历史弱点同向，优先监控参考价收回和浮亏，但仍需等待成熟结果。"
    elif negative > 0 or reclaim_status in {"ALL_REFERENCE_RECLAIM_PENDING", "MIXED_REFERENCE_RECLAIM_WEAKNESS"}:
        status = "WATCH_PENDING_WEAKNESS"
        primary_action = "WAIT_FOR_MATURE_AND_MONITOR_PENDING_WEAKNESS"
        priority = "MEDIUM"
        message = "待成熟路径已有弱势信号，保持只读监控并等待真实成熟结果。"
    else:
        status = "WATCH_NORMAL_PENDING"
        primary_action = "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
        priority = "LOW"
        message = "pending 路径暂未触发额外弱势观察，继续等待样本成熟。"

    return {
        "status": status,
        "primary_action": primary_action,
        "priority": priority,
        "reason_codes": reason_codes,
        "message": message,
        "can_act_now": False,
        "blocked_reason": "TRIAL_NOT_MATURE_YET",
        "safe_to_trade": False,
        "forward_validation_eligible": False,
    }


def _pending_rework_comparison_digest(sleeve: dict[str, object]) -> dict[str, object]:
    monitoring = sleeve.get("monitoring_summary") if isinstance(sleeve.get("monitoring_summary"), dict) else {}
    historical = sleeve.get("historical_replay_context") if isinstance(sleeve.get("historical_replay_context"), dict) else {}
    first_day = monitoring.get("historical_first_day_context") if isinstance(monitoring.get("historical_first_day_context"), dict) else {}
    exit_experiment = (
        first_day.get("first_day_loss_exit_experiment")
        if isinstance(first_day.get("first_day_loss_exit_experiment"), dict)
        else {}
    )
    reclaim_experiment = (
        first_day.get("first_day_reclaim_wait_experiment")
        if isinstance(first_day.get("first_day_reclaim_wait_experiment"), dict)
        else {}
    )
    comparison = {
        "status": "PENDING_VS_HISTORICAL_WARNING_READY" if historical else "NO_HISTORICAL_WARNING_CONTEXT",
        "pending_total": monitoring.get("total_pending") or sleeve.get("pending") or 0,
        "observed": monitoring.get("observed") or 0,
        "negative_count": monitoring.get("negative_count") or 0,
        "positive_count": monitoring.get("positive_count") or 0,
        "average_floating_return_pct": monitoring.get("average_floating_return_pct"),
        "worst_floating_return_pct": monitoring.get("worst_floating_return_pct"),
        "best_floating_return_pct": monitoring.get("best_floating_return_pct"),
        "reference_reclaim_status": monitoring.get("reference_reclaim_status"),
        "reference_reclaimed_count": monitoring.get("reference_reclaimed_count") or 0,
        "reference_reclaim_pending_count": monitoring.get("reference_reclaim_pending_count") or 0,
        "historical_status": historical.get("status"),
        "historical_managed_sample_count": historical.get("managed_sample_count"),
        "historical_managed_win_rate": historical.get("managed_win_rate"),
        "historical_managed_average_return": historical.get("managed_average_return"),
        "first_day_status": first_day.get("status"),
        "first_day_loss_sample_count": (first_day.get("first_day_loss") or {}).get("sample_count")
        if isinstance(first_day.get("first_day_loss"), dict)
        else None,
        "first_day_loss_managed_average_return": (first_day.get("first_day_loss") or {}).get("managed_average_return")
        if isinstance(first_day.get("first_day_loss"), dict)
        else None,
        "exit_rule_gate": exit_experiment.get("gate"),
        "exit_rule_delta_vs_managed_loss": exit_experiment.get("average_return_delta_vs_managed_loss"),
        "reclaim_gate": reclaim_experiment.get("gate"),
        "reclaim_rate": reclaim_experiment.get("reclaim_rate"),
        "summary_action": "WAIT_FOR_MATURE_BUT_MONITOR_RECLAIM_AND_FLOATING_LOSS",
        "safe_to_trade": False,
        "forward_validation_eligible": False,
    }
    comparison["watch_decision"] = _pending_watch_decision(comparison)
    return comparison


def _rework_plan_digest(item: dict[str, object], *, combo: dict[str, object] | None = None) -> dict[str, object]:
    plan = item.get("rework_experiment_plan") if isinstance(item.get("rework_experiment_plan"), dict) else {}
    tasks = [_rework_task_digest(task) for task in (plan.get("tasks") or []) if isinstance(task, dict)]
    sleeve_detail = _sleeve_by_name(combo or {}, item.get("research_sleeve"))
    return {
        "research_sleeve": item.get("research_sleeve"),
        "status": plan.get("status") or "NO_REWORK_EXPERIMENT_REQUIRED",
        "primary_action": plan.get("primary_action"),
        "priority": plan.get("priority") or item.get("research_priority"),
        "recommended_action": item.get("recommended_action"),
        "quality_status": item.get("quality_status") or item.get("iteration_quality_status"),
        "mature": item.get("mature") or 0,
        "pending": item.get("pending") or 0,
        "next_review_date": item.get("next_review_date"),
        "reason_codes": item.get("reason_codes") or [],
        "historical_replay_status": item.get("historical_replay_status"),
        "pending_comparison": _pending_rework_comparison_digest(sleeve_detail),
        "tasks": tasks,
        "task_count": len(tasks),
        "safe_to_trade": False,
        "forward_validation_eligible": False,
    }


def _rework_post_mature_decision_digest(combo: dict[str, object], sleeves: list[dict[str, object]]) -> dict[str, object]:
    mature_preview = combo.get("mature_preview") if isinstance(combo.get("mature_preview"), dict) else {}
    existing = (
        mature_preview.get("post_mature_decision_plan")
        if isinstance(mature_preview.get("post_mature_decision_plan"), dict)
        else {}
    )
    if existing:
        decision_plan = dict(existing)
    else:
        projected_mature = sum(int(sleeve.get("mature") or 0) + int(sleeve.get("pending") or 0) for sleeve in sleeves)
        projected_pending = 0
        decision_plan = {
            "status": "POST_MATURE_COMPARE_PENDING" if sleeves else "POST_MATURE_NO_BATCH",
            "primary_action": "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY" if sleeves else "CREATE_RESEARCH_TRIALS",
            "can_compare_now": False,
            "projected_mature_after_review": projected_mature,
            "projected_pending_after_review": projected_pending,
            "projected_mature_sample_gap_minimum": None,
            "sleeve_rules": [],
            "required_outcome_fields": [
                "maturity_status",
                "managed_return",
                "managed_holding_days",
                "mae_pct",
                "mfe_pct",
                "research_sleeve",
            ],
            "decision_order": [
                "RUN_OR_WAIT_FOR_MATURE_OUTCOME",
                "COMPARE_SLEEVE_MANAGED_WIN_RATE_AND_RETURN",
                "KEEP_EXPAND_OR_REWORK_DAILY_PLAN_ALLOCATION",
                "KEEP_RESEARCH_TRIAL_BOUNDARY_UNTIL_FORMAL_FORWARD_ELIGIBLE",
            ],
            "message": "等待真实研究试样成熟后再按策略腿路径胜率、路径收益和样本数决定保留或重做配额。",
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        }

    sleeve_rule_by_name = {
        rule.get("research_sleeve"): rule
        for rule in (decision_plan.get("sleeve_rules") or [])
        if isinstance(rule, dict)
    }
    fallback_rules = []
    for sleeve in sleeves:
        research_sleeve = sleeve.get("research_sleeve")
        if research_sleeve in sleeve_rule_by_name:
            continue
        fallback_rules.append(
            {
                "research_sleeve": research_sleeve,
                "incoming_samples": sleeve.get("pending") or 0,
                "minimum_mature_samples": ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES,
                "target_mature_samples": ResearchWorkspaceService.RESEARCH_TRIAL_TARGET_MATURE_SLEEVE_SAMPLES,
                "minimum_managed_win_rate": ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE,
                "minimum_managed_return": ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN,
                "pass_action": "KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED",
                "fail_action": "REWORK_EXIT_OR_REPLACE_SLEEVE",
            }
        )
    if fallback_rules:
        decision_plan["sleeve_rules"] = list(decision_plan.get("sleeve_rules") or []) + fallback_rules

    priority_rule = (decision_plan.get("sleeve_rules") or [{}])[0] if decision_plan.get("sleeve_rules") else {}
    decision_plan["summary"] = {
        "priority_sleeve": priority_rule.get("research_sleeve"),
        "pass_action": priority_rule.get("pass_action"),
        "fail_action": priority_rule.get("fail_action"),
        "decision_order": decision_plan.get("decision_order") or [],
        "required_outcome_fields": decision_plan.get("required_outcome_fields") or [],
        "safe_to_trade": False,
        "forward_validation_eligible": False,
    }
    decision_plan["safe_to_trade"] = False
    decision_plan["forward_validation_eligible"] = False
    return decision_plan


def _average(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _rework_outcome_comparison_digest(
    db: Session,
    *,
    combo: dict[str, object],
    sleeves: list[dict[str, object]],
    post_mature_decision_plan: dict[str, object],
) -> dict[str, object]:
    mature_preview = combo.get("mature_preview") if isinstance(combo.get("mature_preview"), dict) else {}
    preview_symbols = [
        item
        for item in (mature_preview.get("preview_symbols") or [])
        if isinstance(item, dict) and item.get("thesis_id")
    ]
    thesis_ids = [str(item.get("thesis_id")) for item in preview_symbols]
    outcomes = (
        list(
            db.scalars(
                select(RecommendationOutcomeRecord).where(
                    RecommendationOutcomeRecord.thesis_id.in_(thesis_ids)
                )
            ).all()
        )
        if thesis_ids
        else []
    )
    outcome_by_thesis_id = {outcome.thesis_id: outcome for outcome in outcomes}
    mature_outcomes = [outcome for outcome in outcomes if outcome.maturity_status == "MATURE"]
    missing_ids = [thesis_id for thesis_id in thesis_ids if thesis_id not in outcome_by_thesis_id]
    pending_ids = [
        outcome.thesis_id
        for outcome in outcomes
        if outcome.maturity_status != "MATURE"
    ]

    if not thesis_ids:
        status = "OUTCOME_COMPARISON_NO_EXPECTED_BATCH"
        primary_action = "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
    elif len(mature_outcomes) < len(thesis_ids):
        status = "OUTCOME_COMPARISON_WAITING_FOR_MATURE"
        primary_action = "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
    else:
        status = "OUTCOME_COMPARISON_READY"
        primary_action = "COMPARE_OUTCOME_WITH_HISTORICAL_WARNING"

    rules_by_sleeve = {
        rule.get("research_sleeve"): rule
        for rule in (post_mature_decision_plan.get("sleeve_rules") or [])
        if isinstance(rule, dict)
    }
    sleeve_inputs: dict[str, list[dict[str, object]]] = {}
    for item in preview_symbols:
        sleeve_inputs.setdefault(str(item.get("research_sleeve") or ""), []).append(item)

    sleeve_comparisons = []
    for sleeve in sleeves:
        research_sleeve = str(sleeve.get("research_sleeve") or "")
        expected_items = sleeve_inputs.get(research_sleeve, [])
        expected_ids = [str(item.get("thesis_id")) for item in expected_items if item.get("thesis_id")]
        sleeve_outcomes = [outcome_by_thesis_id[thesis_id] for thesis_id in expected_ids if thesis_id in outcome_by_thesis_id]
        sleeve_mature = [outcome for outcome in sleeve_outcomes if outcome.maturity_status == "MATURE"]
        managed_returns = [
            float((outcome.details_json or {}).get("managed_return"))
            for outcome in sleeve_mature
            if (outcome.details_json or {}).get("managed_return") is not None
        ]
        rule = rules_by_sleeve.get(research_sleeve) or {}
        min_win_rate = rule.get("minimum_managed_win_rate")
        min_return = rule.get("minimum_managed_return")
        managed_win_rate = (
            sum(value > 0 for value in managed_returns) / len(managed_returns) * 100
            if managed_returns
            else None
        )
        managed_average_return = _average(managed_returns)
        if len(sleeve_mature) < len(expected_ids):
            decision_status = "OUTCOME_COMPARISON_WAITING_FOR_MATURE"
            recommended_action = "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
        elif (
            managed_win_rate is not None
            and managed_average_return is not None
            and min_win_rate is not None
            and min_return is not None
            and managed_win_rate >= float(min_win_rate)
            and managed_average_return >= float(min_return)
        ):
            decision_status = "OUTCOME_COMPARISON_PASS"
            recommended_action = rule.get("pass_action") or "KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED"
        else:
            decision_status = "OUTCOME_COMPARISON_FAIL"
            recommended_action = rule.get("fail_action") or "REWORK_EXIT_OR_REPLACE_SLEEVE"
        historical = (sleeve.get("pending_comparison") or {}) if isinstance(sleeve.get("pending_comparison"), dict) else {}
        sleeve_comparisons.append(
            {
                "research_sleeve": research_sleeve,
                "status": decision_status,
                "recommended_action": recommended_action,
                "expected_count": len(expected_ids),
                "outcome_count": len(sleeve_outcomes),
                "mature_count": len(sleeve_mature),
                "missing_count": max(0, len(expected_ids) - len(sleeve_outcomes)),
                "pending_count": sum(1 for outcome in sleeve_outcomes if outcome.maturity_status != "MATURE"),
                "managed_win_rate": managed_win_rate,
                "managed_average_return": managed_average_return,
                "minimum_managed_win_rate": min_win_rate,
                "minimum_managed_return": min_return,
                "historical_managed_win_rate": historical.get("historical_managed_win_rate"),
                "historical_managed_average_return": historical.get("historical_managed_average_return"),
                "first_day_loss_managed_average_return": historical.get("first_day_loss_managed_average_return"),
                "expected_thesis_ids": expected_ids,
                "safe_to_trade": False,
                "forward_validation_eligible": False,
            }
        )

    pass_count = sum(1 for item in sleeve_comparisons if item.get("status") == "OUTCOME_COMPARISON_PASS")
    fail_count = sum(1 for item in sleeve_comparisons if item.get("status") == "OUTCOME_COMPARISON_FAIL")
    waiting_count = sum(
        1 for item in sleeve_comparisons if item.get("status") == "OUTCOME_COMPARISON_WAITING_FOR_MATURE"
    )
    if not thesis_ids:
        decision_status = "OUTCOME_COMPARISON_NO_EXPECTED_BATCH"
        decision_action = "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
    elif waiting_count:
        decision_status = "OUTCOME_COMPARISON_WAITING_FOR_MATURE"
        decision_action = "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
    elif fail_count:
        decision_status = "OUTCOME_COMPARISON_FAIL"
        decision_action = "REWORK_EXIT_OR_REPLACE_SLEEVE"
    elif pass_count:
        decision_status = "OUTCOME_COMPARISON_PASS"
        decision_action = "KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED"
    else:
        decision_status = status
        decision_action = primary_action

    return {
        "status": status,
        "primary_action": primary_action,
        "decision_status": decision_status,
        "decision_action": decision_action,
        "expected_count": len(thesis_ids),
        "outcome_count": len(outcomes),
        "mature_count": len(mature_outcomes),
        "missing_count": len(missing_ids),
        "pending_count": len(pending_ids),
        "pass_count": pass_count,
        "fail_count": fail_count,
        "waiting_count": waiting_count,
        "missing_thesis_ids": missing_ids,
        "pending_thesis_ids": pending_ids,
        "required_outcome_fields": post_mature_decision_plan.get("required_outcome_fields") or [],
        "sleeves": sleeve_comparisons,
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "message": "等待复盘服务生成真实成熟结果后，再与历史预警、路径胜率和路径收益对照。",
    }


def _rework_next_experiment_plan(
    outcome_comparison: dict[str, object],
    sleeves: list[dict[str, object]],
) -> dict[str, object]:
    decision_status = outcome_comparison.get("decision_status")
    if decision_status == "OUTCOME_COMPARISON_WAITING_FOR_MATURE":
        return {
            "status": "NEXT_EXPERIMENT_WAIT_FOR_MATURE_OUTCOME",
            "primary_action": "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY",
            "queue": [],
            "queue_count": 0,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        }
    if decision_status == "OUTCOME_COMPARISON_PASS":
        return {
            "status": "NEXT_EXPERIMENT_NOT_REQUIRED_OUTCOME_PASS",
            "primary_action": "KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED",
            "queue": [],
            "queue_count": 0,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        }

    failed_sleeves = {
        item.get("research_sleeve"): item
        for item in (outcome_comparison.get("sleeves") or [])
        if isinstance(item, dict) and item.get("status") == "OUTCOME_COMPARISON_FAIL"
    }
    if decision_status != "OUTCOME_COMPARISON_FAIL" or not failed_sleeves:
        return {
            "status": "NEXT_EXPERIMENT_NOT_READY",
            "primary_action": outcome_comparison.get("decision_action") or "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY",
            "queue": [],
            "queue_count": 0,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        }

    task_priority = {
        "TEST_FIRST_DAY_LOSS_EXIT_RULE": (10, "HIGH"),
        "TEST_REFERENCE_RECLAIM_WAIT_RULE": (20, "HIGH"),
        "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION": (30, "MEDIUM"),
    }
    fallback_action = {
        "TEST_FIRST_DAY_LOSS_EXIT_RULE": "TEST_FIRST_DAY_LOSS_EXIT_RULE",
        "TEST_REFERENCE_RECLAIM_WAIT_RULE": "TEST_REFERENCE_RECLAIM_WAIT_RULE",
        "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION": "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION",
    }
    queue: list[dict[str, object]] = []
    for sleeve in sleeves:
        research_sleeve = sleeve.get("research_sleeve")
        if research_sleeve not in failed_sleeves:
            continue
        failed = failed_sleeves.get(research_sleeve) or {}
        for task in sleeve.get("tasks") or []:
            if not isinstance(task, dict):
                continue
            code = str(task.get("code") or "")
            if code not in task_priority:
                continue
            order, priority = task_priority[code]
            queue.append(
                {
                    "status": "NEXT_EXPERIMENT_READY_AFTER_OUTCOME_FAIL",
                    "research_sleeve": research_sleeve,
                    "code": code,
                    "label": task.get("label"),
                    "priority": priority,
                    "sort_order": order,
                    "recommended_action": task.get("recommended_action") or fallback_action.get(code),
                    "trigger": "AFTER_OUTCOME_COMPARISON_FAIL",
                    "source": "OUTCOME_COMPARISON_FAIL",
                    "reason_codes": [
                        "OUTCOME_COMPARISON_FAIL",
                        "HISTORICAL_REPLAY_REWORK_WARNING",
                        code,
                    ],
                    "managed_win_rate": failed.get("managed_win_rate"),
                    "managed_average_return": failed.get("managed_average_return"),
                    "minimum_managed_win_rate": failed.get("minimum_managed_win_rate"),
                    "minimum_managed_return": failed.get("minimum_managed_return"),
                    "target_endpoint": task.get("target_endpoint"),
                    "target_method": task.get("target_method"),
                    "can_run_now": False,
                    "blocked_reason": "REQUIRES_EXPERIMENT_IMPLEMENTATION_OR_ON_DEMAND_EVIDENCE",
                    "safe_to_trade": False,
                    "forward_validation_eligible": False,
                }
            )

    queue.sort(key=lambda item: (item.get("sort_order") or 999, str(item.get("code") or "")))
    for item in queue:
        item.pop("sort_order", None)
    return {
        "status": "NEXT_EXPERIMENT_READY_AFTER_OUTCOME_FAIL",
        "primary_action": "REWORK_EXIT_OR_REPLACE_SLEEVE",
        "queue": queue,
        "queue_count": len(queue),
        "safe_to_trade": False,
        "forward_validation_eligible": False,
    }


def _rework_experiment_readiness_plan(
    *,
    outcome_comparison: dict[str, object],
    sleeves: list[dict[str, object]],
    mature_execution_plan: dict[str, object],
) -> dict[str, object]:
    decision_status = outcome_comparison.get("decision_status")
    if not sleeves:
        return {
            "status": "EXPERIMENT_READINESS_NO_REWORK_TASK",
            "primary_action": "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY",
            "ready_count": 0,
            "waiting_count": 0,
            "refreshable_count": 0,
            "blocked_count": 0,
            "items": [],
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        }

    task_priority = {
        "COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING": (5, "HIGH"),
        "TEST_FIRST_DAY_LOSS_EXIT_RULE": (10, "HIGH"),
        "TEST_REFERENCE_RECLAIM_WAIT_RULE": (20, "HIGH"),
        "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION": (30, "MEDIUM"),
    }
    items: list[dict[str, object]] = []
    for sleeve in sleeves:
        research_sleeve = sleeve.get("research_sleeve")
        pending_comparison = (
            sleeve.get("pending_comparison") if isinstance(sleeve.get("pending_comparison"), dict) else {}
        )
        watch_decision = (
            pending_comparison.get("watch_decision")
            if isinstance(pending_comparison.get("watch_decision"), dict)
            else {}
        )
        for task in sleeve.get("tasks") or []:
            if not isinstance(task, dict):
                continue
            code = str(task.get("code") or "")
            order, priority = task_priority.get(code, (90, "LOW"))
            target_endpoint = task.get("target_endpoint")
            if code == "COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING":
                if decision_status in {"OUTCOME_COMPARISON_PASS", "OUTCOME_COMPARISON_FAIL"}:
                    status = "EXPERIMENT_READY_OUTCOME_AVAILABLE"
                    primary_action = outcome_comparison.get("decision_action") or task.get("recommended_action")
                    can_run_now = False
                    blocked_reason = "OUTCOME_ALREADY_MATURE"
                elif mature_execution_plan.get("can_execute_now") is True:
                    status = "EXPERIMENT_REFRESHABLE_RUN_MATURE_FIRST"
                    primary_action = mature_execution_plan.get("primary_action") or "RUN_MATURE_AND_COMPARE_OUTCOME"
                    can_run_now = True
                    blocked_reason = None
                    target_endpoint = mature_execution_plan.get("target_endpoint") or target_endpoint
                else:
                    status = "EXPERIMENT_WAITING_FOR_MATURE_OUTCOME"
                    primary_action = "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
                    can_run_now = False
                    blocked_reason = mature_execution_plan.get("blocked_reason") or "TRIAL_NOT_MATURE_YET"
            elif code == "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION":
                status = "EXPERIMENT_EVIDENCE_REFRESHABLE"
                primary_action = task.get("recommended_action") or "TEST_ALLOCATION_WITH_REPLACEMENT_SLEEVE"
                can_run_now = True
                blocked_reason = None
            elif code in {"TEST_FIRST_DAY_LOSS_EXIT_RULE", "TEST_REFERENCE_RECLAIM_WAIT_RULE"}:
                status = "EXPERIMENT_HISTORICAL_EVIDENCE_READY_WAIT_LIVE_OUTCOME"
                primary_action = task.get("recommended_action") or code
                can_run_now = False
                blocked_reason = "WAIT_FOR_LIVE_MATURITY_BEFORE_EXIT_RULE"
            else:
                status = "EXPERIMENT_NOT_IMPLEMENTED"
                primary_action = task.get("recommended_action") or code
                can_run_now = False
                blocked_reason = "REQUIRES_EXPERIMENT_IMPLEMENTATION_OR_ON_DEMAND_EVIDENCE"

            items.append(
                {
                    "status": status,
                    "research_sleeve": research_sleeve,
                    "code": code,
                    "label": task.get("label"),
                    "priority": priority,
                    "sort_order": order,
                    "primary_action": primary_action,
                    "can_run_now": can_run_now,
                    "target_endpoint": target_endpoint,
                    "target_method": task.get("target_method") or (
                        mature_execution_plan.get("target_method")
                        if code == "COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING"
                        else None
                    ),
                    "blocked_reason": blocked_reason,
                    "gate": task.get("gate"),
                    "sample_count": task.get("sample_count"),
                    "reclaim_rate": task.get("reclaim_rate"),
                    "reclaim_managed_average_return": task.get("reclaim_managed_average_return"),
                    "failed_reclaim_managed_average_return": task.get("failed_reclaim_managed_average_return"),
                    "first_day_exit_average_return": task.get("first_day_exit_average_return"),
                    "average_return_delta_vs_managed_loss": task.get("average_return_delta_vs_managed_loss"),
                    "metric_focus": task.get("metric_focus") or [],
                    "watch_status": watch_decision.get("status"),
                    "reason_codes": [
                        reason
                        for reason in [
                            pending_comparison.get("historical_status"),
                            pending_comparison.get("first_day_status"),
                            watch_decision.get("status"),
                            status,
                        ]
                        if reason
                    ],
                    "safe_to_trade": False,
                    "forward_validation_eligible": False,
                }
            )

    items.sort(key=lambda item: (item.get("sort_order") or 999, str(item.get("code") or "")))
    for item in items:
        item.pop("sort_order", None)
    ready_statuses = {
        "EXPERIMENT_READY_OUTCOME_AVAILABLE",
        "EXPERIMENT_HISTORICAL_EVIDENCE_READY_WAIT_LIVE_OUTCOME",
        "EXPERIMENT_EVIDENCE_REFRESHABLE",
    }
    ready_count = sum(1 for item in items if item.get("status") in ready_statuses)
    refreshable_count = sum(1 for item in items if item.get("can_run_now") is True)
    waiting_count = sum(1 for item in items if item.get("status") == "EXPERIMENT_WAITING_FOR_MATURE_OUTCOME")
    blocked_count = sum(1 for item in items if item.get("blocked_reason"))
    if decision_status == "OUTCOME_COMPARISON_FAIL":
        status = "EXPERIMENT_READINESS_READY_AFTER_OUTCOME_FAIL"
        primary_action = "RUN_NEXT_EXPERIMENT_QUEUE"
    elif refreshable_count:
        status = "EXPERIMENT_READINESS_HAS_REFRESHABLE_EVIDENCE"
        primary_action = "REFRESH_ON_DEMAND_EVIDENCE_WHILE_WAITING_MATURE"
    elif waiting_count:
        status = "EXPERIMENT_READINESS_WAIT_FOR_MATURE_OUTCOME"
        primary_action = "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
    else:
        status = "EXPERIMENT_READINESS_READY_FOR_REVIEW"
        primary_action = "KEEP_REWORK_EVIDENCE_READY"
    return {
        "status": status,
        "primary_action": primary_action,
        "ready_count": ready_count,
        "waiting_count": waiting_count,
        "refreshable_count": refreshable_count,
        "blocked_count": blocked_count,
        "items": items,
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "message": "该计划只说明复核实验取证准备度；pending 阶段不采用退出或配额规则，不自动交易。",
    }


def _rework_mature_execution_plan(
    *,
    combo: dict[str, object],
    plan: dict[str, object],
    outcome_comparison: dict[str, object],
) -> dict[str, object]:
    next_review_date = (combo.get("review_schedule") or {}).get("next_review_date")
    mature_preview = combo.get("mature_preview") if isinstance(combo.get("mature_preview"), dict) else {}
    execution_plan = mature_preview.get("execution_plan") if isinstance(mature_preview.get("execution_plan"), dict) else {}
    expected_count = int(outcome_comparison.get("expected_count") or 0)
    mature_count = int(outcome_comparison.get("mature_count") or 0)
    missing_count = int(outcome_comparison.get("missing_count") or 0)
    trade_date = plan.get("trade_date")
    trade_date_text = trade_date.isoformat() if hasattr(trade_date, "isoformat") else trade_date

    if outcome_comparison.get("decision_status") in {"OUTCOME_COMPARISON_PASS", "OUTCOME_COMPARISON_FAIL"}:
        status = "MATURE_EXECUTION_ALREADY_MATURE"
        primary_action = outcome_comparison.get("decision_action")
        can_execute_now = False
        blocked_reason = "OUTCOME_ALREADY_MATURE"
    elif not expected_count:
        status = "MATURE_EXECUTION_NO_EXPECTED_BATCH"
        primary_action = "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
        can_execute_now = False
        blocked_reason = "NO_EXPECTED_MATURE_BATCH"
    elif execution_plan.get("can_execute_now") is True:
        status = execution_plan.get("status") or "MATURE_EXECUTION_READY"
        primary_action = execution_plan.get("primary_action") or "RUN_MATURE_AND_COMPARE_OUTCOME"
        can_execute_now = True
        blocked_reason = None
    else:
        status = execution_plan.get("status") or "MATURE_EXECUTION_WAIT_FOR_REVIEW_DATE"
        primary_action = execution_plan.get("primary_action") or "WAIT_FOR_REVIEW_DATE_AND_DAILY_BARS"
        can_execute_now = False
        blocked_reason = execution_plan.get("blocked_reason") or "WAIT_FOR_REVIEW_DATE_AND_DAILY_BARS"

    return {
        "status": status,
        "primary_action": primary_action,
        "can_execute_now": can_execute_now,
        "target_endpoint": "/api/reviews/mature" if expected_count and mature_count < expected_count else None,
        "target_method": "POST" if expected_count and mature_count < expected_count else None,
        "through_date": next_review_date,
        "backfill_missing": False,
        "expected_count": expected_count,
        "mature_count": mature_count,
        "missing_count": missing_count,
        "trade_date": trade_date_text,
        "next_review_date": next_review_date,
        "blocked_reason": blocked_reason,
        "post_execute_refresh_endpoints": [
            "/api/strategy-research/rework-experiment-plan",
            "/api/strategy-research/daily-plan-bridge",
        ],
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "message": "该计划只声明何时可运行真实 mature；执行后仍需通过 outcome_comparison 判定 PASS/FAIL，不自动交易。",
    }


@router.get("/strategy-research/rework-experiment-plan")
def strategy_research_rework_experiment_plan(
    fast: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    if fast:
        bridge = _strategy_workbench_daily_plan_bridge_fast(db)
        combo = bridge.get("daily_plan_combo") or {}
        mature_preview = bridge.get("mature_preview") or {}
        next_review_date = mature_preview.get("next_review_date") or combo.get("next_review_date")
        mature_execution_plan = {
            "status": combo.get("mature_execution_status") or "FAST_MODE_WAIT_FOR_REVIEW_DATE",
            "primary_action": combo.get("mature_execution_primary_action") or "WAIT_FOR_REVIEW_DATE_AND_DAILY_BARS",
            "can_execute_now": bool(combo.get("mature_execution_can_execute_now")),
            "target_endpoint": "/api/reviews/mature" if combo.get("mature_execution_can_execute_now") else None,
            "target_method": "POST" if combo.get("mature_execution_can_execute_now") else None,
            "through_date": next_review_date,
            "backfill_missing": False,
            "expected_count": mature_preview.get("preview_count") or 0,
            "mature_count": 0,
            "missing_count": mature_preview.get("preview_count") or 0,
            "trade_date": combo.get("trade_date"),
            "next_review_date": next_review_date,
            "blocked_reason": "FAST_MODE_DEFERRED_FULL_REWORK_PLAN",
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "message": "首屏轻量模式不计算完整复核实验计划；需要完整证据时使用 fast=false。",
        }
        return {
            "status": "FAST_MODE_READY",
            "primary_action": combo.get("recommended_action") or "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY",
            "trade_date": combo.get("trade_date"),
            "combo_status": combo.get("status"),
            "combo_action": combo.get("recommended_action"),
            "next_review_date": next_review_date,
            "mature": combo.get("mature_samples") or 0,
            "pending": combo.get("pending_samples") or 0,
            "sleeves": [],
            "post_mature_decision_plan": {
                "status": "FAST_MODE_DEFERRED",
                "primary_action": "USE_FULL_REWORK_PLAN_ON_DEMAND",
                "safe_to_trade": False,
                "forward_validation_eligible": False,
            },
            "outcome_comparison": {
                "decision_status": "FAST_MODE_DEFERRED",
                "decision_action": "WAIT_FOR_FULL_REWORK_PLAN",
                "safe_to_trade": False,
                "forward_validation_eligible": False,
            },
            "mature_execution_plan": mature_execution_plan,
            "next_experiment_plan": {
                "status": "FAST_MODE_DEFERRED",
                "primary_action": "USE_FULL_REWORK_PLAN_ON_DEMAND",
                "queue_count": 0,
                "safe_to_trade": False,
                "forward_validation_eligible": False,
            },
            "experiment_readiness_plan": {
                "status": "FAST_MODE_DEFERRED",
                "primary_action": "USE_FULL_REWORK_PLAN_ON_DEMAND",
                "ready_count": 0,
                "waiting_count": 0,
                "refreshable_count": 0,
                "blocked_count": 0,
                "items": [],
                "safe_to_trade": False,
                "forward_validation_eligible": False,
            },
            "source": "FAST_DAILY_PLAN_REWORK_PLAN",
            "summary_mode": True,
            "fast_mode": True,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "note": "首屏轻量模式只返回复盘入口状态，不运行 mature、不补日线、不触发交易。",
        }
    service = DailyPlanService(db)
    snapshot = _daily_plan_research_combo_snapshot(db, service)
    plan = snapshot["plan"]
    combo = snapshot["combo"] or {}
    queue_plans = [
        _rework_plan_digest(item, combo=combo)
        for item in (combo.get("iteration_queue") or [])
        if isinstance(item, dict)
        and ((item.get("rework_experiment_plan") or {}).get("tasks") if isinstance(item.get("rework_experiment_plan"), dict) else False)
    ]
    feedback_plans = [
        _rework_plan_digest(item, combo=combo)
        for item in ((combo.get("mature_outcome_feedback") or {}).get("sleeves") or [])
        if isinstance(item, dict)
        and ((item.get("rework_experiment_plan") or {}).get("tasks") if isinstance(item.get("rework_experiment_plan"), dict) else False)
    ]
    sleeves = queue_plans or feedback_plans
    primary = sleeves[0] if sleeves else {}
    post_mature_decision_plan = _rework_post_mature_decision_digest(combo, sleeves)
    outcome_comparison = _rework_outcome_comparison_digest(
        db,
        combo=combo,
        sleeves=sleeves,
        post_mature_decision_plan=post_mature_decision_plan,
    )
    next_experiment_plan = _rework_next_experiment_plan(outcome_comparison, sleeves)
    mature_execution_plan = _rework_mature_execution_plan(
        combo=combo,
        plan=plan,
        outcome_comparison=outcome_comparison,
    )
    experiment_readiness_plan = _rework_experiment_readiness_plan(
        outcome_comparison=outcome_comparison,
        sleeves=sleeves,
        mature_execution_plan=mature_execution_plan,
    )
    return {
        "status": "READY" if sleeves else "NO_REWORK_EXPERIMENT_PLAN",
        "primary_action": primary.get("primary_action") or "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY",
        "trade_date": plan.get("trade_date").isoformat()
        if hasattr(plan.get("trade_date"), "isoformat")
        else plan.get("trade_date"),
        "combo_status": combo.get("status") or (combo.get("portfolio_status") or {}).get("status"),
        "combo_action": combo.get("recommended_action") or (combo.get("portfolio_status") or {}).get("recommended_action"),
        "next_review_date": (combo.get("review_schedule") or {}).get("next_review_date"),
        "mature": (combo.get("mature_outcome_feedback") or {}).get("mature"),
        "pending": (combo.get("mature_outcome_feedback") or {}).get("pending"),
        "sleeves": sleeves,
        "post_mature_decision_plan": post_mature_decision_plan,
        "outcome_comparison": outcome_comparison,
        "mature_execution_plan": mature_execution_plan,
        "next_experiment_plan": next_experiment_plan,
        "experiment_readiness_plan": experiment_readiness_plan,
        "source": "DAILY_PLAN_RESEARCH_COMBO_REWORK_PLAN",
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "note": "该接口只读取今日计划中已生成的研究组合复核计划，不运行成熟复盘、不补日线、不触发交易、不解锁正式前向。",
    }


def _rework_experiment_evidence_item(
    *,
    item: dict[str, object],
    sleeve: dict[str, object],
    outcome_comparison: dict[str, object],
    mature_execution_plan: dict[str, object],
) -> dict[str, object]:
    code = item.get("code")
    pending = sleeve.get("pending_comparison") if isinstance(sleeve.get("pending_comparison"), dict) else {}
    base = {
        "code": code,
        "label": item.get("label"),
        "research_sleeve": item.get("research_sleeve"),
        "readiness_status": item.get("status"),
        "primary_action": item.get("primary_action"),
        "target_endpoint": item.get("target_endpoint"),
        "target_method": item.get("target_method"),
        "metric_focus": item.get("metric_focus") or [],
        "sample_count": item.get("sample_count") or pending.get("first_day_loss_sample_count"),
        "gate": item.get("gate"),
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "can_adopt_now": False,
    }
    if code == "COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING":
        return {
            **base,
            "evidence_status": "LIVE_OUTCOME_EVIDENCE_WAITING_MATURE",
            "expected_count": outcome_comparison.get("expected_count"),
            "mature_count": outcome_comparison.get("mature_count"),
            "missing_count": outcome_comparison.get("missing_count"),
            "blocked_reason": mature_execution_plan.get("blocked_reason") or "TRIAL_NOT_MATURE_YET",
        }
    if code == "TEST_FIRST_DAY_LOSS_EXIT_RULE":
        return {
            **base,
            "evidence_status": "FIRST_DAY_LOSS_EXIT_EVIDENCE_READY",
            "historical_sample_count": item.get("sample_count") or pending.get("first_day_loss_sample_count"),
            "historical_managed_average_return": pending.get("first_day_loss_managed_average_return"),
            "first_day_exit_average_return": item.get("first_day_exit_average_return"),
            "average_return_delta_vs_managed_loss": (
                item.get("average_return_delta_vs_managed_loss")
                if item.get("average_return_delta_vs_managed_loss") is not None
                else pending.get("exit_rule_delta_vs_managed_loss")
            ),
            "adoption_blocked_reason": "WAIT_FOR_LIVE_MATURITY_BEFORE_EXIT_RULE",
        }
    if code == "TEST_REFERENCE_RECLAIM_WAIT_RULE":
        return {
            **base,
            "evidence_status": "REFERENCE_RECLAIM_WAIT_EVIDENCE_READY",
            "historical_sample_count": item.get("sample_count") or pending.get("first_day_loss_sample_count"),
            "reclaim_rate": item.get("reclaim_rate") if item.get("reclaim_rate") is not None else pending.get("reclaim_rate"),
            "reclaim_managed_average_return": item.get("reclaim_managed_average_return"),
            "failed_reclaim_managed_average_return": item.get("failed_reclaim_managed_average_return"),
            "adoption_blocked_reason": "WAIT_FOR_LIVE_MATURITY_BEFORE_EXIT_RULE",
        }
    if code == "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION":
        return {
            **base,
            "evidence_status": "DEFENSIVE_ALLOCATION_EVIDENCE_REFRESHABLE",
            "target_endpoint": item.get("target_endpoint") or "/api/strategy-research/combo-allocation-evidence",
            "target_method": item.get("target_method") or "GET",
            "can_refresh_now": True,
            "adoption_blocked_reason": "WAIT_FOR_LIVE_MATURE_OUTCOME_BEFORE_ADOPTION",
        }
    return {
        **base,
        "evidence_status": "REWORK_EXPERIMENT_EVIDENCE_NOT_IMPLEMENTED",
        "blocked_reason": "REQUIRES_EXPERIMENT_IMPLEMENTATION_OR_ON_DEMAND_EVIDENCE",
    }


@router.get("/strategy-research/rework-experiment-evidence")
def strategy_research_rework_experiment_evidence(
    include_allocation: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    include_allocation = include_allocation is True
    rework_plan = strategy_research_rework_experiment_plan(fast=False, db=db)
    sleeves = [sleeve for sleeve in (rework_plan.get("sleeves") or []) if isinstance(sleeve, dict)]
    sleeve_by_name = {sleeve.get("research_sleeve"): sleeve for sleeve in sleeves}
    readiness = rework_plan.get("experiment_readiness_plan") if isinstance(rework_plan.get("experiment_readiness_plan"), dict) else {}
    outcome_comparison = rework_plan.get("outcome_comparison") if isinstance(rework_plan.get("outcome_comparison"), dict) else {}
    mature_execution_plan = (
        rework_plan.get("mature_execution_plan") if isinstance(rework_plan.get("mature_execution_plan"), dict) else {}
    )
    items = [
        _rework_experiment_evidence_item(
            item=item,
            sleeve=sleeve_by_name.get(item.get("research_sleeve"), {}),
            outcome_comparison=outcome_comparison,
            mature_execution_plan=mature_execution_plan,
        )
        for item in (readiness.get("items") or [])
        if isinstance(item, dict)
    ]
    allocation_evidence = None
    if include_allocation and any(item.get("code") == "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION" for item in items):
        allocation_payload = strategy_research_combo_allocation_evidence(
            start=None,
            end=None,
            include_defensive=True,
            db=db,
        )
        top_combo = ((allocation_payload.get("defensive") or {}).get("top_combo_candidate") or {})
        allocation_evidence = {
            "status": allocation_payload.get("decision", {}).get("status"),
            "primary_action": allocation_payload.get("decision", {}).get("primary_action"),
            "top_combo": top_combo.get("name"),
            "top_combo_gate": top_combo.get("gate"),
            "top_combo_metrics": top_combo.get("metrics"),
            "alignment_status": (
                (allocation_payload.get("daily_plan_bridge") or {}).get("evidence_alignment") or {}
            ).get("status"),
        }
        for item in items:
            if item.get("code") == "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION":
                item["evidence_status"] = "DEFENSIVE_ALLOCATION_EVIDENCE_READY"
                item["allocation_evidence"] = allocation_evidence

    historical_ready_count = sum(
        1
        for item in items
        if item.get("evidence_status")
        in {
            "FIRST_DAY_LOSS_EXIT_EVIDENCE_READY",
            "REFERENCE_RECLAIM_WAIT_EVIDENCE_READY",
            "DEFENSIVE_ALLOCATION_EVIDENCE_READY",
        }
    )
    refreshable_count = sum(1 for item in items if item.get("can_refresh_now") is True)
    waiting_live_outcome_count = sum(
        1
        for item in items
        if item.get("evidence_status") == "LIVE_OUTCOME_EVIDENCE_WAITING_MATURE"
        or item.get("adoption_blocked_reason") == "WAIT_FOR_LIVE_MATURITY_BEFORE_EXIT_RULE"
    )
    status = "REWORK_EXPERIMENT_EVIDENCE_READY" if items else "REWORK_EXPERIMENT_EVIDENCE_NO_TASK"
    return {
        "status": status,
        "primary_action": "READ_REWORK_EXPERIMENT_EVIDENCE" if items else "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY",
        "trade_date": rework_plan.get("trade_date"),
        "combo_status": rework_plan.get("combo_status"),
        "mature_status": mature_execution_plan.get("status"),
        "outcome_status": outcome_comparison.get("decision_status") or outcome_comparison.get("status"),
        "summary": {
            "item_count": len(items),
            "historical_ready_count": historical_ready_count,
            "refreshable_count": refreshable_count,
            "waiting_live_outcome_count": waiting_live_outcome_count,
            "priority_sleeve": sleeves[0].get("research_sleeve") if sleeves else None,
        },
        "allocation_evidence": allocation_evidence,
        "items": items,
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "note": "该接口只汇总复核实验的只读证据，不运行 mature、不自动采用退出规则、不改配额、不触发交易。",
    }


@router.get("/strategy-research/combo-allocation-evidence")
def strategy_research_combo_allocation_evidence(
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    include_defensive: bool = Query(default=True),
    include_candidate_allocation: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    start = start if isinstance(start, date) else None
    end = end if isinstance(end, date) else None
    include_defensive = include_defensive is True
    include_candidate_allocation = include_candidate_allocation is True
    window_start, window_end = _combo_evidence_window(db, start=start, end=end)
    service = DailyPlanService(db)
    allocation = service.research_combo_allocation_experiment(start=window_start, end=window_end)
    defensive = service.defensive_replacement_experiment(start=window_start, end=window_end) if include_defensive else None
    candidate_allocation = (
        service.research_combo_candidate_allocation_experiment(start=window_start, end=window_end)
        if include_candidate_allocation
        else None
    )
    top_allocation = (allocation.get("top_candidates") or [{}])[0]
    top_defensive_combo = ((defensive or {}).get("top_combo_candidates") or [{}])[0]
    top_defensive_sleeve = ((defensive or {}).get("top_candidates") or [{}])[0]
    top_candidate_allocation = ((candidate_allocation or {}).get("top_candidates") or [{}])[0]
    candidate_ready = (
        ((candidate_allocation or {}).get("decision") or {}).get("status")
        == "CANDIDATE_ALLOCATION_READY_FOR_DAILY_PLAN_TRIAL"
    )
    daily_plan_bridge = _daily_plan_combo_bridge(db, service)
    daily_plan_bridge["evidence_alignment"] = _combo_evidence_alignment(
        top_defensive_combo if isinstance(top_defensive_combo, dict) else {},
        daily_plan_bridge,
    )
    current_research_combo_candidate = _current_research_combo_candidate()
    return {
        "status": "COMPLETED",
        "start": window_start.isoformat(),
        "end": window_end.isoformat(),
        "source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
        "allocation": {
            "recommended_action": allocation.get("recommended_action"),
            "top_candidate": _combo_variant_digest(top_allocation if isinstance(top_allocation, dict) else {}),
            "top_candidates": [_combo_variant_digest(item) for item in (allocation.get("top_candidates") or [])[:3]],
        },
        "defensive": {
            "recommended_action": (defensive or {}).get("recommended_action"),
            "top_sleeve_candidate": _combo_variant_digest(top_defensive_sleeve if isinstance(top_defensive_sleeve, dict) else {}),
            "top_combo_candidate": _combo_variant_digest(top_defensive_combo if isinstance(top_defensive_combo, dict) else {}),
            "top_combo_candidates": [
                _combo_variant_digest(item) for item in ((defensive or {}).get("top_combo_candidates") or [])[:3]
            ],
        } if defensive else None,
        "candidate_allocation": {
            "decision": (candidate_allocation or {}).get("decision") or {},
            "candidate_sources": (candidate_allocation or {}).get("candidate_sources") or {},
            "top_candidate": _combo_variant_digest(
                top_candidate_allocation if isinstance(top_candidate_allocation, dict) else {}
            ),
            "top_candidates": [
                _combo_variant_digest(item) for item in ((candidate_allocation or {}).get("top_candidates") or [])[:3]
            ],
        } if candidate_allocation else None,
        "decision": {
            "status": (
                "CANDIDATE_ALLOCATION_READY_FOR_DAILY_PLAN_TRIAL"
                if candidate_ready
                else "DEFENSIVE_REPLACEMENT_COMBO_CANDIDATE"
                if (top_defensive_combo or {}).get("gate") == "ALLOCATION_CANDIDATE"
                else "ALLOCATION_REWORK_REQUIRED"
            ),
            "primary_action": (
                "PILOT_TOP_CANDIDATE_ALLOCATION_IN_DAILY_PLAN_RESEARCH"
                if candidate_ready
                else "KEEP_DEFENSIVE_REPLACEMENT_PILOT_AND_MATURE_FORWARD"
                if (top_defensive_combo or {}).get("gate") == "ALLOCATION_CANDIDATE"
                else "REWORK_ALLOCATION_OR_REPLACEMENT_SLEEVE"
            ),
            "message": (
                "候选配额证据支持核心防守、行业路由容量候选与现金槽进入今日计划研究试样。"
                if candidate_ready
                else "离线组合证据支持当前 SECTOR_ROUTE + DEFENSIVE_REPLACEMENT 试运行；继续积累真实 Daily Plan mature 样本。"
                if (top_defensive_combo or {}).get("gate") == "ALLOCATION_CANDIDATE"
                else "现有离线配额未过门槛，需要继续重做组合配额或替代 sleeve。"
            ),
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        },
        "daily_plan_bridge": daily_plan_bridge,
        "current_research_combo_candidate": current_research_combo_candidate,
        "note": "该接口按需运行较慢的历史组合配额实验；结果只作研究组合证据，不写交易论点，不解锁正式前向，不触发交易。",
    }


@router.get("/strategy-research/workbench")
def strategy_research_workbench(
    refresh: bool = Query(default=False),
    fast: bool = False,
    db: Session = Depends(get_db),
):
    if refresh:
        DailyPlanService(db).seed_strategies()
    service = ResearchWorkspaceService(db)
    current_candidate = _current_research_combo_candidate()
    payload: dict[str, object] = {
        "strategies": [],
        "routes": [],
        "complementarity": None,
        "readiness": None,
        "daily_plan_combo": None,
        "action_plan": _strategy_workbench_action_plan(None),
        "sample_acquisition_plan": {},
        "mature_preview": {},
        "iteration_backlog": [],
        "trial_recommendations": [],
        "current_research_combo_candidate": _strategy_workbench_compact_candidate(current_candidate) if fast else current_candidate,
        "errors": {},
        "summary_mode": True,
    }
    errors: dict[str, str] = {}
    if fast:
        try:
            bridge = _strategy_workbench_daily_plan_bridge_fast(db)
            compact_candidate = _strategy_workbench_compact_candidate(
                bridge.get("current_research_combo_candidate")
                or (bridge.get("daily_plan_combo") or {}).get("current_research_combo_candidate")
                or payload["current_research_combo_candidate"]
            )
            if isinstance(bridge.get("daily_plan_combo"), dict):
                bridge["daily_plan_combo"] = {
                    **bridge["daily_plan_combo"],
                    "current_research_combo_candidate": compact_candidate,
                }
            bridge["current_research_combo_candidate"] = compact_candidate
            payload["daily_plan_combo"] = bridge["daily_plan_combo"]
            payload["sample_acquisition_plan"] = bridge["sample_acquisition_plan"]
            payload["mature_preview"] = bridge["mature_preview"]
            payload["iteration_backlog"] = bridge["iteration_backlog"]
            payload["action_plan"] = bridge["action_plan"]
            payload["trial_recommendations"] = bridge.get("trial_recommendations", [])
            payload["current_research_combo_candidate"] = bridge.get(
                "current_research_combo_candidate",
                payload["current_research_combo_candidate"],
            )
            payload["strategies"] = _strategy_workbench_fast_strategy_rows(bridge)
            payload["fast_mode"] = True
            payload["bridge_mode"] = bridge.get("bridge_mode") or "FAST_SUMMARY"
        except Exception as exc:  # pragma: no cover - keep frontend available if the fast bridge degrades
            errors["daily_plan_combo"] = str(exc)
        payload["errors"] = errors
        payload["status"] = "PARTIAL" if errors else "READY"
        return payload
    try:
        payload["strategies"] = service.strategy_research_summary()
    except Exception as exc:  # pragma: no cover - real UI should degrade instead of blanking the page
        errors["strategies"] = str(exc)
    try:
        payload["routes"] = service.strategy_route_research()
    except Exception as exc:  # pragma: no cover
        errors["routes"] = str(exc)
    try:
        payload["complementarity"] = service.strategy_complementarity()
    except Exception as exc:  # pragma: no cover
        errors["complementarity"] = str(exc)
    try:
        payload["readiness"] = ResearchReadinessService(db).report()
    except Exception as exc:  # pragma: no cover
        errors["readiness"] = str(exc)
    try:
        bridge = _strategy_workbench_daily_plan_bridge_fast(db) if fast else _strategy_workbench_daily_plan_bridge(db)
        payload["daily_plan_combo"] = bridge["daily_plan_combo"]
        payload["sample_acquisition_plan"] = bridge["sample_acquisition_plan"]
        payload["mature_preview"] = bridge["mature_preview"]
        payload["iteration_backlog"] = bridge["iteration_backlog"]
        payload["action_plan"] = bridge["action_plan"]
        payload["trial_recommendations"] = bridge.get("trial_recommendations", [])
        payload["current_research_combo_candidate"] = bridge.get(
            "current_research_combo_candidate",
            payload["current_research_combo_candidate"],
        )
    except Exception as exc:  # pragma: no cover
        errors["daily_plan_combo"] = str(exc)
    payload["errors"] = errors
    payload["status"] = "PARTIAL" if errors else "READY"
    return payload


@router.get("/strategy-research/daily-plan-bridge")
def strategy_research_daily_plan_bridge(fast: bool = Query(default=True), db: Session = Depends(get_db)):
    return _strategy_workbench_daily_plan_bridge_fast(db) if fast else _strategy_workbench_daily_plan_bridge(db)


@router.get("/strategy-research/routes")
def strategy_route_research(refresh: bool = Query(default=False), db: Session = Depends(get_db)):
    if refresh:
        DailyPlanService(db).seed_strategies()
    return ResearchWorkspaceService(db).strategy_route_research()


@router.get("/strategy-research/complementarity")
def strategy_complementarity(refresh: bool = Query(default=False), db: Session = Depends(get_db)):
    if refresh:
        DailyPlanService(db).seed_strategies()
    return ResearchWorkspaceService(db).strategy_complementarity()


@router.post("/strategy-research/backfill")
def backfill_strategy_research(
    target_per_strategy: int = Query(
        default=STRATEGY_PROFILE.research.minimum_replay_samples,
        ge=STRATEGY_PROFILE.research.minimum_replay_samples,
        le=2000,
    ),
    anchor_count: int = Query(
        default=16,
        ge=STRATEGY_PROFILE.research.minimum_anchors,
        le=16,
    ),
    max_symbols: int | None = Query(default=None, ge=1, le=1000),
    symbol_after: str | None = Query(default=None, min_length=1, max_length=16),
    db: Session = Depends(get_db),
):
    DailyPlanService(db).seed_strategies()
    return StrategyResearchService(db).backfill(
        target_per_strategy=target_per_strategy,
        anchor_count=anchor_count,
        max_symbols=max_symbols,
        symbol_after=symbol_after,
    )


@router.get("/strategy-research/{strategy_key}")
def strategy_research_detail(strategy_key: str, db: Session = Depends(get_db)):
    try:
        return ResearchWorkspaceService(db).strategy_detail(strategy_key)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/strategy-versions")
def strategy_versions(refresh: bool = Query(default=False), db: Session = Depends(get_db)):
    if refresh:
        DailyPlanService(db).seed_strategies()
    all_rows = db.scalars(select(StrategyVersionRecord).order_by(StrategyVersionRecord.strategy_key)).all()
    latest_by_key: dict[str, StrategyVersionRecord] = {}
    for row in all_rows:
        current = latest_by_key.get(row.strategy_key)
        row_key = (row.effective_from or date.min, row.version)
        current_key = (current.effective_from or date.min, current.version) if current else None
        if current is None or row_key > current_key:
            latest_by_key[row.strategy_key] = row
    rows = sorted(latest_by_key.values(), key=lambda item: item.strategy_key)
    return [
        {
            "strategy_key": row.strategy_key,
            "version": row.version,
            "name": row.name,
            "status": row.status,
            "parameters": row.parameters_json,
            "backtest": row.backtest_json,
            "source_note": row.source_note,
            "effective_from": row.effective_from,
            "retired_at": row.retired_at,
            "is_current": row.retired_at is None,
        }
        for row in rows
    ]


@router.get("/data-coverage")
def data_coverage(db: Session = Depends(get_db)):
    market_data = CoreMarketDataService(db)
    history_status = market_data.history_backfill_status(STRATEGY_PROFILE.data.target_bars)
    return {
        **market_data.coverage(),
        "history_backfill": history_status["progress"],
        "history_backfill_status": history_status,
        "recent_daily": market_data.recent_daily_coverage(days=DailyPlanService.RECENT_DAILY_WINDOW_DAYS),
        "recent_backfill_policy": market_data.recent_backfill_policy(),
        "research_readiness": ResearchReadinessService(db).report(),
    }


@router.get("/data-coverage/summary")
def data_coverage_summary(db: Session = Depends(get_db)):
    market_data = CoreMarketDataService(db)
    return {
        **market_data.coverage(),
        "history_backfill": {
            "target_bars": STRATEGY_PROFILE.data.target_bars,
            "status": "SUMMARY_DEFERRED",
            "note": "历史补齐进度为慢统计，首屏摘要不阻塞读取。",
        },
        "history_backfill_status": {
            "latest_event": None,
            "recent_events": [],
            "status": "SUMMARY_DEFERRED",
        },
        "recent_daily": market_data.recent_daily_coverage(days=DailyPlanService.RECENT_DAILY_WINDOW_DAYS),
        "recent_backfill_policy": market_data.recent_backfill_policy(),
        "research_readiness": ResearchReadinessService(db).report(),
        "summary_mode": True,
    }


@router.post("/data-coverage/backfill")
def backfill(
    limit: int = Query(default=20, ge=1, le=200),
    bars: int = Query(
        default=BACKTEST_CONFIG.data_gate.minimum_history_bars,
        ge=STRATEGY_PROFILE.data.minimum_bars,
        le=3000,
    ),
    db: Session = Depends(get_db),
):
    return CoreMarketDataService(db).backfill(limit=limit, bars=bars)


@router.post("/data-coverage/backfill-recent")
def backfill_recent_daily(
    days: int = Query(default=3, ge=1, le=10),
    limit: int = Query(default=50, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    return CoreMarketDataService(db).backfill_recent_daily(days=days, limit=limit)


@router.post("/data-coverage/backfill-recent/start")
def start_recent_daily_backfill_worker(trade_date: date | None = Query(default=None)):
    target = trade_date or beijing_today()
    started = RecentDailyBackfillWorker.ensure_started(target)
    return {"started": started, "trade_date": target.isoformat()}


@router.post("/data-coverage/backfill-history/start")
def start_history_backfill_worker(trade_date: date | None = Query(default=None)):
    started = HistoryBackfillWorker.ensure_started(trade_date or beijing_today())
    return {"started": started, "trade_date": (trade_date or beijing_today()).isoformat()}


@router.get("/research-readiness")
def research_readiness(db: Session = Depends(get_db)):
    return ResearchReadinessService(db).report()


@router.get("/ml-readiness")
def ml_readiness(db: Session = Depends(get_db)):
    return ResearchReadinessService(db).ml_report()


@router.get("/data-sources/quota")
def data_source_quota():
    return {"sources": [TickFlowQuotaService().aggregate()]}
