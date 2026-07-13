from collections import Counter
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import beijing_today
from app.db.models import (
    DailyBarRecord,
    DailyPlanRunRecord,
    DailyPlanShadowRunRecord,
    RecommendationOutcomeRecord,
    StrategyVersionRecord,
    TradeThesisRecord,
)
from app.db.session import get_db
from app.schemas.core_trading import (
    ConfirmBuyRequest,
    DailyPlanQuoteSnapshotRefreshRequest,
    DailyPlanRunRequest,
    DeepAnalysisQuestionRequest,
    DeepAnalysisRequest,
    PositionAdjustRequest,
    ThemeRefreshRequest,
)
from app.services.backtest_config import load_backtest_config
from app.services.combo_execution_engine import ComboExecutionEngine
from app.services.core_market_data_service import CoreMarketDataService
from app.services.daily_plan_service import DailyPlanService
from app.services.deep_analysis_service import DeepAnalysisService
from app.services.history_backfill_worker import HistoryBackfillWorker
from app.services.portfolio_service import PortfolioService
from app.services.recent_daily_backfill_worker import RecentDailyBackfillWorker
from app.services.research_readiness_service import ResearchReadinessService
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.review_service import ReviewService
from app.services.strategy_config import load_strategy_document
from app.services.strategy_research_service import StrategyResearchService
from app.services.theme_tracking_service import ThemeRefreshInProgressError, ThemeTrackingService
from app.services.tickflow_quota_service import TickFlowQuotaService

router = APIRouter(prefix="/api", tags=["core-trading"])
STRATEGY_PROFILE = load_strategy_document().active
BACKTEST_CONFIG = load_backtest_config()
STRATEGY_VERSION_REFERENCE_METRICS = {
    "TREND_PULLBACK": {
        "average_return": 5.53,
        "win_rate": 58.92,
        "sample_count": 185,
        "return_mode": "MANAGED_EXIT_REFERENCE",
        "metric_label": "历史收益基线",
        "source_artifact": "backend/tests/test_core_trading_strategy_research_gates.py",
        "scope_note": "收益来自 2024-10 后当前配置历史回测；历史样本池用于覆盖参考。",
    },
    "WEAK_SUPPORT_RECLAIM": {
        "average_return": 1.91,
        "win_rate": 56.80,
        "sample_count": 125,
        "return_mode": "MANAGED_EXIT_REFERENCE",
        "metric_label": "历史收益基线",
        "source_artifact": "backend/tests/test_core_trading_strategy_research_gates.py",
        "scope_note": "收益来自 2024-10 后当前配置历史回测；历史样本池用于覆盖参考。",
    },
    "REPAIR_STRONG_LOWVOL_RECLAIM": {
        "average_return": 6.44,
        "win_rate": 59.54,
        "sample_count": 131,
        "return_mode": "REFERENCE_BASELINE",
        "metric_label": "历史收益基线",
        "source_artifact": "config://strategy/reference_metrics",
        "scope_note": "收益来自完整筛选基线样本；仅作观察验证，不代表可直接买入。",
    },
    "DEFENSIVE_REPLACEMENT": {
        "average_return": -1.27,
        "win_rate": 39.39,
        "sample_count": 132,
        "return_mode": "REFERENCE_BASELINE",
        "metric_label": "历史收益基线",
        "source_artifact": "config://strategy/reference_metrics",
        "scope_note": "收益来自完整筛选基线样本；该策略已偏弱，只作对照观察。",
    },
}


def _without_keys(payload: dict, *keys: str) -> dict:
    excluded = set(keys)
    return {key: value for key, value in payload.items() if key not in excluded}


CURRENT_MAIN_COMBO_VERSION_ROW = {
    "strategy_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
    "version": "163/93",
    "name": "当前主策略组合",
    "status": "SHADOW",
    "display_policy": {
        "safe_to_trade": False,
        "allowed_route_regimes": [],
        "shadow_route_regimes": [],
        "component_count_fixed": False,
    },
    "backtest_summary": {
        "source_code": "REFERENCE_COMBO_BACKTEST",
        "source_label": "组合回测",
        "metric_label": "当前主组合",
        "return_mode": "COMBO_SELECTED_RETURN",
        "average_return": 7.5262,
        "average_return_pct": 7.5262,
        "win_rate": 65.6442,
        "win_rate_pct": 65.6442,
        "sample_count": 163,
        "performance_sample_count": 163,
        "sample_pool_count": 163,
        "sample_count_label": "组合样本",
        "replay_sample_count": 163,
        "replay_anchor_count": 0,
        "replay_symbol_count": 0,
        "signal_date_count": 93,
        "symbol_count": 0,
        "source_artifact": "backend/tests/test_core_trading_strategy_research_gates.py",
        "has_performance": True,
        "period_note": "这是当前主组合的历史回测表现，只代表这段回测区间；仍处于观察验证中，不代表可以实盘买入。",
    },
    "validation_summary": {
        "source_code": "RECENT_VALIDATION",
        "source_label": "近期验证覆盖",
        "status": "RESEARCH_PAPER_ONLY_VISIBLE",
        "sample_count": 0,
        "target_sample_count": 60,
        "recent_anchor_count": 0,
        "recent_anchors": [],
        "scope_note": "主组合仍缺正式前向验证样本；60 个样本只是近期验证覆盖目标，不等于长期收益。",
    },
    "evolution_policy": ComboExecutionEngine.combo_evolution_policy(),
    "iteration_loop": _without_keys(
        ComboExecutionEngine.iteration_loop(),
        "research_successor_candidates",
        "version_lineage",
        "successor_promotion_gate",
        "successor_pit_gap_review",
        "component_exit_plan",
    ),
    "next_iteration_cycle": _without_keys(
        ComboExecutionEngine.next_iteration_cycle(),
        "active_successor_candidate",
    ),
    "research_successor_candidates": ComboExecutionEngine.research_successor_candidates(),
    "version_lineage": _without_keys(
        ComboExecutionEngine.combo_version_lineage(),
        "promotion_gate",
    ),
    "successor_promotion_gate": _without_keys(
        ComboExecutionEngine.successor_promotion_gate(),
        "pit_gap_review",
    ),
    "successor_pit_gap_review": ComboExecutionEngine.successor_pit_gap_review(),
    "component_exit_plan": ComboExecutionEngine.component_exit_plan(),
    "source_note": "当前 Daily Plan 研究主组合；可观察、可审计，但未通过正式前向门禁，不会自动下单。",
    "effective_from": date(2026, 6, 30),
    "retired_at": None,
    "is_current": True,
    "is_combo": True,
}
def _current_research_combo_candidate() -> dict[str, object]:
    backtest = dict(CURRENT_MAIN_COMBO_VERSION_ROW["backtest_summary"])
    return {
        "candidate_key": CURRENT_MAIN_COMBO_VERSION_ROW["strategy_key"],
        "strategy_key": CURRENT_MAIN_COMBO_VERSION_ROW["strategy_key"],
        "candidate_type": "CURRENT_MAIN_STRATEGY_COMBO",
        "label": CURRENT_MAIN_COMBO_VERSION_ROW["name"],
        "version": CURRENT_MAIN_COMBO_VERSION_ROW["version"],
        "status": CURRENT_MAIN_COMBO_VERSION_ROW["status"],
        "metrics": {
            "selected_sample_count": backtest.get("sample_count"),
            "sample_count": backtest.get("sample_count"),
            "signal_date_count": backtest.get("signal_date_count"),
            "managed_win_rate": backtest.get("win_rate_pct"),
            "managed_average_return": backtest.get("average_return_pct"),
        },
        "backtest_summary": backtest,
        "validation_summary": dict(CURRENT_MAIN_COMBO_VERSION_ROW["validation_summary"]),
        "evolution_policy": CURRENT_MAIN_COMBO_VERSION_ROW["evolution_policy"],
        "iteration_loop": CURRENT_MAIN_COMBO_VERSION_ROW["iteration_loop"],
        "next_iteration_cycle": CURRENT_MAIN_COMBO_VERSION_ROW["next_iteration_cycle"],
        "research_successor_candidates": CURRENT_MAIN_COMBO_VERSION_ROW["research_successor_candidates"],
        "version_lineage": CURRENT_MAIN_COMBO_VERSION_ROW["version_lineage"],
        "successor_promotion_gate": CURRENT_MAIN_COMBO_VERSION_ROW["successor_promotion_gate"],
        "successor_pit_gap_review": CURRENT_MAIN_COMBO_VERSION_ROW["successor_pit_gap_review"],
        "component_exit_plan": CURRENT_MAIN_COMBO_VERSION_ROW["component_exit_plan"],
    }
def _strategy_workbench_component_payload(component_key: object) -> dict[str, object]:
    key = str(component_key or "")
    component = ComboExecutionEngine.component_by_key().get(key)
    if component is not None:
        return {
            "component_strategy_key": component.key,
            "component_strategy_name": component.name,
            "component_role": component.role,
            "candidate_layer": component.candidate_layer,
        }
    return {
        "component_strategy_key": key,
        "component_strategy_name": key.replace("_", " ") if key else "未分配组件",
        "component_role": "OBSERVATION",
        "candidate_layer": "OBSERVATION",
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
    return sum(1 for row in rows if (row.features_json or {}).get("recommendation_tier") == "RESEARCH_TRIAL")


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
    recent_status = ((result.get("summary") or {}).get("recent_daily_backfill") or {}).get("status")
    if recent_status in {"MISSING", "PARTIAL", "RUNNING", "FAILED"}:
        RecentDailyBackfillWorker.ensure_started(trade_date)
    history_status = ((result.get("summary") or {}).get("backfill") or {}).get("status")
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
        persisted_plan_run = (
            db.scalar(select(DailyPlanRunRecord).where(DailyPlanRunRecord.run_id == combo.get("run_id")))
            if combo.get("run_id")
            else None
        )
        workflow_trace = (
            (persisted_plan_run.summary_json or {}).get("workflow_trace") if persisted_plan_run else {}
        ) or {}
        recommendations = bridge.get("recommendations") or bridge.get("trial_recommendations") or []
        execution_combo = bridge.get("execution_combo") or DailyPlanService._execution_combo_payload({})
        candidate_layers = bridge.get("candidate_layers") or DailyPlanService._candidate_layers_payload(
            recommendations,
            execution_combo,
        )
        daily_plan_service = DailyPlanService(db)
        shadow_run = (
            db.scalar(
                select(DailyPlanShadowRunRecord)
                .where(DailyPlanShadowRunRecord.daily_plan_run_id == combo.get("run_id"))
                .order_by(DailyPlanShadowRunRecord.created_at.desc())
            )
            if combo.get("run_id") and daily_plan_service._combo_shadow_table_available()
            else None
        )
        shadow_comparison = daily_plan_service._combo_shadow_payload(shadow_run)
        plan = {
            "run_id": combo.get("run_id"),
            "trade_date": combo.get("trade_date") or target.isoformat(),
            "status": "COMPLETED" if combo.get("run_id") else "NOT_RUN",
            "completed_steps": [],
            "summary": {
                "signal_date": combo.get("signal_date"),
                "note": "首屏轻量模式只读取已保存计划；完整重算请使用 fast=false。",
            },
            "recommendations": recommendations,
            "execution_combo": execution_combo,
            "candidate_layers": candidate_layers,
            "combo_shadow_comparison": shadow_comparison,
            "workflow_trace": workflow_trace,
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
    if isinstance(plan.get("research_combo_summary"), dict):
        plan["research_combo_summary"]["current_research_combo_candidate"] = current_research_combo_candidate
    return plan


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


@router.post("/deep-analysis/{run_id}/hypothesis-card")
async def generate_deep_analysis_hypothesis_card(run_id: str, db: Session = Depends(get_db)):
    try:
        return await DeepAnalysisService(db).generate_hypothesis_card(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/strategy-research/hypothesis-cards")
def list_research_hypothesis_cards(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return DeepAnalysisService(db).list_hypothesis_cards(limit)


@router.get("/market-overview")
def market_overview(db: Session = Depends(get_db)):
    return ResearchWorkspaceService(db).market_overview()


@router.get("/market-workspace/overview")
def market_workspace_overview(db: Session = Depends(get_db)):
    return ResearchWorkspaceService(db).market_workspace_overview()


@router.get("/market-workspace/sectors")
def market_workspace_sectors(db: Session = Depends(get_db)):
    return ResearchWorkspaceService(db).market_workspace_sectors()


@router.get("/market-workspace/sectors/{sector}/stocks")
def market_workspace_sector_stocks(sector: str, db: Session = Depends(get_db)):
    return ResearchWorkspaceService(db).market_workspace_sector_stocks(sector)


@router.get("/market-workspace/symbols/{symbol}")
def market_workspace_symbol(
    symbol: str,
    limit: int = Query(
        default=STRATEGY_PROFILE.data.chart_lookback_bars,
        ge=STRATEGY_PROFILE.data.baseline_bars,
        le=STRATEGY_PROFILE.data.target_bars,
    ),
    db: Session = Depends(get_db),
):
    try:
        return ResearchWorkspaceService(db).market_workspace_symbol(symbol, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/market-workspace/symbols/{symbol}/strategy")
def market_workspace_symbol_strategy(symbol: str, db: Session = Depends(get_db)):
    try:
        return ResearchWorkspaceService(db).market_workspace_symbol_strategy(symbol)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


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


@router.post("/themes/refresh")
def refresh_themes(payload: ThemeRefreshRequest, db: Session = Depends(get_db)):
    try:
        return ThemeTrackingService(db).refresh(payload.limit_per_theme)
    except ThemeRefreshInProgressError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/themes/radar")
def theme_radar(db: Session = Depends(get_db)):
    return ThemeTrackingService(db).radar()


@router.get("/themes/daily-plan-context")
def theme_daily_plan_context(db: Session = Depends(get_db)):
    return ThemeTrackingService(db).daily_plan_context()


@router.get("/themes/{theme_id}/evidence")
def theme_evidence(theme_id: str, db: Session = Depends(get_db)):
    try:
        return ThemeTrackingService(db).evidence(theme_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/themes/{theme_id}/impact")
def theme_impact(theme_id: str, db: Session = Depends(get_db)):
    try:
        return ThemeTrackingService(db).impact(theme_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/themes/{theme_id}")
def theme_detail(theme_id: str, db: Session = Depends(get_db)):
    try:
        return ThemeTrackingService(db).overview(theme_id)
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
                    "strategy_key": str(candidate.get("strategy_key") or "CURRENT_COMBO"),
                    "name": "当前验证组合",
                    "status": combo.get("status") or candidate.get("status") or "CURRENT_COMBO",
                    "research_status": combo.get("readiness") or "FAST_SUMMARY",
                    "gate_tier": "CURRENT_COMBO",
                    "next_action": combo.get("recommended_action") or "WAIT_FOR_TRIAL_MATURITY",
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
                    "next_action": "RUN_DAILY_PLAN_AND_RETRY",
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
        {row.signal_date for row in rows if (row.features_json or {}).get("recommendation_tier") == "RESEARCH_TRIAL"}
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
        "recommended_action": combo.get("recommended_action")
        or (combo.get("portfolio_status") or {}).get("recommended_action"),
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
        "next_review_date": mature_preview.get("review_date")
        or (combo.get("review_schedule") or {}).get("next_review_date"),
        "mature_preview_status": mature_preview.get("status"),
        "mature_preview_count": mature_preview.get("preview_count"),
        "mature_execution_status": mature_execution.get("status"),
        "mature_execution_primary_action": mature_execution.get("primary_action"),
        "mature_execution_can_execute_now": mature_execution.get("can_execute_now"),
        "current_research_combo_candidate": current_research_combo_candidate,
        "forward_validation_eligible": False,
    }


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
                    "reference_reclaim_status": "REFERENCE_RECLAIM_PENDING"
                    if thesis.reference_price
                    else "REFERENCE_RECLAIM_NOT_APPLICABLE",
                    "forward_validation_eligible": False,
                }
            )
            continue
        latest = bars[-1]
        latest_close = float(latest.qfq_close or latest.close or 0)
        reference_price = float(thesis.reference_price or 0)
        floating_return = (
            (latest_close / reference_price - 1) * 100 if latest_close > 0 and reference_price > 0 else None
        )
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
        item for item in items if item.get("reference_reclaim_status") not in {None, "REFERENCE_RECLAIM_NOT_APPLICABLE"}
    ]
    reclaimed_count = sum(1 for item in reclaim_items if item.get("reference_reclaim_status") == "REFERENCE_RECLAIMED")
    reclaim_pending_count = sum(
        1 for item in reclaim_items if item.get("reference_reclaim_status") == "REFERENCE_RECLAIM_PENDING"
    )
    not_reclaimed_count = sum(
        1 for item in reclaim_items if item.get("reference_reclaim_status") == "REFERENCE_NOT_RECLAIMED_3D"
    )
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
            "recommendations": [],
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
    formal_rows = [
        row
        for row in rows
        if (row.candidate_layer or (row.features_json or {}).get("candidate_layer")) == "FORMAL"
        and ((row.features_json or {}).get("recommendation_tier") or "PRODUCTION") == "PRODUCTION"
    ]
    daily_plan_service = DailyPlanService(db)
    formal_recommendations = [daily_plan_service._thesis_row(row) for row in formal_rows]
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
        item.get("thesis_id"): item for item in (monitoring_summary.get("items") or []) if item.get("thesis_id")
    }
    planned_limits = dict(DailyPlanService.RESEARCH_TRIAL_SLEEVE_LIMITS)
    allocation_status = (
        "FILLED" if stock_slots >= target_slots and cash_reserve_slots == 0 else "PARTIAL_RESEARCH_COMBO"
    )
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
        component_key = row.component_strategy_key or features.get("component_strategy_key") or row.strategy_key
        component = _strategy_workbench_component_payload(component_key)
        candidate_layer = row.candidate_layer or features.get("candidate_layer") or "OBSERVATION"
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
                "candidate_layer": candidate_layer,
                "execution_combo_key": row.execution_combo_key
                or features.get("execution_combo_key")
                or "trend_ex_cyclical_combo_context_source_163_93_v1",
                "execution_combo_version": row.execution_combo_version
                or features.get("execution_combo_version")
                or "163/93",
                "execution_combo_name": features.get("execution_combo_name") or "当前主策略组合",
                "component_strategy_key": component_key,
                "component_strategy_name": features.get("component_strategy_name")
                or component.get("component_strategy_name"),
                "component_role": row.component_role
                or features.get("component_role")
                or component.get("component_role"),
                "selection_policy": row.selection_policy
                or features.get("selection_policy")
                or "CURRENT_MAIN_COMBO_ROUTE_COMPONENT_RANKING",
                "selection_rank": row.selection_rank or features.get("selection_rank"),
                "research_sleeve": research_sleeve,
                "route_regime": row.route_regime,
                "score": row.score,
                "signal_date": row.signal_date.isoformat(),
                "valid_until": row.valid_until.isoformat()
                if hasattr(row.valid_until, "isoformat")
                else row.valid_until,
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
        "recommended_action": "WAIT_FOR_PENDING_TRIAL_MATURITY"
        if pending_samples
        else "RUN_DAILY_PLAN_TO_CREATE_OR_EXPAND_TRIAL",
        "priority_sleeve": priority_sleeve,
        "target_slots": target_slots,
        "stock_slots": stock_slots,
        "cash_reserve_slots": cash_reserve_slots,
        "slot_fill_ratio": round(stock_slots / target_slots, 4) if target_slots else None,
        "observed_ratio": (
            round(float(monitoring_summary.get("observed") or 0) / stock_slots, 4) if stock_slots else None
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
        "next_iteration_action": "WAIT_FOR_PENDING_TRIAL_MATURITY"
        if pending_samples
        else "RUN_DAILY_PLAN_TO_CREATE_OR_EXPAND_TRIAL",
        "reason_codes": ["FAST_SUMMARY_FROM_TRADE_THESES"],
        "forward_progress_status": "FORWARD_SAMPLE_INSUFFICIENT" if stock_slots else "NO_PENDING_TRIALS",
        "forward_progress_next_action": "ACCUMULATE_AND_MATURE_RESEARCH_TRIALS",
        "mature_samples": mature_samples,
        "pending_samples": pending_samples,
        "mature_sample_gap_minimum": max(0, 10 - mature_samples),
        "mature_sample_gap_target": max(0, 40 - mature_samples),
        "sample_plan_status": sample_status,
        "sample_plan_primary_action": "WAIT_FOR_PENDING_TRIAL_MATURITY"
        if pending_samples
        else "RUN_DAILY_PLAN_TO_CREATE_OR_EXPAND_TRIAL",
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
        "primary_action": "WAIT_UNTIL_NEXT_REVIEW_DATE"
        if preview_symbols
        else "RUN_DAILY_PLAN_TO_CREATE_OR_EXPAND_TRIAL",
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
            "primary_action": "WAIT_UNTIL_NEXT_REVIEW_DATE"
            if preview_symbols
            else "RUN_DAILY_PLAN_TO_CREATE_OR_EXPAND_TRIAL",
            "can_execute_now": False,
            "blocked_reason": "TRIAL_NOT_MATURE_YET" if preview_symbols else "NO_PENDING_TRIALS",
            "forward_validation_eligible": False,
        },
        "preview_symbols": preview_symbols,
        "message": "轻量桥使用工作日估算复盘日；完整日线准备度请打开今日计划或使用完整桥。",
        "forward_validation_eligible": False,
    }
    execution_combo = DailyPlanService._execution_combo_payload(
        (run_summary.get("execution_combo") or (run_summary.get("scan") or {}).get("execution_combo") or {}),
        formal_count=len(formal_recommendations),
        observation_count=len(trial_recommendations),
    )
    recommendations = [*formal_recommendations, *trial_recommendations]
    candidate_layers = DailyPlanService._candidate_layers_payload(recommendations, execution_combo)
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
        "recommendations": recommendations,
        "execution_combo": execution_combo,
        "candidate_layers": candidate_layers,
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
    historical = (
        sleeve.get("historical_replay_context") if isinstance(sleeve.get("historical_replay_context"), dict) else {}
    )
    first_day = (
        monitoring.get("historical_first_day_context")
        if isinstance(monitoring.get("historical_first_day_context"), dict)
        else {}
    )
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


def _rework_post_mature_decision_digest(
    combo: dict[str, object], sleeves: list[dict[str, object]]
) -> dict[str, object]:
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
                select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id.in_(thesis_ids))
            ).all()
        )
        if thesis_ids
        else []
    )
    outcome_by_thesis_id = {outcome.thesis_id: outcome for outcome in outcomes}
    mature_outcomes = [outcome for outcome in outcomes if outcome.maturity_status == "MATURE"]
    missing_ids = [thesis_id for thesis_id in thesis_ids if thesis_id not in outcome_by_thesis_id]
    pending_ids = [outcome.thesis_id for outcome in outcomes if outcome.maturity_status != "MATURE"]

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
        sleeve_outcomes = [
            outcome_by_thesis_id[thesis_id] for thesis_id in expected_ids if thesis_id in outcome_by_thesis_id
        ]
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
            sum(value > 0 for value in managed_returns) / len(managed_returns) * 100 if managed_returns else None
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
        historical = (
            (sleeve.get("pending_comparison") or {}) if isinstance(sleeve.get("pending_comparison"), dict) else {}
        )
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
                    "target_method": task.get("target_method")
                    or (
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
    execution_plan = (
        mature_preview.get("execution_plan") if isinstance(mature_preview.get("execution_plan"), dict) else {}
    )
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
            "/api/strategy-research",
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
        and (
            (item.get("rework_experiment_plan") or {}).get("tasks")
            if isinstance(item.get("rework_experiment_plan"), dict)
            else False
        )
    ]
    feedback_plans = [
        _rework_plan_digest(item, combo=combo)
        for item in ((combo.get("mature_outcome_feedback") or {}).get("sleeves") or [])
        if isinstance(item, dict)
        and (
            (item.get("rework_experiment_plan") or {}).get("tasks")
            if isinstance(item.get("rework_experiment_plan"), dict)
            else False
        )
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
        "combo_action": combo.get("recommended_action")
        or (combo.get("portfolio_status") or {}).get("recommended_action"),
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
            "reclaim_rate": item.get("reclaim_rate")
            if item.get("reclaim_rate") is not None
            else pending.get("reclaim_rate"),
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
    readiness = (
        rework_plan.get("experiment_readiness_plan")
        if isinstance(rework_plan.get("experiment_readiness_plan"), dict)
        else {}
    )
    outcome_comparison = (
        rework_plan.get("outcome_comparison") if isinstance(rework_plan.get("outcome_comparison"), dict) else {}
    )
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
        top_combo = (allocation_payload.get("defensive") or {}).get("top_combo_candidate") or {}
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
    defensive = (
        service.defensive_replacement_experiment(start=window_start, end=window_end) if include_defensive else None
    )
    candidate_allocation = (
        service.research_combo_candidate_allocation_experiment(start=window_start, end=window_end)
        if include_candidate_allocation
        else None
    )
    top_allocation = (allocation.get("top_candidates") or [{}])[0]
    top_defensive_combo = ((defensive or {}).get("top_combo_candidates") or [{}])[0]
    top_defensive_sleeve = ((defensive or {}).get("top_candidates") or [{}])[0]
    top_candidate_allocation = ((candidate_allocation or {}).get("top_candidates") or [{}])[0]
    candidate_ready = ((candidate_allocation or {}).get("decision") or {}).get(
        "status"
    ) == "CANDIDATE_ALLOCATION_READY_FOR_DAILY_PLAN_TRIAL"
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
            "top_sleeve_candidate": _combo_variant_digest(
                top_defensive_sleeve if isinstance(top_defensive_sleeve, dict) else {}
            ),
            "top_combo_candidate": _combo_variant_digest(
                top_defensive_combo if isinstance(top_defensive_combo, dict) else {}
            ),
            "top_combo_candidates": [
                _combo_variant_digest(item) for item in ((defensive or {}).get("top_combo_candidates") or [])[:3]
            ],
        }
        if defensive
        else None,
        "candidate_allocation": {
            "decision": (candidate_allocation or {}).get("decision") or {},
            "candidate_sources": (candidate_allocation or {}).get("candidate_sources") or {},
            "top_candidate": _combo_variant_digest(
                top_candidate_allocation if isinstance(top_candidate_allocation, dict) else {}
            ),
            "top_candidates": [
                _combo_variant_digest(item) for item in ((candidate_allocation or {}).get("top_candidates") or [])[:3]
            ],
        }
        if candidate_allocation
        else None,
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
    research_by_key = {
        row["strategy_key"]: row
        for row in ResearchWorkspaceService(db).strategy_research_summary(include_trial_candidates=False)
    }
    inventory_by_key: dict[str, dict] = {}
    all_rows = db.scalars(select(StrategyVersionRecord).order_by(StrategyVersionRecord.strategy_key)).all()
    latest_by_key: dict[str, StrategyVersionRecord] = {}
    for row in all_rows:
        current = latest_by_key.get(row.strategy_key)
        row_key = (row.effective_from or date.min, row.version)
        current_key = (current.effective_from or date.min, current.version) if current else None
        if current is None or row_key > current_key:
            latest_by_key[row.strategy_key] = row
    rows = sorted(latest_by_key.values(), key=lambda item: item.strategy_key)
    component_registry = ComboExecutionEngine.component_registry_by_key()
    strategy_rows = [
        {
            "strategy_key": row.strategy_key,
            "version": row.version,
            "name": row.name,
            "status": row.status,
            "display_policy": _strategy_version_display_policy(row),
            "backtest_summary": _strategy_backtest_summary(
                research_by_key.get(row.strategy_key),
                inventory_by_key.get(row.strategy_key),
            ),
            "validation_summary": _strategy_validation_summary(row.backtest_json),
            "evolution": component_registry.get(row.strategy_key),
            "source_note": row.source_note,
            "effective_from": row.effective_from,
            "retired_at": row.retired_at,
            "is_current": row.retired_at is None,
        }
        for row in rows
    ]
    return [dict(CURRENT_MAIN_COMBO_VERSION_ROW), *strategy_rows]


def _strategy_version_display_policy(row: StrategyVersionRecord) -> dict:
    parameters = row.parameters_json or {}
    backtest = row.backtest_json or {}
    return {
        "safe_to_trade": bool(parameters.get("safe_to_trade") or backtest.get("safe_to_trade")),
        "allowed_route_regimes": list(parameters.get("allowed_route_regimes") or []),
        "shadow_route_regimes": list(parameters.get("shadow_route_regimes") or []),
        "component_count_fixed": parameters.get("component_count_fixed"),
    }


def _strategy_backtest_summary(research_row: dict | None, inventory_row: dict | None = None) -> dict:
    strategy_key = str((research_row or {}).get("strategy_key") or (inventory_row or {}).get("strategy_key") or "")
    reference_row = STRATEGY_VERSION_REFERENCE_METRICS.get(strategy_key)
    metrics = (research_row or {}).get("replay_metrics") or {}
    managed_count = int(metrics.get("managed_sample_count") or 0)
    replay_count = int((research_row or {}).get("replay_sample_count") or 0)
    performance_sample_count = 0
    inventory_count = int((inventory_row or {}).get("sample_count") or 0)
    sample_pool_count = replay_count or inventory_count
    if managed_count:
        average_return = metrics.get("managed_average_return")
        win_rate = metrics.get("managed_win_rate")
        sample_count = managed_count
        performance_sample_count = sample_count
        return_mode = "MANAGED_EXIT"
        metric_label = "策略退出回测"
        source_code = "HISTORICAL_REPLAY"
        source_label = "历史回测"
        source_artifact = None
    else:
        average_return = metrics.get("average_return_20d") or (research_row or {}).get("average_return_20d")
        win_rate = metrics.get("win_rate_20d") or (research_row or {}).get("win_rate_20d")
        sample_count = replay_count
        performance_sample_count = sample_count if average_return is not None or win_rate is not None else 0
        return_mode = "FIXED_20D"
        metric_label = "20日回测"
        source_code = "HISTORICAL_REPLAY"
        source_label = "历史回测"
        source_artifact = None
    if sample_count <= 0 and inventory_row:
        if reference_row:
            average_return = reference_row.get("average_return")
            win_rate = reference_row.get("win_rate")
            sample_count = int(reference_row.get("sample_count") or 0)
            performance_sample_count = sample_count
            return_mode = reference_row.get("return_mode") or "REFERENCE_BASELINE"
            metric_label = reference_row.get("metric_label") or "历史收益基线"
            source_code = "REFERENCE_BACKTEST"
            source_label = "历史收益基线"
            source_artifact = reference_row.get("source_artifact")
        else:
            average_return = None
            win_rate = None
            sample_count = inventory_count
            return_mode = "INVENTORY_ONLY"
            metric_label = "完整收益待重算"
            source_code = "HISTORICAL_REPLAY_INVENTORY"
            source_label = "历史样本池"
            source_artifact = inventory_row.get("source_artifact")
        sample_pool_count = inventory_count
        replay_count = inventory_count
    elif sample_count <= 0 and reference_row:
        average_return = reference_row.get("average_return")
        win_rate = reference_row.get("win_rate")
        sample_count = int(reference_row.get("sample_count") or 0)
        performance_sample_count = sample_count
        sample_pool_count = sample_count
        replay_count = sample_count
        return_mode = reference_row.get("return_mode") or "REFERENCE_BASELINE"
        metric_label = reference_row.get("metric_label") or "历史收益基线"
        source_code = "REFERENCE_BACKTEST"
        source_label = "历史收益基线"
        source_artifact = reference_row.get("source_artifact")
    has_performance = average_return is not None and win_rate is not None and performance_sample_count > 0
    period_note = "只代表当前已回测区间，不保证未来收益。"
    if source_code == "REFERENCE_BACKTEST":
        period_note = reference_row.get("scope_note") or period_note
        if sample_pool_count and sample_pool_count != performance_sample_count:
            period_note = f"{period_note} 历史样本池共 {sample_pool_count} 个，和收益样本不是同一口径。"
    elif not has_performance:
        period_note = (
            "当前数据库没有可直接汇总的单策略收益，先展示历史回放样本数量；收益和胜率需要恢复完整回测样本后重算。"
        )
    return {
        "source_code": source_code,
        "source_label": source_label,
        "metric_label": metric_label,
        "return_mode": return_mode,
        "average_return": average_return,
        "average_return_pct": average_return,
        "win_rate": win_rate,
        "win_rate_pct": win_rate,
        "sample_count": sample_count,
        "performance_sample_count": performance_sample_count,
        "sample_pool_count": sample_pool_count,
        "sample_count_label": "收益样本" if performance_sample_count else "历史样本",
        "replay_sample_count": replay_count,
        "replay_anchor_count": int((research_row or {}).get("replay_anchor_count") or 0),
        "replay_symbol_count": int((research_row or {}).get("replay_symbol_count") or 0),
        "signal_date_count": int((inventory_row or {}).get("signal_date_count") or 0),
        "symbol_count": int((inventory_row or {}).get("symbol_count") or 0),
        "source_artifact": source_artifact,
        "has_performance": has_performance,
        "period_note": period_note,
    }


def _strategy_validation_summary(backtest: dict | None) -> dict:
    walk = (backtest or {}).get("walk_forward_gate") or {}
    sample_count = int(walk.get("managed_sample_count") or walk.get("sample_count") or 0)
    target = int(walk.get("minimum_managed_samples") or walk.get("minimum_samples") or 60)
    return {
        "source_code": "RECENT_VALIDATION",
        "source_label": "近期验证覆盖",
        "status": walk.get("status"),
        "sample_count": sample_count,
        "target_sample_count": target,
        "recent_anchor_count": int(walk.get("recent_anchor_count") or 0),
        "recent_anchors": walk.get("recent_anchors") or [],
        "scope_note": f"{target} 个样本只是这段近期验证的覆盖目标，不等于策略长期收益。",
    }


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
    coverage = market_data.coverage()
    return {
        "eligible_symbols": coverage.get("eligible_symbols", 0),
        "minimum_history_complete_symbols": coverage.get(
            "minimum_history_complete_symbols",
            coverage.get("gte_120", 0),
        ),
        "actionable_minimum_history_missing_symbols": coverage.get(
            "actionable_minimum_history_missing_symbols",
            0,
        ),
        "natural_short_history_symbols": coverage.get("natural_short_history_symbols", 0),
        "gte_120": coverage.get("gte_120", 0),
        "recent_daily": market_data.recent_daily_coverage(days=DailyPlanService.RECENT_DAILY_WINDOW_DAYS),
        "recent_backfill_policy": market_data.recent_backfill_policy(),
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
