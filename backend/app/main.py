from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import routes_core_trading, routes_health
from app.core.logging import configure_logging
from app.core.network import disable_process_proxy_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


def create_app() -> FastAPI:
    disable_process_proxy_settings()
    configure_logging()
    app = FastAPI(title="Agent Quant Trading System", version="0.1.0", lifespan=lifespan)
    app.include_router(routes_health.router)
    app.include_router(routes_core_trading.router)
    return app


app = create_app()
