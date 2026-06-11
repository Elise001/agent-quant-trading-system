from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.trading_session_service import TradingSessionService
from app.services.simulation_oms_service import SimulationOmsService

router = APIRouter(prefix="/api/trading-session", tags=["trading-session"])
DB_SESSION = Depends(get_db)


@router.post("/{phase}/run")
def run_trading_session_phase(phase: str, trade_date: date | None = None, db: Session = DB_SESSION) -> dict:
    try:
        return TradingSessionService(db).run_phase(phase, trade_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/runs")
def list_trading_session_runs(
    phase: str | None = None,
    trade_date: date | None = None,
    db: Session = DB_SESSION,
) -> dict:
    return TradingSessionService(db).latest(phase, trade_date)


@router.get("/plans")
def list_trade_plans(
    status: str | None = None,
    limit: int = 100,
    db: Session = DB_SESSION,
) -> dict:
    return SimulationOmsService(db).list_plans(status=status, limit=max(1, min(limit, 500)))
