from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import beijing_today
from app.db.models import MarketDailyQuoteRecord
from app.db.session import get_db
from app.services.wyckoff_dashboard_service import WyckoffDashboardService
from app.services.wyckoff_history_service import WyckoffHistoryBackfillService

router = APIRouter(prefix="/api/wyckoff", tags=["wyckoff"])
DB_SESSION = Depends(get_db)


def _trade_date(db: Session, requested: date | None) -> date:
    return requested or db.scalar(select(func.max(MarketDailyQuoteRecord.trade_date))) or beijing_today()


@router.get("/dashboard")
def dashboard(trade_date: date | None = None, db: Session = DB_SESSION) -> dict:
    return WyckoffDashboardService(db).dashboard(_trade_date(db, trade_date))


@router.get("/signals")
def signals(
    limit: int = Query(default=100, ge=1, le=500),
    status: str | None = None,
    db: Session = DB_SESSION,
) -> dict:
    return WyckoffDashboardService(db).list_signals(limit=limit, status=status)


@router.get("/signals/{signal_id}")
def signal_detail(signal_id: int, db: Session = DB_SESSION) -> dict:
    payload = WyckoffDashboardService(db).signal_detail(signal_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="wyckoff signal not found")
    return payload


@router.get("/history/coverage")
def history_coverage(trade_date: date | None = None, db: Session = DB_SESSION) -> dict:
    return WyckoffHistoryBackfillService(db).coverage(trade_date=_trade_date(db, trade_date))


@router.post("/history/backfill")
def history_backfill(
    trade_date: date | None = None,
    limit: int = Query(default=20, ge=1, le=300),
    min_bars: int = Query(default=120, ge=20, le=320),
    db: Session = DB_SESSION,
) -> dict:
    return WyckoffHistoryBackfillService(db).backfill(
        trade_date=_trade_date(db, trade_date),
        limit=limit,
        min_bars=min_bars,
    )
