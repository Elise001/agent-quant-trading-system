# ruff: noqa: B008

from collections import Counter
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import beijing_today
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


def _current_research_combo_candidate() -> dict[str, object]:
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
            "why_not_formal": "当前最优可执行代理已进入 Daily Plan research trial；stop-market 口径暴露 -13.46 左尾，因此正式化前需选择继续压左尾或按高弹性小仓位 sleeve 管理。",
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
def get_daily_plan(trade_date: date | None = Query(default=None), db: Session = Depends(get_db)):
    target = trade_date if isinstance(trade_date, date) else _default_daily_plan_trade_date(db)
    return DailyPlanService(db).get(target)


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
def sector_stocks(sector: str, db: Session = Depends(get_db)):
    return ResearchWorkspaceService(db).sector_stocks(sector)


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
    db: Session = Depends(get_db),
):
    return NewsEventService(db).list(
        limit=limit,
        source_name=source_name,
        risk_level=risk_level,
        content_role=content_role,
        verification_status=verification_status,
        hard_risk_only=hard_risk_only,
    )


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
    db: Session = Depends(get_db),
):
    if refresh:
        DailyPlanService(db).seed_strategies()
    service = ResearchWorkspaceService(db)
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
    message = "等待真实 research trial 到期后复盘，再决定策略组合迭代。"
    steps = ["WAIT_FOR_NEXT_REVIEW_DATE", "KEEP_RESEARCH_TRIAL_BOUNDARY"]

    if not has_combo:
        primary_action = "NO_DAILY_PLAN_COMBO"
        can_run_now = True
        target_endpoint = "/api/daily-plan/run"
        target_method = "POST"
        blocked_reason = None
        message = "暂无可审计今日组合，先运行今日计划生成 research trial。"
        steps = ["RUN_DAILY_PLAN", "RECHECK_WORKBENCH_COMBO"]
    elif status == "REVIEW_DUE" or recommended_action == "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS":
        primary_action = "RUN_DUE_TRIAL_MATURE"
        can_run_now = True
        target_endpoint = "/api/reviews/mature"
        target_method = "POST"
        blocked_reason = None
        message = "已有到期 research trial，可运行复盘并回流组合结果。"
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
        message = "组合槽位未满，可显式运行今日计划扩展 research trial。"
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
        "message": "轻量观察只读取当前 pending trial 的少量后续日线；不是 mature outcome，不计正式 forward。",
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
        "message": "轻量观察只读取当前 pending trial 的少量后续日线；不是 mature outcome，不计正式 forward。",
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
        "sample_plan_can_run_now": False if pending_samples else True,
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
        "message": "轻量桥只读取已保存 Daily Plan research trial 和最小后续日线，不计算完整 readiness 或真实 mature outcome。",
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
        "message": "轻量桥使用工作日估算复盘日；完整日线 readiness 请打开今日计划或使用完整桥。",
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
        message = "当前没有 pending research trial，等待新试样或 mature 反馈。"
    elif {"ALL_PENDING_FLOATING_LOSS", "ALL_REFERENCE_RECLAIM_PENDING"} <= set(reason_codes) and historical_status:
        status = "WATCH_PRIORITY_RECLAIM_AND_FLOATING_LOSS"
        primary_action = "WAIT_FOR_MATURE_AND_MONITOR_RECLAIM"
        priority = "HIGH"
        message = "pending 表现与历史弱点同向，优先监控参考价收回和浮亏，但仍需等待 mature outcome。"
    elif negative > 0 or reclaim_status in {"ALL_REFERENCE_RECLAIM_PENDING", "MIXED_REFERENCE_RECLAIM_WEAKNESS"}:
        status = "WATCH_PENDING_WEAKNESS"
        primary_action = "WAIT_FOR_MATURE_AND_MONITOR_PENDING_WEAKNESS"
        priority = "MEDIUM"
        message = "pending 路径已有弱势信号，保持只读监控并等待真实 mature outcome。"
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
            "message": "等待真实 research trial mature 后再按 sleeve 路径胜率、路径收益和样本数决定保留或重做配额。",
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
        "message": "等待 ReviewService.mature 生成真实 mature outcome 后，再与历史 warning、路径胜率和路径收益对照。",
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
def strategy_research_rework_experiment_plan(db: Session = Depends(get_db)):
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
        "note": "该接口只读取今日计划中已生成的 research combo 复核计划，不运行 mature、不补日线、不触发交易、不解锁正式 forward。",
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
    rework_plan = strategy_research_rework_experiment_plan(db=db)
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
                "候选配额证据支持核心防守、行业路由容量候选与现金槽进入 Daily Plan research trial。"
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
        "note": "该接口按需运行较慢的历史组合配额实验；结果只作 research combo 证据，不写 TradeThesis，不解锁正式 forward，不触发交易。",
    }


@router.get("/strategy-research/workbench")
def strategy_research_workbench(refresh: bool = Query(default=False), db: Session = Depends(get_db)):
    if refresh:
        DailyPlanService(db).seed_strategies()
    service = ResearchWorkspaceService(db)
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
        "errors": {},
        "summary_mode": True,
    }
    errors: dict[str, str] = {}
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
        bridge = _strategy_workbench_daily_plan_bridge(db)
        payload["daily_plan_combo"] = bridge["daily_plan_combo"]
        payload["sample_acquisition_plan"] = bridge["sample_acquisition_plan"]
        payload["mature_preview"] = bridge["mature_preview"]
        payload["iteration_backlog"] = bridge["iteration_backlog"]
        payload["action_plan"] = bridge["action_plan"]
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
    rows = db.scalars(
        select(StrategyVersionRecord).order_by(StrategyVersionRecord.strategy_key, StrategyVersionRecord.version.desc())
    ).all()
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
