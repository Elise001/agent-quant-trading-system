# ruff: noqa: B008

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import beijing_today
from app.db.models import StrategyVersionRecord
from app.db.session import get_db
from app.schemas.core_trading import (
    ConfirmBuyRequest,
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
from app.services.strategy_config import load_strategy_document
from app.services.strategy_research_service import StrategyResearchService
from app.services.tickflow_quota_service import TickFlowQuotaService

router = APIRouter(prefix="/api", tags=["core-trading"])
STRATEGY_PROFILE = load_strategy_document().active
BACKTEST_CONFIG = load_backtest_config()


@router.post("/daily-plan/run")
def run_daily_plan(payload: DailyPlanRunRequest, db: Session = Depends(get_db)):
    trade_date = payload.trade_date or beijing_today()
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
    return DailyPlanService(db).get(trade_date)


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
def strategy_research(db: Session = Depends(get_db)):
    DailyPlanService(db).seed_strategies()
    return ResearchWorkspaceService(db).strategy_research()


@router.get("/strategy-research/routes")
def strategy_route_research(db: Session = Depends(get_db)):
    DailyPlanService(db).seed_strategies()
    return ResearchWorkspaceService(db).strategy_route_research()


@router.get("/strategy-research/complementarity")
def strategy_complementarity(db: Session = Depends(get_db)):
    DailyPlanService(db).seed_strategies()
    return ResearchWorkspaceService(db).strategy_complementarity()


@router.post("/strategy-research/backfill")
def backfill_strategy_research(
    target_per_strategy: int = Query(
        default=STRATEGY_PROFILE.research.target_samples_per_strategy,
        ge=STRATEGY_PROFILE.research.minimum_replay_samples,
        le=2000,
    ),
    anchor_count: int = Query(
        default=STRATEGY_PROFILE.research.anchor_count,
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
def strategy_versions(db: Session = Depends(get_db)):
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
