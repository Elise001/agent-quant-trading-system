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
from app.services.daily_plan_service import DailyPlanService
from app.services.recent_daily_backfill_worker import RecentDailyBackfillWorker

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with SessionLocal() as db:
        try:
            result = DailyPlanService(db).ensure_recent_daily_on_startup(beijing_today())
            if result.get("status") in {"MISSING", "PARTIAL", "RUNNING", "FAILED"}:
                RecentDailyBackfillWorker.ensure_started(beijing_today())
            logger.info("startup recent daily preflight finished: %s", result.get("status"))
        except Exception:
            logger.exception("startup recent daily preflight failed")
    yield


def create_app() -> FastAPI:
    disable_process_proxy_settings()
    configure_logging()
    app = FastAPI(title="Agent Quant Trading System", version="0.1.0", lifespan=lifespan)
    app.include_router(routes_health.router)
    app.include_router(routes_core_trading.router)
    return app


app = create_app()
