import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi import FastAPI

from app.api import routes_core_trading, routes_health
from app.core.logging import configure_logging
from app.core.network import disable_process_proxy_settings
from app.core.time import beijing_today
from app.db.session import SessionLocal
from app.services.analysis_context_service import AnalysisContextService
from app.services.core_market_data_service import CoreMarketDataService
from app.services.daily_plan_service import DailyPlanService
from app.services.recent_daily_backfill_worker import RecentDailyBackfillWorker
from app.services.theme_tracking_service import ThemeTrackingService

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with SessionLocal() as db:
        try:
            ThemeTrackingService(db).ensure_seed_themes(persist=True)
            logger.info("startup theme catalog sync finished")
        except Exception:
            db.rollback()
            logger.exception("startup theme catalog sync failed")
        try:
            result = DailyPlanService(db).ensure_recent_daily_on_startup(beijing_today())
            if result.get("status") in {"MISSING", "PARTIAL", "RUNNING", "FAILED"}:
                RecentDailyBackfillWorker.ensure_started(beijing_today())
            logger.info("startup recent daily preflight finished: %s", result.get("status"))
        except Exception:
            logger.exception("startup recent daily preflight failed")
        try:
            contexts = AnalysisContextService(db)
            signal_date = contexts.latest_signal_date(beijing_today())
            if signal_date is not None:
                contexts.prewarm(signal_date)
            logger.info("startup strategy cross-section warmup finished: %s", signal_date)
        except Exception:
            logger.exception("startup strategy cross-section warmup failed")
        try:
            coverage = CoreMarketDataService(db).coverage()
            logger.info(
                "startup coverage metrics warmup finished: %s/%s",
                coverage.get("minimum_history_complete_symbols"),
                coverage.get("eligible_symbols"),
            )
        except Exception:
            logger.exception("startup coverage metrics warmup failed")
    yield


def create_app() -> FastAPI:
    disable_process_proxy_settings()
    configure_logging()
    app = FastAPI(title="Agent Quant Trading System", version="0.1.0", lifespan=lifespan)
    app.include_router(routes_health.router)
    app.include_router(routes_core_trading.router)
    return app


app = create_app()
