from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import (
    routes_ai,
    routes_analysis,
    routes_backtests,
    routes_config,
    routes_dashboard,
    routes_events,
    routes_frontend_modules,
    routes_health,
    routes_learning,
    routes_market_data,
    routes_reports,
    routes_signals,
    routes_tasks,
    routes_trading_session,
    routes_universe,
    routes_wyckoff,
)
from app.core.logging import configure_logging
from app.core.network import disable_process_proxy_settings
from app.db.session import SessionLocal
from app.services.market_data.market_data_job_service import MarketDataJobService


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = SessionLocal()
    try:
        MarketDataJobService(db).cancel_stale_running_jobs()
    finally:
        db.close()
    yield


def create_app() -> FastAPI:
    disable_process_proxy_settings()
    configure_logging()
    app = FastAPI(title="Agent Quant Trading System", version="0.1.0", lifespan=lifespan)
    app.include_router(routes_health.router)
    app.include_router(routes_dashboard.router)
    app.include_router(routes_universe.router)
    app.include_router(routes_market_data.router)
    app.include_router(routes_frontend_modules.router)
    app.include_router(routes_analysis.router)
    app.include_router(routes_reports.router)
    app.include_router(routes_learning.router)
    app.include_router(routes_trading_session.router)
    app.include_router(routes_events.router)
    app.include_router(routes_ai.router)
    app.include_router(routes_backtests.router)
    app.include_router(routes_signals.router)
    app.include_router(routes_config.router)
    app.include_router(routes_tasks.router)
    app.include_router(routes_wyckoff.router)
    return app


app = create_app()
